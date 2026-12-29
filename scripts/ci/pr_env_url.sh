#!/usr/bin/env bash
# Resolve the public URLs of a Railway PR environment for a GitHub PR.
#
# Usage: scripts/ci/pr_env_url.sh <pr-number>
#
# Resolution order (first hit wins), for both the api and landing services:
#   1. Explicit overrides: RAILWAY_PR_API_URL / RAILWAY_PR_LANDING_URL env vars.
#   2. Railway GraphQL API discovery:
#        - find the ephemeral environment Railway's GitHub integration created
#          for this PR (meta.prNumber first, then a "<project>-pr-<number>"
#          name pattern), then
#        - list each service's service domains and pick the first ACTIVE
#          Railway-generated (.up.railway.app) domain, oldest first.
#
# Auth: RAILWAY_TOKEN (a Railway account/workspace API token) sent as
# `Authorization: Bearer`. Note: recent Railway CLI versions (observed on
# v5.28) reject newer workspace tokens with "Invalid RAILWAY_TOKEN", which is
# why this script talks to the GraphQL API directly instead of shelling out.
# The project is resolved from RAILWAY_PROJECT_ID (CI) or the CLI's linked
# project config (.railway/config.json, local use).
#
# Output (also appendable to GITHUB_OUTPUT):
#   env_id=<Railway environment id>
#   api_url=<https://...>
#   landing_url=<https://...>
#
# Exit codes: 0 = resolved, 2 = usage error, 3 = retryable not-ready state
#                 (for example no PR env found yet),
#             4 = PR env found but a service has no public domain,
#             5 = authorization/visibility issue (non-retryable).

set -euo pipefail

PR_NUMBER="${1:-${PR_NUMBER:-}}"
if [[ -z "$PR_NUMBER" ]]; then
  echo "usage: $0 <pr-number>  (or set PR_NUMBER)" >&2
  exit 2
fi

PR_NUMBER="$PR_NUMBER" python3 <<'PY'
import json
import os
import re
import sys
import urllib.error
import urllib.request

pr_number = os.environ["PR_NUMBER"]
token = os.environ.get("RAILWAY_TOKEN", "")
project_id = os.environ.get("RAILWAY_PROJECT_ID", "")
if not token:
    print("RAILWAY_TOKEN is not set", file=sys.stderr)
    sys.exit(3)
if not project_id:
    cfg_path = os.path.expanduser("~/.railway/config.json")
    try:
        with open(cfg_path) as fh:
            projects = json.load(fh).get("projects", {})
        project_id = next(
            (p.get("project") for p in projects.values() if p.get("project")), ""
        )
    except (OSError, json.JSONDecodeError):
        project_id = ""
if not project_id:
    print(
        "no project: set RAILWAY_PROJECT_ID or link a project (railway link)",
        file=sys.stderr,
    )
    sys.exit(3)

API = os.environ.get("RAILWAY_API_URL", "https://backboard.railway.com/graphql/v2")


# Account/workspace tokens authenticate as Bearer; project tokens must use
# the Project-Access-Token header. Try Bearer first and fall back once on
# "Not Authorized", remembering the scheme that worked for subsequent calls.
auth_scheme = "bearer"


def gql(query: str, variables: dict | None = None) -> dict:
    global auth_scheme
    for attempt in range(2):
        scheme = auth_scheme if attempt == 0 else (
            "project-token" if auth_scheme == "bearer" else "bearer"
        )
        headers = {
            "Content-Type": "application/json",
            # Cloudflare on backboard blocks the default Python-urllib UA (1010).
            "User-Agent": "curl/8.0",
        }
        if scheme == "bearer":
            headers["Authorization"] = f"Bearer {token}"
        else:
            headers["project-access-token"] = token
        req = urllib.request.Request(
            API,
            data=json.dumps({"query": query, "variables": variables or {}}).encode(),
            headers=headers,
        )
        try:
            with urllib.request.urlopen(req, timeout=30) as resp:
                payload = json.load(resp)
        except urllib.error.HTTPError as exc:
            body = exc.read()[:200].decode(errors="replace")
            print(f"Railway API HTTP {exc.code}: {body}", file=sys.stderr)
            sys.exit(3)
        except urllib.error.URLError as exc:
            print(f"Railway API unreachable: {exc}", file=sys.stderr)
            sys.exit(3)
        errors = payload.get("errors") or []
        if any("Not Authorized" in str(e.get("message", "")) for e in errors):
            continue
        if errors:
            print(f"Railway API error: {errors}", file=sys.stderr)
            sys.exit(3)
        auth_scheme = scheme
        return payload["data"]
    print(
        "Railway API: Not Authorized with both Bearer and project-access-token auth",
        file=sys.stderr,
    )
    sys.exit(3)


