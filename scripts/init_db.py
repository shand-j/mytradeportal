#!/usr/bin/env python3
"""One-time database initialisation for a fresh install.

This is the single source of truth for the API schema (there are no Alembic
migrations). It creates the SQLAlchemy-managed tables from the current models,
creates the non-privileged application role used by the API plus the read-only
``mtp_metabase`` BI role, applies the Row-Level Security policies that enforce
tenant isolation, and runs ``run_data_migrations`` — idempotent data
corrections for existing rows (add new data fixes there, not in ad-hoc
scripts).

The script is idempotent and is intended to run as the API preDeploy command
(and optionally as the admin preDeploy command for Django's own tables).
"""

from __future__ import annotations

import os
import subprocess
import sys
import time
from contextlib import contextmanager
from decimal import Decimal
from pathlib import Path
from typing import TYPE_CHECKING

from sqlalchemy import create_engine, inspect, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.exc import OperationalError
from sqlalchemy.schema import CreateColumn

if TYPE_CHECKING:
    from collections.abc import Iterator

    from sqlalchemy.engine import Connection
    from sqlalchemy.sql.schema import Column, MetaData

ROOT = Path(__file__).resolve().parent.parent
API_DIR = ROOT / "services" / "api"

# NOTE: sync_missing_columns below is safe on non-empty tables (see PR #10).
# Ensure the API package is importable whether we run from the repo root or
# from a container that has copied the API code elsewhere.
if str(API_DIR) not in sys.path:
    sys.path.insert(0, str(API_DIR))

from app.models import Base  # noqa: E402
from app.rls import TENANT_SCOPED_TABLES, apply_tenant_rls_sync  # noqa: E402

# Load shared settings so the production app-role password is read from env.
from mtp_shared import get_settings  # noqa: E402

_shared_settings = get_settings()

APP_ROLE = _shared_settings.app_role_name
APP_ROLE_PASSWORD = _shared_settings.app_role_password

# Read-only BI role used by the local Metabase container (compose profile
# ``observability``). The default password is dev-only; production deployments
# must set METABASE_DB_PASSWORD.
METABASE_ROLE = os.environ.get("METABASE_DB_USER", "mtp_metabase")
METABASE_DATABASE = os.environ.get("METABASE_DB_NAME", "metabase")
METABASE_ROLE_PASSWORD = os.environ.get("METABASE_DB_PASSWORD", "mtp_metabase")

DATABASE_URL = os.environ["DATABASE_URL"]
SCHEMA_ADVISORY_LOCK_ID = 727272
INIT_DB_LOCK_TIMEOUT = os.environ.get("INIT_DB_LOCK_TIMEOUT", "15s")
INIT_DB_STATEMENT_TIMEOUT = os.environ.get("INIT_DB_STATEMENT_TIMEOUT", "120s")
INIT_DB_ADVISORY_LOCK_TIMEOUT_SECONDS = float(
    os.environ.get("INIT_DB_ADVISORY_LOCK_TIMEOUT_SECONDS", "45")
)


def _set_predeploy_timeouts(conn: Connection) -> None:
    """Bound lock waits/DDL runtime so blocked deploys fail fast."""
    conn.exec_driver_sql(f"SET LOCAL lock_timeout = '{INIT_DB_LOCK_TIMEOUT}'")
    conn.exec_driver_sql(f"SET LOCAL statement_timeout = '{INIT_DB_STATEMENT_TIMEOUT}'")


@contextmanager
def _schema_lock(conn: Connection) -> Iterator[None]:
    """Take a transaction-scoped schema lock with a bounded wait.

    The surrounding transaction releases the lock on both commit and rollback,
    including when PostgreSQL has aborted the transaction after a DDL error.
    """
    print(
        "[init_db] Waiting for schema advisory lock "
        f"{SCHEMA_ADVISORY_LOCK_ID} (timeout={INIT_DB_ADVISORY_LOCK_TIMEOUT_SECONDS}s)"
    )
    started = time.monotonic()
    while True:
        acquired = bool(
            conn.execute(
                text("SELECT pg_try_advisory_xact_lock(:lock_id)"),
                {"lock_id": SCHEMA_ADVISORY_LOCK_ID},
            ).scalar_one()
        )
        if acquired:
            waited = time.monotonic() - started
            print(f"[init_db] Acquired schema advisory lock after {waited:.1f}s")
            break
        if time.monotonic() - started >= INIT_DB_ADVISORY_LOCK_TIMEOUT_SECONDS:
            raise TimeoutError(
                "[init_db] Timed out waiting for schema advisory lock 727272. "
                "Check pg_stat_activity/pg_locks for stale preDeploy sessions "
                "and cancel only the stuck non-production blockers."
            )
        time.sleep(0.5)

    yield


