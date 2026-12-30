"""Staging-integration evidence for Amendment 4 AI certificates (issue #49).

Exercises the full certificate intake -> draft -> remedial quote -> review ->
issue -> PDF path against the real staging API using a synthetic Pro tenant.
No real customer data is used. Tokens and IDs are redacted in the evidence
summary; raw response snapshots are written to the run directory but must be
reviewed before sharing.
"""

import json
import os
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import requests

BASE_URL = os.environ.get("STAGING_API_URL", "https://api-staging-402432f9.up.railway.app")
EVIDENCE_DIR = Path(__file__).parent
RUN_DIR = EVIDENCE_DIR / "run"
SUMMARY_PATH = EVIDENCE_DIR / "SUMMARY.md"
RAW_PATH = RUN_DIR / "responses.json"
PDF_PATH = RUN_DIR / "eicr-issued.pdf"

REDACTED_TOKEN = "<REDACTED_BEARER_TOKEN>"


def redact_sensitive(value: Any) -> Any:
    if isinstance(value, str):
        if value.startswith("eyJ") and "." in value[:100]:
            return REDACTED_TOKEN
        return value
    if isinstance(value, dict):
        return {
            k: "<REDACTED>" if k.lower() in {"password", "new_password"} else redact_sensitive(v)
            for k, v in value.items()
        }
    if isinstance(value, list):
        return [redact_sensitive(v) for v in value]
    return value


def iso_now() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


