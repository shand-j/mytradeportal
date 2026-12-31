"""Regressions from 31 Dec 2026 prod journey testing (#696, #733)."""

import pytest
from app.schemas import (
    CertificatePayload,
    InvoiceLineItemCreate,
    QuoteLineItemCreate,
)
from pydantic import ValidationError


def test_certificate_payload_accepts_numeric_circuit_values_from_ai() -> None:
    payload = CertificatePayload.model_validate(
        {
            "overall_assessment": "unsatisfactory",
            "observations": [{"code": "C2", "description": "Cracked socket"}],
            "circuits": [
                {
                    "circuit_reference": 1,
                    "description": "Lighting",
                    "rating_amps": 6,
                    "zs_ohms": 0.85,
                    "insulation_resistance_megohms": 200,
                    "polarity_verified": True,
                    "rcd_trip_ms": 28,
                }
            ],
        }
    )
    circuit = payload.circuits[0]
    assert circuit.circuit_reference == "1"
    assert circuit.rating_amps == "6"
    assert circuit.zs_ohms == "0.85"
    assert circuit.insulation_resistance_megohms == "200"
    assert circuit.rcd_trip_ms == "28"


@pytest.mark.parametrize("model", [QuoteLineItemCreate, InvoiceLineItemCreate])
def test_huge_line_item_total_rejected_not_overflow(model: type) -> None:
    with pytest.raises(ValidationError):
        model(description="x", quantity=100000, unit_price=9999)
    # Large but storable line still accepted.
    ok = model(description="x", quantity=10000, unit_price=9999)
    assert ok.quantity * ok.unit_price == 99990000


def test_certificate_payload_tolerates_ai_variants() -> None:
    payload = CertificatePayload.model_validate(
        {
            "overall_assessment": "Unsatisfactory - remedials required",
            "inspection_date": "31 December 2026",
            "next_inspection_date": "5 years",
            "observations": [{"code": "c2", "description": "Cracked socket"}],
            "circuits": [{"circuit_reference": "1", "polarity_verified": "yes"}],
        }
    )
    assert payload.overall_assessment == "unsatisfactory"
    assert payload.inspection_date is None
    assert payload.next_inspection_date is None
    assert payload.observations[0].code == "C2"
    assert payload.circuits[0].polarity_verified is True