def _create_app_role(conn: Connection) -> None:
    """Create a non-superuser role that respects RLS policies."""
    existing = conn.execute(
        text("SELECT 1 FROM pg_roles WHERE rolname = :role"),
        {"role": APP_ROLE},
    ).first()
    if existing is None:
        conn.execute(
            text(
                f"CREATE ROLE {APP_ROLE} WITH LOGIN PASSWORD :password "
                f"NOSUPERUSER NOBYPASSRLS NOCREATEDB NOCREATEROLE"
            ),
            {"password": APP_ROLE_PASSWORD},
        )
    else:
        # Keep the role password in sync with the env var in case it was
        # rotated after the role was first created.
        conn.execute(
            text(f"ALTER ROLE {APP_ROLE} WITH PASSWORD :password"),
            {"password": APP_ROLE_PASSWORD},
        )
    conn.exec_driver_sql(f"GRANT USAGE ON SCHEMA public TO {APP_ROLE}")
    conn.exec_driver_sql(
        f"GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO {APP_ROLE}"
    )
    conn.exec_driver_sql(f"GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO {APP_ROLE}")
    conn.exec_driver_sql(
        f"ALTER DEFAULT PRIVILEGES IN SCHEMA public "
        f"GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO {APP_ROLE}"
    )
    conn.exec_driver_sql(
        f"ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT USAGE, SELECT ON SEQUENCES TO {APP_ROLE}"
    )


def _create_metabase_role(conn: Connection) -> None:
    """Create the read-only BI role used by Metabase (BI-only, not for the API).

    RLS is ``FORCE``d on every tenant-scoped table, so a regular role would
    see zero rows; the role therefore carries ``BYPASSRLS`` and must stay
    strictly read-only on application data — it is granted ``SELECT`` on all
    current tables and via default privileges on future ones.

    The one exception is ``CREATE ON SCHEMA public``: Metabase stores its own
    metadata (users, dashboards, the Liquibase changelog) in the database
    named by ``MB_DB_DBNAME`` and refuses to boot if it cannot migrate. As
    owner of the tables it creates, the role can maintain its metadata while
    remaining unable to write to any application table.
    """
    existing = conn.execute(
        text("SELECT 1 FROM pg_roles WHERE rolname = :role"),
        {"role": METABASE_ROLE},
    ).first()
    if existing is None:
        conn.execute(
            text(
                f"CREATE ROLE {METABASE_ROLE} WITH LOGIN PASSWORD :password "
                f"NOSUPERUSER BYPASSRLS NOCREATEDB NOCREATEROLE"
            ),
            {"password": METABASE_ROLE_PASSWORD},
        )
    else:
        # Keep the password and BYPASSRLS flag in sync in case either changed
        # after the role was first created.
        conn.execute(
            text(
                f"ALTER ROLE {METABASE_ROLE} WITH LOGIN PASSWORD :password "
                f"NOSUPERUSER BYPASSRLS NOCREATEDB NOCREATEROLE"
            ),
            {"password": METABASE_ROLE_PASSWORD},
        )
    conn.exec_driver_sql(f"GRANT USAGE ON SCHEMA public TO {METABASE_ROLE}")
    conn.exec_driver_sql(f"GRANT SELECT ON ALL TABLES IN SCHEMA public TO {METABASE_ROLE}")
    conn.exec_driver_sql(
        f"ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT SELECT ON TABLES TO {METABASE_ROLE}"
    )


def _postgres_default_literal(column: Column[object]) -> str | None:
    """Best-effort SQL literal to use as a temporary DEFAULT for backfilling.

    Recent models declare ``nullable=False`` with a Python-side ``default=``
    but no ``server_default=``; the migration DDL supplies the server default
    separately. When we're reconciling a live schema against ``Base.metadata``
    we need to backfill existing rows before we can enforce ``NOT NULL``, so
    map the common Python defaults to safe Postgres literals.

    Returns ``None`` if we can't confidently synthesise a literal — the
    caller then falls back to leaving the column nullable and logging a
    warning.
    """
    default = column.default
    if default is None:
        return None
    arg = getattr(default, "arg", None)
    # SQLAlchemy wraps zero-arg callables (e.g. ``dict``, ``list``) so they
    # accept a context; invoke with ``None`` to recover the raw value.
    if getattr(default, "is_callable", False) and callable(arg):
        try:
            arg = arg(None)
        except Exception:  # pragma: no cover - defensive
            return None
    if isinstance(column.type, JSONB):
        if arg == {}:
            return "'{}'::jsonb"
        if arg == []:
            return "'[]'::jsonb"
        return None
    if isinstance(arg, bool):
        return "true" if arg else "false"
    if isinstance(arg, int | float | Decimal):
        return str(arg)
    if isinstance(arg, str):
        escaped = arg.replace("'", "''")
        return f"'{escaped}'"
    return None