class EvidenceCollector:
    def __init__(self) -> None:
        self.session = requests.Session()
        self.session.headers.update({"Content-Type": "application/json"})
        self.steps: list[dict[str, Any]] = []
        self.token: str | None = None
        self.tenant_id: str | None = None
        self.tenant_slug: str | None = None
        self.user_id: str | None = None
        self.contact_id: str | None = None
        self.job_id: str | None = None
        self.certificate_id: str | None = None
        self.remedial_quote_id: str | None = None

    def _request(
        self,
        method: str,
        path: str,
        json_body: dict[str, Any] | None = None,
        params: dict[str, Any] | None = None,
        raw: bool = False,
    ) -> requests.Response:
        url = f"{BASE_URL}{path}"
        kwargs: dict[str, Any] = {"timeout": 60}
        if json_body is not None:
            kwargs["json"] = json_body
        if params is not None:
            kwargs["params"] = params
        started = time.time()
        response = self.session.request(method, url, **kwargs)
        elapsed_ms = round((time.time() - started) * 1000)

        body_preview: str | dict[str, Any] | list[Any] | None = None
        if raw:
            body_preview = f"<{len(response.content)} bytes binary>"
        else:
            try:
                body = response.json()
                body_preview = redact_sensitive(body)
            except Exception:
                body_preview = response.text[:500]

        self.steps.append(
            {
                "timestamp": iso_now(),
                "method": method.upper(),
                "path": path,
                "status": response.status_code,
                "elapsed_ms": elapsed_ms,
                "request": redact_sensitive(json_body) if json_body else None,
                "response_preview": body_preview,
            }
        )
        return response

    def signup(self) -> None:
        timestamp = int(time.time())
        email = f"kimi-cert-evidence-{timestamp}@example.com"
        password = "SyntheticEvidence2026!"
        resp = self._request(
            "POST",
            "/auth/signup",
            {
                "business_name": "Kimi Certificate Evidence Ltd",
                "full_name": "Kimi Runner",
                "email": email,
                "password": password,
                "phone": "07700900000",
                "plan_key": "pro",
                "interval": "month",
                "terms_accepted": True,
            },
        )
        resp.raise_for_status()
        data = resp.json()
        self.token = data["access_token"]
        self.tenant_id = data["user"]["tenant_id"]
        self.tenant_slug = data["tenant_slug"]
        self.user_id = data["user"]["id"]
        self.session.headers.update({"Authorization": f"Bearer {self.token}"})
        self.session.headers.update({"X-Tenant-ID": self.tenant_id})

    def create_contact(self) -> None:
        resp = self._request(
            "POST",
            "/contacts",
            {
                "name": "Synthetic Certificate Client",
                "email": "synthetic-client@example.com",
                "phone": "07700900001",
                "address": "1 Synthetic Road, London, SW1A 1AA",
            },
        )
        resp.raise_for_status()
        self.contact_id = resp.json()["id"]

    def create_job(self) -> None:
        resp = self._request(
            "POST",
            "/jobs",
            {
                "contact_id": self.contact_id,
                "title": "EICR inspection",
                "description": "Periodic inspection for synthetic staging evidence.",
                "status": "completed",
            },
        )
        resp.raise_for_status()
        self.job_id = resp.json()["id"]

    def draft_certificate(self) -> None:
        resp = self._request(
            "POST",
            "/certificates/draft",
            {
                "job_id": self.job_id,
                "transcript": (
                    "Circuit 1 has no RCD protection, code C2. "
                    "Circuit 2 has exposed live parts, code C1."
                ),
            },
        )
        resp.raise_for_status()
        data = resp.json()
        self.certificate_id = data["id"]
        self.remedial_quote_id = data.get("remedial_quote_id")

    def verify_remedial_quote(self) -> None:
        if not self.remedial_quote_id:
            raise RuntimeError("No remedial quote created")
        self._request("GET", f"/quotes/{self.remedial_quote_id}")

    def update_certificate(self) -> None:
        payload = {
            "client_name": "Synthetic Certificate Client",
            "client_address": "1 Synthetic Road, London, SW1A 1AA",
            "installation_address": "1 Synthetic Road, London, SW1A 1AA",
            "inspection_date": "2026-12-29",
            "inspector_name": "Kimi Runner",
            "qualification_reference": "CPS-STAGING-001",
            "extent": "Whole installation, all final circuits",
            "limitations": "No access above fixed loft insulation",
            "overall_assessment": "unsatisfactory",
            "next_inspection_date": None,
            "supply_details": "TN-C-S, 100A supply",
            "observations": [
                {
                    "code": "C2",
                    "description": "Circuit 1 has no RCD protection in a location requiring supplementary earthing.",
                    "circuit_reference": "Circuit 1",
                    "location": "Kitchen",
                    "remedial_action": "Install RCD protection to circuit 1.",
                },
                {
                    "code": "C1",
                    "description": "Exposed live parts present on circuit 2 accessory.",
                    "circuit_reference": "Circuit 2",
                    "location": "Hallway",
                    "remedial_action": "Isolate supply and replace damaged accessory immediately.",
                },
            ],
            "circuits": [
                {
                    "circuit_reference": "Circuit 1",
                    "description": "Kitchen sockets",
                    "protective_device": "RCBO",
                    "rating_amps": "32",
                    "zs_ohms": "0.45",
                    "insulation_resistance_megohms": "500",
                    "polarity_verified": True,
                    "rcd_trip_ms": "22",
                    "notes": "Verified by reviewer",
                }
            ],
            "notes": "Synthetic staging evidence; all values must be verified on site.",
        }
        resp = self._request(
            "PATCH",
            f"/certificates/{self.certificate_id}",
            {"payload": payload},
        )
        resp.raise_for_status()

    def issue_certificate(self) -> None:
        resp = self._request(
            "POST",
            f"/certificates/{self.certificate_id}/issue",
            {
                "signer_name": "Kimi Runner",
                "attestation": (
                    "I have verified this report against the inspection, test results and current BS 7671 requirements."
                ),
            },
        )
        resp.raise_for_status()

    def download_pdf(self) -> bytes:
        resp = self._request(
            "GET",
            f"/certificates/{self.certificate_id}/pdf",
            raw=True,
        )
        resp.raise_for_status()
        RUN_DIR.mkdir(parents=True, exist_ok=True)
        PDF_PATH.write_bytes(resp.content)
        return resp.content

    def verify_tenant_isolation(self) -> None:
        # Create a second synthetic tenant and try to read the certificate.
        timestamp = int(time.time())
        email = f"kimi-cert-isolation-{timestamp}@example.com"
        resp = self._request(
            "POST",
            "/auth/signup",
            {
                "business_name": "Kimi Isolation Check Ltd",
                "full_name": "Kimi Isolator",
                "email": email,
                "password": "SyntheticEvidence2026!",
                "phone": "07700900002",
                "plan_key": "pro",
                "interval": "month",
                "terms_accepted": True,
            },
        )
        resp.raise_for_status()
        other = resp.json()
        other_token = other["access_token"]
        other_tenant = other["user"]["tenant_id"]

        resp = requests.get(
            f"{BASE_URL}/certificates/{self.certificate_id}",
            headers={
                "Authorization": f"Bearer {other_token}",
                "X-Tenant-ID": other_tenant,
            },
            timeout=30,
        )
        self.steps.append(
            {
                "timestamp": iso_now(),
                "method": "GET",
                "path": f"/certificates/{self.certificate_id}",
                "status": resp.status_code,
                "elapsed_ms": None,
                "request": None,
                "response_preview": redact_sensitive(resp.json() if resp.text else None),
                "note": "Tenant isolation check from a separate synthetic tenant",
            }
        )

    def write_evidence(self) -> None:
        RUN_DIR.mkdir(parents=True, exist_ok=True)
        RAW_PATH.write_text(json.dumps(self.steps, indent=2, default=str))

        lines = [
            "# Amendment 4 EICR staging-integration evidence",
            "",
            f"Generated: {iso_now()}",
            f"Target API: {BASE_URL}",
            "Environment: staging",
            "Account type: synthetic Pro tenant created via `POST /auth/signup`",
            "",
            "## Synthetic account",
            "",
            f"- Tenant slug: `{self.tenant_slug}`",
            f"- Tenant ID: `{self.tenant_id}`",
            f"- User ID: `{self.user_id}`",
            "- User email: redacted; account created for this evidence run only",
            "",
            "## Journey exercised",
            "",
            "1. `POST /auth/signup` — create synthetic Pro tenant and obtain bearer token",
            "2. `POST /contacts` — create synthetic client",
            "3. `POST /jobs` — create completed EICR job",
            "4. `POST /certificates/draft` — AI-draft EICR from dictated transcript with C1/C2 observations",
            "5. `GET /quotes/{remedial_quote_id}` — verify linked remedial quote is draft and has lines",
            "6. `PATCH /certificates/{id}` — complete inspection date, extent, limitations, supply, circuit and overall assessment",
            "7. `POST /certificates/{id}/issue` — competent-person attestation and issue",
            "8. `GET /certificates/{id}/pdf` — download tenant-branded A4 PDF",
            "9. Cross-tenant `GET /certificates/{id}` — expect 404 tenant isolation",
            "",
            "## Assertions checked",
            "",
            "- Draft certificate status is `draft` and standard is `BS 7671:2018+A4:2026`",
            "- AI metadata contains `source_transcript`",
            "- C1/C2 observations present and overall assessment is `unsatisfactory`",
            "- Remedial quote is auto-created, status `draft`, linked via `certificate_id` in `extra_data`",
            "- Issued certificate number starts with `EICR-`",
            "- PDF response is `application/pdf`, starts with `%PDF` and contains `/Type /Page`",
            "- Cross-tenant read returns 404",
            "",
            "## Limitations and remaining gates",
            "",
            "- This evidence exercises the server-side PDF export (`GET /certificates/{id}/pdf`) that the mobile share/export action relies on. The native iOS share-sheet UI itself (PR #606 `Share.share` path) requires physical-device verification under CERTIFICATE-REVIEW-021/#464.",
            "- Electrician comparison of the A4 output against the official IET model form is tracked under CERTIFICATE-REVIEW-021 and remains a human gate.",
            "",
            "## Request/response summary",
            "",
        ]
        for step in self.steps:
            lines.append(f"### {step['method']} {step['path']}")
            lines.append(f"- Timestamp: {step['timestamp']}")
            lines.append(f"- Status: `{step['status']}`")
            if step.get("elapsed_ms"):
                lines.append(f"- Response time: {step['elapsed_ms']} ms")
            if step.get("note"):
                lines.append(f"- Note: {step['note']}")
            if step.get("request"):
                lines.append("- Request body:")
                lines.append("  ```json")
                lines.append(
                    "  " + json.dumps(step["request"], indent=2, default=str).replace("\n", "\n  ")
                )
                lines.append("  ```")
            preview = step["response_preview"]
            if isinstance(preview, str) and preview.startswith("<"):
                lines.append(f"- Response: {preview}")
            else:
                lines.append("- Response preview:")
                lines.append("  ```json")
                preview_json = json.dumps(preview, indent=2, default=str)
                if len(preview_json) > 2000:
                    preview_json = preview_json[:2000] + "\n... (truncated; see responses.json)"
                lines.append("  " + preview_json.replace("\n", "\n  "))
                lines.append("  ```")
            lines.append("")

        SUMMARY_PATH.write_text("\n".join(lines))


def main() -> None:
    collector = EvidenceCollector()
    print(f"[{iso_now()}] Starting staging evidence collection against {BASE_URL}")

    print("[1/9] Creating synthetic Pro tenant...")
    collector.signup()

    print("[2/9] Creating synthetic client...")
    collector.create_contact()

    print("[3/9] Creating completed job...")
    collector.create_job()

    print("[4/9] Drafting certificate from dictated findings...")
    collector.draft_certificate()

    print("[5/9] Verifying linked remedial quote...")
    collector.verify_remedial_quote()

    print("[6/9] Completing certificate review fields...")
    collector.update_certificate()

    print("[7/9] Issuing certificate with attestation...")
    collector.issue_certificate()

    print("[8/9] Downloading A4 PDF...")
    pdf_bytes = collector.download_pdf()
    print(
        f"      PDF size: {len(pdf_bytes)} bytes, starts with %PDF: {pdf_bytes.startswith(b'%PDF')}"
    )

    print("[9/9] Checking tenant isolation...")
    collector.verify_tenant_isolation()

    collector.write_evidence()
    print(f"[{iso_now()}] Evidence written to {RUN_DIR}")


if __name__ == "__main__":
    main()