# 1. Find the PR's ephemeral environment.
data = gql(
    """
    query ($id: String!) {
      project(id: $id) {
        environments { edges { node { id name isEphemeral meta { prNumber } } } }
      }
    }
    """,
    {"id": project_id},
)
nodes = [e["node"] for e in data["project"]["environments"]["edges"] if e.get("node")]
pattern = re.compile(rf"(?:^|[-_])pr-{re.escape(pr_number)}(?:[-_.]|$)", re.IGNORECASE)


def is_pr_env(node: dict) -> bool:
    meta = node.get("meta") or {}
    try:
        if int(meta.get("prNumber")) == int(pr_number):
            return True
    except (TypeError, ValueError):
        pass
    return bool(node.get("name") and pattern.search(str(node["name"])))


envs = [n for n in nodes if n.get("isEphemeral") and is_pr_env(n)]
if not envs:
    # CI tokens that can only see the default production environment cannot
    # discover Railway's ephemeral PR environments. That is an auth/scope
    # problem, not a provisioning delay, so fail fast with an actionable hint.
    only_production_visible = (
        len(nodes) == 1 and (nodes[0].get("name") or "").lower() == "production"
    )
    if only_production_visible:
        print(
            "authorization failure discovering PR environments: token can only "
            "see 'production'. Configure GitHub secret RAILWAY_TOKEN_PR_VERIFY "
            "(or RAILWAY_TOKEN fallback) as a "
            "Railway account/workspace API token with read access to all "
            "project environments; project-scoped tokens that expose only "
            "production are insufficient for PR verification.",
            file=sys.stderr,
        )
        sys.exit(5)
    available = ", ".join(n.get("name", "?") for n in nodes) or "(none)"
    print(
        f"no ephemeral PR environment found for PR #{pr_number}; "
        f"available: {available}. Railway creates it when the PR opens - re-run shortly.",
        file=sys.stderr,
    )
    sys.exit(3)
env = sorted(envs, key=lambda n: n["name"])[0]
print(f"env_id={env['id']}")

# 2. List service domains in that environment.
data = gql(
    """
    query ($id: String!) {
      environment(id: $id) {
        serviceInstances {
          edges { node { serviceName domains { serviceDomains { domain targetPort syncStatus createdAt } } } }
        }
      }
    }
    """,
    {"id": env["id"]},
)
instances = [
    e["node"] for e in data["environment"]["serviceInstances"]["edges"] if e.get("node")
]


def url_reachable(url: str) -> bool:
    """Return True when the public URL serves a non-error response.

    Used only for the landing service: Railway can expose multiple active
    service domains during a PR-environment redeploy, and the oldest domain
    may briefly 404 while a newer deployment domain is already serving.
    """
    for method in ("HEAD", "GET"):
        req = urllib.request.Request(
            url,
            method=method,
            headers={"User-Agent": "curl/8.0"},
        )
        try:
            with urllib.request.urlopen(req, timeout=10) as resp:
                return 200 <= resp.status < 400
        except urllib.error.HTTPError as exc:
            if method == "HEAD" and exc.code == 405:
                continue
            return False
        except urllib.error.URLError:
            return False
    return False


def service_url(service: str) -> str | None:
    for inst in instances:
        if inst.get("serviceName") != service:
            continue
        domains = (inst.get("domains") or {}).get("serviceDomains") or []
        active = [
            d
            for d in domains
            if d.get("domain")
            and d["domain"].endswith(".up.railway.app")
            and d.get("syncStatus") in (None, "ACTIVE")
        ]
        if not active:
            continue
        active.sort(key=lambda d: d.get("createdAt") or "")
        if service == "landing":
            # Prefer the oldest reachable domain; fall back to retrying if
            # none are serving yet.
            for d in active:
                url = f"https://{d['domain']}"
                if url_reachable(url):
                    return url
            return None
        return f"https://{active[0]['domain']}"
    return None


missing = []
for svc, var in (("api", "api_url"), ("landing", "landing_url")):
    override = os.environ.get(f"RAILWAY_PR_{var.upper()}", "")
    if override:
        print(f"{var}={override}")
        continue
    url = service_url(svc)
    if not url:
        missing.append(svc)
        continue
    print(f"{var}={url}")

if missing:
    print(
        f"no active Railway service domain for: {', '.join(missing)} "
        f"in environment '{env['name']}'",
        file=sys.stderr,
    )
    sys.exit(4)
PY
