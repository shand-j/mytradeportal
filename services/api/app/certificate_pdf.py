"""A4 rendering for reviewable Electrical Installation Condition Reports.

Layout follows the section structure of the BS 7671 model EICR form
(client, reason, installation details, extent/limitations, summary,
observations with classification codes, schedule of test results, supply
characteristics, declaration) in our own presentation. Template wording
changes remain subject to the CERTIFICATE-REVIEW-021 qualified-electrician
review gate; no IET model-form text is reproduced (licence enquiry pending).
"""

from datetime import date
from io import BytesIO
from typing import Any

from fpdf import FPDF

from app.models import ElectricalCertificate, Tenant
from app.pdf import _brand_rgb, _safe_text

_CODE_DEFINITIONS = (
    ("C1", "Danger present. Risk of injury; immediate remedial action required."),
    ("C2", "Potentially dangerous. Urgent remedial action required."),
    ("C3", "Improvement recommended."),
    ("FI", "Further investigation required without delay."),
)


class CertificatePDF(FPDF):
    tenant_name = ""
    brand_color = (15, 30, 38)
    logo_bytes: bytes | None = None
    draft = True

    def header(self) -> None:
        if self.logo_bytes:
            try:
                self.image(BytesIO(self.logo_bytes), x=self.l_margin, y=8, h=12)
                self.set_xy(self.l_margin + 20, 8)
            except Exception:
                self.set_xy(self.l_margin, 8)
        self.set_text_color(*self.brand_color)
        self.set_font("Helvetica", "B", 15)
        self.cell(0, 9, _safe_text(self.tenant_name), new_x="LMARGIN", new_y="NEXT")
        self.set_font("Helvetica", "B", 12)
        self.cell(0, 7, "Electrical Installation Condition Report", new_x="LMARGIN", new_y="NEXT")
        self.set_font("Helvetica", "", 9)
        self.cell(
            0,
            5,
            "DRAFT - competent-person review required" if self.draft else "Issued report",
            new_x="LMARGIN",
            new_y="NEXT",
        )
        self.ln(3)

    def footer(self) -> None:
        self.set_y(-14)
        self.set_font("Helvetica", "", 8)
        self.set_text_color(80)
        self.cell(
            0,
            8,
            f"Page {self.page_no()} of {{nb}} | BS 7671:2018+A4:2026 | My Trade Portal",
            align="C",
        )


def _section(pdf: CertificatePDF, title: str) -> None:
    if pdf.get_y() > pdf.h - 45:
        pdf.add_page()
    pdf.ln(2)
    pdf.set_fill_color(*pdf.brand_color)
    pdf.set_text_color(255, 255, 255)
    pdf.set_font("Helvetica", "B", 10)
    pdf.cell(0, 6, f"  {_safe_text(title)}", fill=True, new_x="LMARGIN", new_y="NEXT")
    pdf.set_text_color(0)
    pdf.set_font("Helvetica", "", 9)
    pdf.ln(1)


def _field(pdf: CertificatePDF, label: str, value: Any) -> None:
    text = _safe_text(value if value not in (None, "") else "Not recorded")
    pdf.set_font("Helvetica", "B", 9)
    pdf.cell(55, 5, _safe_text(label))
    pdf.set_font("Helvetica", "", 9)
    pdf.multi_cell(pdf.w - pdf.l_margin - pdf.r_margin - 55, 5, text, new_x="LMARGIN", new_y="NEXT")


def _table(
    pdf: CertificatePDF,
    headers: list[str],
    widths: list[float],
    rows: list[list[str]],
) -> None:
    pdf.set_font("Helvetica", "B", 8)
    for header, width in zip(headers, widths, strict=True):
        pdf.cell(width, 6, _safe_text(header), border=1)
    pdf.ln()
    pdf.set_font("Helvetica", "", 8)
    for row in rows:
        # Row height from the longest wrapped cell.
        lines = 1
        for text, width in zip(row, widths, strict=True):
            wrapped = pdf.multi_cell(width, 4, _safe_text(text), dry_run=True, output="LINES")
            lines = max(lines, len(wrapped) if isinstance(wrapped, list) else 1)
        height = max(6, lines * 4 + 1)
        if pdf.get_y() + height > pdf.h - 20:
            pdf.add_page()
        x, y = pdf.get_x(), pdf.get_y()
        for text, width in zip(row, widths, strict=True):
            pdf.set_xy(x, y)
            pdf.multi_cell(width, 4, _safe_text(text), border=1)
            # Normalise cell box height so borders align.
            pdf.set_xy(x, y)
            pdf.cell(width, height, "", border=1)
            x += width
        pdf.set_xy(pdf.l_margin, y + height)


def _date(value: Any) -> str:
    if isinstance(value, date):
        return value.strftime("%d/%m/%Y")
    if isinstance(value, str) and value:
        try:
            return date.fromisoformat(value).strftime("%d/%m/%Y")
        except ValueError:
            return value
    return ""