def _add_missing_column(
    conn: Connection, table_name: str, column: Column[object], dialect: object
) -> str:
    """Issue DDL for a single missing column and return the identifier added.

    Handles the ``NOT NULL`` + no ``server_default`` case in two steps so we
    stay safe on tables that already contain rows.
    """
    column_ddl = str(CreateColumn(column).compile(dialect=dialect)).strip()  # type: ignore[arg-type]
    needs_backfill = not column.nullable and column.server_default is None

    if not needs_backfill:
        statement = f'ALTER TABLE "{table_name}" ADD COLUMN IF NOT EXISTS {column_ddl}'
        print(f"[init_db] Adding missing column {table_name}.{column.name} via: {statement}")
        conn.exec_driver_sql(statement)
        return f"{table_name}.{column.name}"

    nullable_ddl = column_ddl.replace(" NOT NULL", "")
    default_literal = _postgres_default_literal(column)
    print(f"[init_db] Adding missing NOT NULL column {table_name}.{column.name} in two steps")
    conn.exec_driver_sql(f'ALTER TABLE "{table_name}" ADD COLUMN IF NOT EXISTS {nullable_ddl}')
    if default_literal is None:
        print(
            f"[init_db] WARNING: {table_name}.{column.name} is NOT NULL but no "
            f"default could be synthesised; leaving nullable so the pre-deploy "
            f"step does not fail. Please add a server_default or backfill migration."
        )
        return f"{table_name}.{column.name} (nullable)"

    conn.exec_driver_sql(
        f'UPDATE "{table_name}" SET "{column.name}" = {default_literal} '
        f'WHERE "{column.name}" IS NULL'
    )
    conn.exec_driver_sql(
        f'ALTER TABLE "{table_name}" ALTER COLUMN "{column.name}" SET DEFAULT {default_literal}'
    )
    conn.exec_driver_sql(f'ALTER TABLE "{table_name}" ALTER COLUMN "{column.name}" SET NOT NULL')
    return f"{table_name}.{column.name}"


def sync_missing_columns(conn: Connection, metadata: MetaData) -> list[str]:
    """Add columns declared on ``metadata`` but missing from the live database.

    ``Base.metadata.create_all`` only creates *tables* that do not yet exist;
    it never issues ``ALTER TABLE`` for new columns on existing tables. During
    pre-go-live iteration we add model columns without running Alembic on
    Railway, which historically produced 500s such as
    ``asyncpg.exceptions.UndefinedColumnError: column
    bills_of_quantities.retrieval_evidence does not exist``.

    Returns the list of ``"<table>.<column>"`` identifiers that were added,
    for logging and tests.
    """
    inspector = inspect(conn)
    existing_tables = set(inspector.get_table_names(schema="public"))
    dialect = conn.dialect
    added: list[str] = []

    for table in metadata.sorted_tables:
        if table.name not in existing_tables:
            # create_all just created this whole table, so every column is
            # already present.
            continue
        live_columns = {col["name"] for col in inspector.get_columns(table.name)}
        for column in table.columns:
            if column.name in live_columns:
                continue
            added.append(_add_missing_column(conn, table.name, column, dialect))

    if added:
        print(f"[init_db] Reconciled {len(added)} missing column(s): {added}")
    else:
        print("[init_db] No missing columns to reconcile")
    return added


def sync_subscription_entitlement_channels(conn: Connection) -> None:
    inspector = inspect(conn)
    if "subscription_entitlements" not in inspector.get_table_names(schema="public"):
        return
    conn.exec_driver_sql(
        "ALTER TABLE subscription_entitlements "
        "DROP CONSTRAINT IF EXISTS uq_subscription_entitlements_tenant"
    )
    constraints = {
        constraint["name"]
        for constraint in inspector.get_unique_constraints("subscription_entitlements")
    }
    if "uq_subscription_entitlements_tenant_channel" not in constraints:
        conn.exec_driver_sql(
            "ALTER TABLE subscription_entitlements "
            "ADD CONSTRAINT uq_subscription_entitlements_tenant_channel "
            "UNIQUE (tenant_id, channel)"
        )


