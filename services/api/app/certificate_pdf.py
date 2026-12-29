"""A4 rendering for reviewable Electrical Installation Condition Reports."""

from datetime import date
from io import BytesIO
from typing import Any

from fpdf import FPDF

from app.models import ElectricalCertificate, Tenant
from app.pdf import _brand_rgb, _safe_text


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
    pdf.set_text_color(*pdf.brand_color)
    pdf.set_font("Helvetica", "B", 11)
    pdf.cell(0, 7, title, new_x="LMARGIN", new_y="NEXT")
    pdf.set_text_color(0)
    pdf.set_font("Helvetica", "", 9)


def _field(pdf: CertificatePDF, label: str, value: Any) -> None:
    text = _safe_text(value if value not in (None, "") else "Not recorded")
    pdf.set_font("Helvetica", "B", 9)
    pdf.multi_cell(0, 5, _safe_text(label), new_x="LMARGIN", new_y="NEXT")
    pdf.set_font("Helvetica", "", 9)
    pdf.multi_cell(0, 5, text, new_x="LMARGIN", new_y="NEXT")
    pdf.ln(1)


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

    _section(pdf, "Report identity")
    _field(pdf, "Report reference", certificate.certificate_number or f"Draft {certificate.id}")
    _field(pdf, "Client", payload.get("client_name"))
    _field(pdf, "Client address", payload.get("client_address"))
    _field(pdf, "Installation address", payload.get("installation_address"))
    _field(pdf, "Inspection date", _date(payload.get("inspection_date")))
    _field(pdf, "Inspected and tested by", payload.get("inspector_name"))
    _field(pdf, "Qualification / scheme reference", payload.get("qualification_reference"))

    _section(pdf, "Installation, extent and limitations")
    _field(pdf, "Supply and distribution equipment", payload.get("supply_details"))
    _field(pdf, "Extent covered", payload.get("extent"))
    _field(pdf, "Operational limitations", payload.get("limitations"))
    _field(
        pdf,
        "Overall assessment",
        str(payload.get("overall_assessment", "needs_review")).replace("_", " "),
    )
    _field(pdf, "Next inspection recommended by", _date(payload.get("next_inspection_date")))

    _section(pdf, "Schedule of circuit details and test results")
    circuits = payload.get("circuits") or []
    if not circuits:
        pdf.multi_cell(0, 6, "No circuit results recorded. These must be completed before issue.")
    for circuit in circuits:
        if not isinstance(circuit, dict):
            continue
        reference = circuit.get("circuit_reference") or "Circuit not identified"
        details = [
            circuit.get("description"),
            circuit.get("protective_device"),
            circuit.get("rating_amps") and f"Rating: {circuit['rating_amps']} A",
            circuit.get("zs_ohms") and f"Zs: {circuit['zs_ohms']} ohms",
            circuit.get("insulation_resistance_megohms")
            and f"IR: {circuit['insulation_resistance_megohms']} Mohms",
            circuit.get("polarity_verified") is not None
            and f"Polarity: {'verified' if circuit['polarity_verified'] else 'not verified'}",
            circuit.get("rcd_trip_ms") and f"RCD trip: {circuit['rcd_trip_ms']} ms",
            circuit.get("notes"),
        ]
        pdf.set_font("Helvetica", "B", 9)
        pdf.multi_cell(0, 5, _safe_text(reference), new_x="LMARGIN", new_y="NEXT")
        pdf.set_font("Helvetica", "", 9)
        pdf.multi_cell(
            0,
            5,
            _safe_text(
                " | ".join(str(item) for item in details if item) or "No test results recorded"
            ),
            new_x="LMARGIN",
            new_y="NEXT",
        )
        pdf.ln(2)

    _section(pdf, "Observations and remedial actions")
    observations = payload.get("observations") or []
    if not observations:
        pdf.multi_cell(0, 6, "No observations recorded.")
    for observation in observations:
        if not isinstance(observation, dict):
            continue
        heading = " | ".join(
            str(item)
            for item in [
                observation.get("code"),
                observation.get("circuit_reference"),
                observation.get("location"),
            ]
            if item
        )
        pdf.set_font("Helvetica", "B", 9)
        pdf.multi_cell(0, 5, _safe_text(heading), new_x="LMARGIN", new_y="NEXT")
        pdf.set_font("Helvetica", "", 9)
        pdf.multi_cell(
            0,
            5,
            _safe_text(observation.get("description") or "No description recorded"),
            new_x="LMARGIN",
            new_y="NEXT",
        )
        if observation.get("remedial_action"):
            pdf.multi_cell(
                0,
                5,
                _safe_text(f"Remedial action: {observation['remedial_action']}"),
                new_x="LMARGIN",
                new_y="NEXT",
            )
        pdf.ln(2)

    _section(pdf, "Notes and issue record")
    _field(pdf, "Notes", payload.get("notes"))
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
        )

    output = pdf.output()
    return output if isinstance(output, bytes) else bytes(output)