def generate_certificate_pdf(
    certificate: ElectricalCertificate,
    tenant: Tenant,
    logo_bytes: bytes | None = None,
) -> bytes:
    """Render the current report snapshot; issued records remain immutable."""
    payload = certificate.payload
    pdf = CertificatePDF()
    pdf.tenant_name = tenant.name
    pdf.brand_color = _brand_rgb(tenant.primary_color)
    pdf.logo_bytes = logo_bytes
    pdf.draft = certificate.status != "issued"
    pdf.alias_nb_pages()
    pdf.add_page()
    pdf.set_auto_page_break(auto=True, margin=20)

    _section(pdf, "1. Client and installation")
    _field(pdf, "Report reference", certificate.certificate_number or f"Draft {certificate.id}")
    _field(pdf, "Job reference", payload.get("job_reference"))
    _field(pdf, "Client", payload.get("client_name"))
    _field(pdf, "Client address", payload.get("client_address"))
    contact = " | ".join(
        str(part) for part in (payload.get("client_phone"), payload.get("client_email")) if part
    )
    _field(pdf, "Client contact", contact)
    _field(pdf, "Installation address", payload.get("installation_address"))
    _field(pdf, "Premises type", payload.get("premises_type"))
    _field(pdf, "Inspection date", _date(payload.get("inspection_date")))

    _section(pdf, "2. Reason for report, extent and limitations")
    _field(pdf, "Reason for report", payload.get("reason_for_report"))
    _field(pdf, "Extent covered", payload.get("extent"))
    _field(pdf, "Operational limitations", payload.get("limitations"))

    _section(pdf, "3. Summary of condition")
    assessment = str(payload.get("overall_assessment", "needs_review")).replace("_", " ")
    _field(pdf, "Overall assessment", assessment.title())
    if assessment == "unsatisfactory":
        pdf.multi_cell(
            0,
            5,
            "The installation is unsatisfactory for continued use until the C1/C2 "
            "observations in section 4 are remedied.",
            new_x="LMARGIN",
            new_y="NEXT",
        )
    _field(pdf, "Next inspection by", _date(payload.get("next_inspection_date")))

    _section(pdf, "4. Observations and remedial actions")
    observations = [o for o in (payload.get("observations") or []) if isinstance(o, dict)]
    if observations:
        _table(
            pdf,
            ["Code", "Observation", "Circuit / location", "Remedial action"],
            [14, 72, 42, 62],
            [
                [
                    str(o.get("code") or ""),
                    str(o.get("description") or "No description recorded"),
                    " / ".join(
                        str(part)
                        for part in (o.get("circuit_reference"), o.get("location"))
                        if part
                    ),
                    str(o.get("remedial_action") or ""),
                ]
                for o in observations
            ],
        )
    else:
        pdf.multi_cell(0, 6, "No observations recorded.", new_x="LMARGIN", new_y="NEXT")
    pdf.ln(2)
    pdf.set_font("Helvetica", "B", 8)
    pdf.cell(0, 5, "Classification codes", new_x="LMARGIN", new_y="NEXT")
    pdf.set_font("Helvetica", "", 8)
    for code, meaning in _CODE_DEFINITIONS:
        pdf.multi_cell(0, 4, f"{code}: {meaning}", new_x="LMARGIN", new_y="NEXT")

    _section(pdf, "5. Schedule of circuit details and test results")
    circuits = [c for c in (payload.get("circuits") or []) if isinstance(c, dict)]
    if circuits:
        _table(
            pdf,
            ["Circuit", "Description / device", "Rating", "Zs", "IR", "Polarity", "RCD"],
            [28, 66, 18, 20, 22, 20, 16],
            [
                [
                    str(c.get("circuit_reference") or "Not identified"),
                    " | ".join(
                        str(part)
                        for part in (
                            c.get("description"),
                            c.get("protective_device"),
                            c.get("notes"),
                        )
                        if part
                    ),
                    f"{c['rating_amps']} A" if c.get("rating_amps") else "",
                    f"{c['zs_ohms']} ohm" if c.get("zs_ohms") else "",
                    f"{c['insulation_resistance_megohms']} Mohm"
                    if c.get("insulation_resistance_megohms")
                    else "",
                    ""
                    if c.get("polarity_verified") is None
                    else "Verified"
                    if c.get("polarity_verified")
                    else "Not verified",
                    f"{c['rcd_trip_ms']} ms" if c.get("rcd_trip_ms") else "",
                ]
                for c in circuits
            ],
        )
    else:
        pdf.multi_cell(
            0,
            6,
            "No circuit results recorded. These must be completed before issue.",
            new_x="LMARGIN",
            new_y="NEXT",
        )

    _section(pdf, "6. Supply characteristics and distribution equipment")
    _field(pdf, "Supply / distribution", payload.get("supply_details"))
    _field(pdf, "Notes", payload.get("notes"))

    _section(pdf, "7. Declaration")
    _field(pdf, "Inspected and tested by", payload.get("inspector_name"))
    _field(pdf, "Company", payload.get("inspector_company"))
    _field(pdf, "Company address", payload.get("inspector_address"))
    _field(pdf, "Company contact", payload.get("inspector_contact"))
    _field(pdf, "Qualification / scheme ref", payload.get("qualification_reference"))
    if certificate.status == "issued":
        _field(pdf, "Issued by", certificate.issued_by_name)
        _field(
            pdf,
            "Issued at",
            certificate.issued_at.strftime("%d/%m/%Y %H:%M") if certificate.issued_at else None,
        )
        _field(pdf, "Signed attestation", certificate.signature_attestation)
    else:
        pdf.multi_cell(
            0,
            5,
            "This draft has not been issued. A competent electrician must verify the inspection, "
            "test results, observations and current BS 7671 requirements before signing.",
            new_x="LMARGIN",
            new_y="NEXT",
        )

    output = pdf.output()
    return output if isinstance(output, bytes) else bytes(output)