def run_data_migrations(conn: Connection) -> None:
    """Idempotent data corrections applied on every deploy.

    ``create_all`` + ``sync_missing_columns`` bring the schema forward; this
    section is where data fixes for existing rows belong so they reach every
    environment at deploy time. Each step MUST be idempotent (safe to re-run
    on every deploy) and narrowly scoped (tight WHERE clauses) — add new steps
    at the bottom with the reason they exist.
    """
    # Lapsed trials: the API gate (is_subscription_active) treats a trialing
    # row past trial_ends_at as inactive, but nothing moved the stored status,
    # so the DB (and every client reading it) kept saying "trialing" forever.
    # Mirrors app.trial.expire_lapsed_trials, which sweeps hourly in the API.
    # beta_comped tenants are skipped so their stored status stays trialing.
    result = conn.execute(
        text(
            "UPDATE subscriptions SET status = 'trial_expired' "
            "WHERE status = 'trialing' "
            "AND trial_ends_at IS NOT NULL AND trial_ends_at < now() "
            "AND NOT EXISTS ("
            "  SELECT 1 FROM tenants "
            "  WHERE tenants.id = subscriptions.tenant_id "
            "  AND tenants.settings->>'beta_comped' = 'true'"
            ")"
        )
    )
    if result.rowcount:
        print(f"[init_db] data migration: expired {result.rowcount} lapsed trial(s)")

    # Invoice-from-job replay bug fix (#388): older rows may contain duplicate
    # invoices for the same tenant/job/quote tuple. Keep the earliest row as
    # canonical and detach later duplicates from the job/quote link so we can
    # enforce one invoice per quote-linked job flow going forward.
    deduped = conn.execute(
        text(
            "WITH ranked AS ("
            "  SELECT id, row_number() OVER ("
            "    PARTITION BY tenant_id, job_id, quote_id"
            "    ORDER BY created_at ASC, id ASC"
            "  ) AS rn"
            "  FROM invoices"
            "  WHERE job_id IS NOT NULL AND quote_id IS NOT NULL"
            ") "
            "UPDATE invoices i "
            "SET job_id = NULL, quote_id = NULL "
            "FROM ranked r "
            "WHERE i.id = r.id AND r.rn > 1"
        )
    )
    if deduped.rowcount:
        print(
            "[init_db] data migration: detached "
            f"{deduped.rowcount} duplicate invoice(s) from job/quote links"
        )

    # Remove bearer credentials historically duplicated into provider metadata.
    conn.execute(
        text(
            "UPDATE accounting_providers SET token_payload = "
            "token_payload - 'access_token' - 'refresh_token' - 'id_token' "
            "WHERE token_payload ?| ARRAY['access_token', 'refresh_token', 'id_token']"
        )
    )

    # Payment-margin rollout (#478): existing completed Stripe payments start
    # with net_volume equal to their amount; existing invoices start with zero
    # refunded amount. Both are idempotent and safe to re-run.
    conn.execute(
        text(
            "UPDATE payments SET net_volume = amount "
            "WHERE net_volume = 0 AND status = 'completed' AND provider = 'stripe'"
        )
    )
    conn.execute(
        text(
            "UPDATE invoices SET refunded_amount = 0 "
            "WHERE refunded_amount IS NULL OR refunded_amount = 0"
        )
    )

    # PaymentRefund provider refund ID must be unique per tenant so at-least-once
    # webhook delivery cannot double-count refunds.
    conn.execute(
        text(
            "ALTER TABLE payment_refunds DROP CONSTRAINT IF EXISTS "
            "uq_payment_refunds_tenant_provider_refund_id"
        )
    )
    conn.execute(
        text(
            "ALTER TABLE payment_refunds ADD CONSTRAINT "
            "uq_payment_refunds_tenant_provider_refund_id "
            "UNIQUE (tenant_id, provider_refund_id)"
        )
    )

    conn.execute(
        text(
            "CREATE UNIQUE INDEX IF NOT EXISTS uq_invoices_tenant_job_quote "
            "ON invoices (tenant_id, job_id, quote_id) "
            "WHERE job_id IS NOT NULL AND quote_id IS NOT NULL"
        )
    )


def _create_metabase_database(engine) -> None:
    """Create Metabase's own metadata database, owned by the BI role.

    Metabase refuses to boot unless it can migrate its metadata store, but its
    Liquibase migrations ALTER tables by name and clash with the application
    schema (e.g. ``tenants``) — so it gets a dedicated database, never the
    application one. Runs in AUTOCOMMIT: CREATE DATABASE cannot run inside a
    transaction block.
    """
    with engine.connect().execution_options(isolation_level="AUTOCOMMIT") as conn:
        exists = conn.execute(
            text("SELECT 1 FROM pg_database WHERE datname = :db"),
            {"db": METABASE_DATABASE},
        ).first()
        if exists is None:
            conn.exec_driver_sql(f"CREATE DATABASE {METABASE_DATABASE} OWNER {METABASE_ROLE}")


def init_api_schema() -> None:
    """Create the API schema from the current SQLAlchemy models."""
    print("[init_db] Creating SQLAlchemy tables from models")
    engine = create_engine(DATABASE_URL.replace("+asyncpg", ""), hide_parameters=True)
    # Concurrent boots (blue/green deploys, api + admin preDeploy racing) all
    # run this DDL; serialize on a transaction-scoped advisory lock and retry
    # once on the transient deadlock the lock can't prevent (observed on the
    # staging deploy of 2026-09-16, killing the whole deployment).
    for attempt in (1, 2):
        try:
            with engine.begin() as conn, _schema_lock(conn):
                _set_predeploy_timeouts(conn)
                print("[init_db] Stage: schema create/reconcile")
                Base.metadata.create_all(conn)
                # ``create_all`` never issues ``ALTER TABLE`` for new columns on
                # existing tables, so bring the live schema forward for any columns
                # added to the models since the last deploy.
                sync_missing_columns(conn, Base.metadata)
                sync_subscription_entitlement_channels(conn)
                print("[init_db] Stage: role grants")
                _create_app_role(conn)
                _create_metabase_role(conn)
                print("[init_db] Stage: RLS policy sync")
                apply_tenant_rls_sync(conn)
                print("[init_db] Stage: data migrations")
                # Data fixes for existing rows (idempotent, run on every deploy).
                run_data_migrations(conn)
            _create_metabase_database(engine)
            print("[init_db] Stage: metabase database ensured")
            break
        except TimeoutError:
            raise
        except OperationalError as exc:
            error_text = str(exc).lower()
            if "lock timeout" in error_text or "statement timeout" in error_text:
                raise RuntimeError(
                    "[init_db] PreDeploy schema step timed out waiting on a database lock "
                    f"(lock_timeout={INIT_DB_LOCK_TIMEOUT}, "
                    f"statement_timeout={INIT_DB_STATEMENT_TIMEOUT}). "
                    "Inspect pg_stat_activity/pg_blocking_pids in staging and cancel "
                    "only stale non-production blockers before redeploying."
                ) from exc
            if attempt == 1 and "deadlock detected" in error_text:
                print("[init_db] Deadlock during schema init (transient); retrying once")
                continue
            raise

    # Sanity check: every expected tenant-scoped table must have RLS + FORCE.
    with engine.connect() as conn:
        rows = conn.execute(
            text(
                "SELECT c.relname FROM pg_class c JOIN pg_namespace n ON c.relnamespace=n.oid "
                "WHERE n.nspname='public' AND c.relrowsecurity AND c.relforcerowsecurity "
                "ORDER BY c.relname"
            )
        ).all()
        secured = {row[0] for row in rows}
        missing = set(TENANT_SCOPED_TABLES) - secured
        if missing:
            raise RuntimeError(
                f"RLS setup finished but the following tables are not secured: {sorted(missing)}"
            )
        print(f"[init_db] RLS applied to {len(secured)} tenant-scoped tables")


def init_admin_schema() -> None:
    """Create/update Django admin tables."""
    candidates = [
        ROOT / "services" / "admin" / "manage.py",
        ROOT / "manage.py",
    ]
    manage_py = next((p for p in candidates if p.exists()), None)
    if manage_py is None:
        print("[init_db] Django manage.py not found, skipping admin schema")
        return

    admin_dir = manage_py.parent
    print("[init_db] Running Django migrate")
    subprocess.run(
        [sys.executable, "manage.py", "migrate", "--noinput"],
        cwd=admin_dir,
        check=True,
        env={**os.environ, "DJANGO_SETTINGS_MODULE": "admin_project.settings"},
    )


if __name__ == "__main__":
    init_api_schema()
    init_admin_schema()
    print("[init_db] Done")
