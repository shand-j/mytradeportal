"""Pydantic schemas for API requests and responses."""

import math
from datetime import UTC, date, datetime
from decimal import Decimal, InvalidOperation
from typing import Annotated, Any, Literal
from urllib.parse import urlparse
from uuid import UUID

from pydantic import (
    AliasChoices,
    BaseModel,
    ConfigDict,
    EmailStr,
    Field,
    computed_field,
    field_validator,
    model_validator,
)

from app.preferred_dates import format_preferred_date

PositiveLineQuantity = Annotated[Decimal, Field(gt=0, max_digits=10, decimal_places=2)]
PositiveLineUnitPrice = Annotated[Decimal, Field(gt=0, max_digits=12, decimal_places=4)]
NonNegativeDocumentVatRate = Annotated[Decimal, Field(ge=0, le=1, max_digits=5, decimal_places=2)]
NonNegativeEstimatedHours = Annotated[Decimal, Field(ge=0, max_digits=6, decimal_places=2)]


def _strip_non_empty(value: str, *, field: str) -> str:
    stripped = value.strip()
    if not stripped:
        raise ValueError(f"{field} must not be empty")
    return stripped


def _finite_decimal(value: Decimal | None, *, field: str) -> Decimal | None:
    if value is None:
        return None
    if not value.is_finite():
        raise ValueError(f"{field} must be a finite decimal")
    return value


# ---------------------------------------------------------------------------
# Tenant
# ---------------------------------------------------------------------------


class TenantCreate(BaseModel):
    slug: str = Field(..., min_length=2, max_length=63)
    name: str = Field(..., min_length=1, max_length=255)
    # Business contact details captured in onboarding; persisted on the tenant
    # so Settings shows them (previously dropped at registration).
    phone: str | None = Field(default=None, max_length=50)
    address: str | None = Field(default=None, max_length=2000)
    postcode: str | None = Field(default=None, max_length=20)
    # Public contact email (portal "Email us" chip, quote/invoice Reply-To).
    # Defaults to the admin's work email when not given explicitly.
    email: EmailStr | None = None
    # Selected launch tier; older native clients omit it and retain Sole Trader.
    plan_key: str = "sole_trader"

    # Optional atomic bootstrap of the tenant's first admin user. All three
    # fields must be provided together; when omitted only the tenant is
    # created (used by tests and seed scripts).
    admin_email: EmailStr | None = None
    admin_password: str | None = Field(default=None, min_length=8, max_length=128)
    admin_name: str | None = Field(default=None, min_length=1, max_length=255)
    terms_accepted: Literal[True] | None = None

    @field_validator("admin_email")
    @classmethod
    def _normalize_admin_email(cls, v: EmailStr | None) -> str | None:
        """Store lowercase: EmailStr lowercases the domain but preserves the
        local-part case as typed, and every login lookup is (now) case-insensitive
        on lowercase — mixed-case storage is what locked onboarding admins out."""
        return str(v).strip().lower() if v is not None else None

    @model_validator(mode="after")
    def _admin_fields_all_or_none(self) -> "TenantCreate":
        provided = (self.admin_email, self.admin_password, self.admin_name)
        if any(v is not None for v in provided) and not all(v is not None for v in provided):
            raise ValueError("admin_email, admin_password and admin_name must be provided together")
        if self.terms_accepted and not all(v is not None for v in provided):
            raise ValueError("Legal acceptance requires the first administrator account")
        return self


class EmailAvailabilityRead(BaseModel):
    """Result of the onboarding email-availability pre-flight check."""

    email: str
    available: bool


class TenantSlugAvailabilityRead(BaseModel):
    slug: str
    available: bool
    reason: str | None = None


class TenantUpdate(BaseModel):
    # Accept both snake_case (what the mobile app sends) and camelCase
    # aliases (legacy web client) for every field.
    model_config = ConfigDict(populate_by_name=True)

    name: str | None = Field(default=None, min_length=1, max_length=255)
    slug: str | None = Field(default=None, min_length=2, max_length=63)
    settings: dict[str, Any] | None = None

    # Business details
    email: str | None = Field(default=None, alias="email")
    phone: str | None = Field(default=None, alias="phone")
    website: str | None = Field(default=None, alias="website")
    address: str | None = Field(default=None, alias="address")
    postcode: str | None = Field(default=None, alias="postcode")

    # Branding
    logo_url: str | None = Field(default=None, alias="logoUrl")
    primary_color: str | None = Field(default=None, alias="primaryColor")
    secondary_color: str | None = Field(default=None, alias="secondaryColor")

    # Pricing
    hourly_labour_rate: float | None = Field(default=None, alias="hourlyLaborRate")
    daily_labour_rate: float | None = Field(default=None, alias="dailyLaborRate")
    mate_daily_rate: float | None = Field(default=None, alias="mateDailyRate")
    mate_percent: float | None = Field(default=None, alias="matePercent")
    markup_percentage: float | None = Field(default=None, alias="markupPercentage")
    min_margin_percent: float | None = Field(default=None, alias="minMarginPercent")
    price_tolerance_percent: float | None = Field(default=None, alias="priceTolerancePercent")
    minimum_charge: float | None = Field(default=None, alias="minimumCharge")
    vat_rate: float | None = Field(default=None, alias="vatRate")

    # Plan / integrations
    plan_tier: str | None = Field(default=None, alias="planTier")
    google_place_id: str | None = Field(default=None, alias="googlePlaceId")
    # Public review link (Google Reviews etc.) surfaced on the customer portal.
    review_url: str | None = Field(default=None, alias="reviewUrl")

    # Workload metrics captured during onboarding (feed the client-side
    # time-saved metric; persisted verbatim into tenant.settings).
    quotes_per_week: int | None = Field(default=None, alias="quotesPerWeek")
    avg_minutes_per_quote: int | None = Field(default=None, alias="avgMinutesPerQuote")

    @field_validator("website")
    @classmethod
    def validate_website(cls, value: str | None) -> str | None:
        if value is None or not value.strip():
            return None
        parsed = urlparse(value.strip())
        if (
            parsed.scheme not in {"http", "https"}
            or not parsed.hostname
            or "." not in parsed.hostname
        ):
            raise ValueError("website must be a valid http:// or https:// URL")
        return value.strip()

    @field_validator("review_url")
    @classmethod
    def validate_review_url(cls, value: str | None) -> str | None:
        if value is None or not value.strip():
            return None
        parsed = urlparse(value.strip())
        if parsed.scheme != "https" or not parsed.hostname or "." not in parsed.hostname:
            raise ValueError("review_url must be a valid https:// URL")
        return value.strip()

    @field_validator("quotes_per_week", "avg_minutes_per_quote")
    @classmethod
    def validate_workload_metric(cls, value: int | None) -> int | None:
        if value is not None and value < 0:
            raise ValueError("workload metrics must be zero or positive")
        return value

    @field_validator("settings")
    @classmethod
    def validate_settings_urls_and_metrics(
        cls, value: dict[str, Any] | None
    ) -> dict[str, Any] | None:
        if value is None:
            return None
        website = value.get("website")
        if isinstance(website, str) and website.strip():
            parsed = urlparse(website.strip())
            if (
                parsed.scheme not in {"http", "https"}
                or not parsed.hostname
                or "." not in parsed.hostname
            ):
                raise ValueError("website must be a valid http:// or https:// URL")
        review_url = value.get("review_url") or value.get("reviewUrl")
        if isinstance(review_url, str) and review_url.strip():
            parsed = urlparse(review_url.strip())
            if parsed.scheme != "https" or not parsed.hostname or "." not in parsed.hostname:
                raise ValueError("review_url must be a valid https:// URL")
        for key in (
            "quotes_per_week",
            "quotesPerWeek",
            "avg_minutes_per_quote",
            "avgMinutesPerQuote",
        ):
            metric = value.get(key)
            if metric is None:
                continue
            if isinstance(metric, bool) or not isinstance(metric, int) or metric < 0:
                raise ValueError("workload metrics must be zero or positive whole numbers")
        return value

    @field_validator("vat_rate")
    @classmethod
    def _normalize_vat_rate_percent(cls, value: float | None) -> float | None:
        if value is None:
            return None
        if not math.isfinite(value):
            raise ValueError("vatRate must be finite")
        if value < 0 or value > 100:
            raise ValueError("vatRate must be between 0 and 100")
        # Public tenant setting contract is percentage points (20 = 20%).
        # Accept historical fraction input for compatibility and normalize.
        return value * 100 if 0 < value <= 1 else value


class TenantRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    slug: str
    code: str | None = None
    name: str
    is_active: bool
    settings: dict[str, Any]
    paddle_sandbox: bool
    created_at: datetime
    updated_at: datetime

    # Business details
    email: str = Field(default="", serialization_alias="email")
    phone: str = Field(default="", serialization_alias="phone")
    website: str | None = Field(default=None, serialization_alias="website")
    address: str = Field(default="", serialization_alias="address")
    postcode: str | None = Field(default=None, serialization_alias="postcode")

    # Branding
    logo_url: str | None = Field(default=None, serialization_alias="logoUrl")
    primary_color: str = Field(default="#D4650A", serialization_alias="primaryColor")
    secondary_color: str = Field(default="#7C3AED", serialization_alias="secondaryColor")

    # Pricing
    hourly_labour_rate: float = Field(default=0.0, serialization_alias="hourlyLaborRate")
    daily_labour_rate: float = Field(default=0.0, serialization_alias="dailyLaborRate")
    mate_daily_rate: float = Field(default=0.0, serialization_alias="mateDailyRate")
    mate_percent: float = Field(default=55.0, serialization_alias="matePercent")
    markup_percentage: float = Field(default=0.0, serialization_alias="markupPercentage")
    min_margin_percent: float = Field(default=0.0, serialization_alias="minMarginPercent")
    price_tolerance_percent: float = Field(
        default=15.0, serialization_alias="priceTolerancePercent"
    )
    minimum_charge: float = Field(default=0.0, serialization_alias="minimumCharge")
    vat_rate: float = Field(default=20.0, serialization_alias="vatRate")
    vat_registered: bool = Field(default=False, serialization_alias="vatRegistered")

    # Plan / integrations
    plan_tier: str = Field(default="starter", serialization_alias="planTier")
    google_place_id: str | None = Field(default=None, serialization_alias="googlePlaceId")


# ---------------------------------------------------------------------------
# Contact
# ---------------------------------------------------------------------------


class ContactCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=255)
    email: str | None = None
    phone: str | None = None
    address: str | None = None
    postcode: str | None = None
    notes: str | None = None
    preferred_contact_method: str | None = Field(default=None, max_length=50)
    property_type: str | None = Field(default=None, max_length=50)
    bedrooms: int | None = None
    parking_notes: str | None = None
    access_notes: str | None = None

    @field_validator("name")
    @classmethod
    def _normalize_name(cls, value: str) -> str:
        return _strip_non_empty(value, field="name")


class ContactUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=255)
    email: str | None = None
    phone: str | None = None
    address: str | None = None
    postcode: str | None = None
    notes: str | None = None
    preferred_contact_method: str | None = Field(default=None, max_length=50)
    property_type: str | None = Field(default=None, max_length=50)
    bedrooms: int | None = None
    parking_notes: str | None = None
    access_notes: str | None = None
    # Manual trust-badge overrides (N26): {badge: true} forces a badge on,
    # {badge: false} forces it off, {badge: null} clears the override so the
    # auto rule decides again. Keys must be known badge slugs.
    badge_overrides: dict[str, bool | None] | None = None
    # Per-customer reminder (chase) overrides (F2), merged key-by-key: a bool
    # enables/disables chasing for that document type, an int caps the number
    # of reminders (downward of the tenant cadence only), null clears the
    # override back to the tenant default. Keys must be known preference keys.
    reminder_preferences: dict[str, bool | int | None] | None = None

    @field_validator("name")
    @classmethod
    def _normalize_name(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return _strip_non_empty(value, field="name")


class ContactBlockRequest(BaseModel):
    """Optional reason recorded when blocking a customer (N26)."""

    reason: str | None = Field(default=None, max_length=500)


class ContactRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    tenant_id: UUID
    name: str
    email: str | None
    phone: str | None
    address: str | None
    postcode: str | None
    notes: str | None
    preferred_contact_method: str | None = None
    property_type: str | None = None
    bedrooms: int | None = None
    parking_notes: str | None = None
    access_notes: str | None = None
    avatar_url: str | None = None
    created_at: datetime
    updated_at: datetime
    # True when a customer account is linked to this contact. Unregistered
    # contacts are email-only for comms — the UI flags them so staff know.
    has_account: bool = False
    # Trust badges (N26): ``badges`` is the effective list (manual override
    # wins), ``auto_badges`` is what the rules computed from invoice/quote
    # history, ``badge_overrides`` holds only the manual per-badge overrides.
    badges: list[str] = Field(default_factory=list)
    auto_badges: list[str] = Field(default_factory=list)
    badge_overrides: dict[str, bool] = Field(default_factory=dict)
    # Per-customer reminder (chase) overrides; null = tenant defaults.
    reminder_preferences: dict[str, Any] | None = None
    is_blocked: bool = False
    blocked_at: datetime | None = None
    blocked_reason: str | None = None

    @computed_field  # type: ignore[prop-decorator]
    @property
    def first_name(self) -> str:
        return self.name.split(" ", 1)[0]

    @computed_field  # type: ignore[prop-decorator]
    @property
    def last_name(self) -> str:
        parts = self.name.split(" ", 1)
        return parts[1] if len(parts) > 1 else ""


# ---------------------------------------------------------------------------
# Quote
# ---------------------------------------------------------------------------


class QuoteLineItemCreate(BaseModel):
    description: str
    quantity: PositiveLineQuantity = Decimal("1.00")
    unit_price: PositiveLineUnitPrice
    # None = the client did not send a unit (both first-party clients omit it
    # when round-tripping line items). Create coalesces to "ea"; update
    # preserves the stored line's unit so a unitless PATCH can neither reset
    # the unit nor break the AI-lineage match (which included the unit and
    # silently flipped every non-"ea" AI line to manual — the refine no-op).
    unit: str | None = None
    # AI lineage flag. The server re-derives it on update: a line only keeps
    # ai_generated=True when it still matches an existing AI-drafted line
    # exactly, so edits (which refine must preserve) cannot be claimed as AI.
    ai_generated: bool = False

    @field_validator("description")
    @classmethod
    def _normalize_description(cls, value: str) -> str:
        return _strip_non_empty(value, field="description")

    @field_validator("quantity", "unit_price", mode="after")
    @classmethod
    def _finite_line_numbers(cls, value: Decimal) -> Decimal:
        finite = _finite_decimal(value, field="line item numeric value")
        assert finite is not None
        return finite

    @model_validator(mode="after")
    def _line_total_within_storage(self) -> "QuoteLineItemCreate":
        # Line total is stored Numeric(12,4); reject instead of 500 overflow (#733).
        if self.quantity * self.unit_price > Decimal("99999999"):
            raise ValueError("line item total is too large")
        return self


class QuoteLineItemRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    description: str
    quantity: Decimal
    unit_price: Decimal
    unit: str = "ea"
    total: Decimal
    ai_generated: bool = False


class BoQLineItemRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    code: str
    description: str
    category: str | None
    unit: str
    quantity: Decimal
    labour_hours: Decimal
    labour_rate: Decimal
    labour_total: Decimal
    material_cost: Decimal
    material_total: Decimal
    plant_cost: Decimal
    plant_total: Decimal
    unit_price: Decimal
    total: Decimal
    supplier: str | None
    brand: str | None
    sku: str | None
    product_url: str | None
    retail_price_incl_vat: Decimal | None
    notes: str | None

    @field_validator(
        "quantity",
        "labour_hours",
        "labour_rate",
        "labour_total",
        "material_cost",
        "material_total",
        "plant_cost",
        "plant_total",
        "unit_price",
        "total",
        mode="before",
    )
    @classmethod
    def _coerce_decimal(cls, value: Any) -> Decimal:
        if value is None:
            return Decimal("0.00")
        try:
            return Decimal(str(value))
        except (InvalidOperation, ValueError, TypeError):
            return Decimal("0.00")


class BoQLineItemUpdate(BaseModel):
    id: UUID | None = None
    code: str = Field(..., min_length=1, max_length=63)
    description: str = Field(..., min_length=1)
    category: str | None = None
    unit: str = Field(default="item", min_length=1, max_length=50)
    quantity: Decimal = Decimal("1.00")
    labour_hours: Decimal = Decimal("0.00")
    labour_rate: Decimal = Decimal("0.0000")
    labour_total: Decimal = Decimal("0.0000")
    material_cost: Decimal = Decimal("0.0000")
    material_total: Decimal = Decimal("0.0000")
    plant_cost: Decimal = Decimal("0.0000")
    plant_total: Decimal = Decimal("0.0000")
    supplier: str | None = None
    brand: str | None = None
    sku: str | None = None
    product_url: str | None = None
    retail_price_incl_vat: Decimal | None = None
    notes: str | None = None


class CustomerSummaryLineRead(BaseModel):
    description: str
    total: Decimal


class MarginIndicatorRead(BaseModel):
    material_subtotal: Decimal = Decimal("0.00")
    labour_subtotal: Decimal = Decimal("0.00")
    subtotal: Decimal = Decimal("0.00")
    target_markup_percent: Decimal = Decimal("0.00")
    estimated_margin_percent: Decimal = Decimal("0.00")
    estimated_margin_amount: Decimal = Decimal("0.00")


class RetrievalEvidenceRead(BaseModel):
    knowledge_available: bool = True
    job_types: list[str] = Field(default_factory=list)
    citations_used: int = 0
    source_documents: list[str] = Field(default_factory=list)
    retrieval_warnings: list[str] = Field(default_factory=list)
    top_relevance_score: float = 0.0
    resolved_catalogue_items: int = 0
    resolved_catalogue_sources: list[str] = Field(default_factory=list)
    quality_score: float = 1.0
    quality_gate_passed: bool = True
    quality_gate_reasons: list[str] = Field(default_factory=list)
    fallback_policy_applied: str = "none"
    confidence_capped: bool = False


class BillOfQuantitiesRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    quote_id: UUID
    status: str
    notes: str | None
    subtotal: Decimal
    vat_rate: Decimal
    vat_amount: Decimal
    total: Decimal
    confidence: float
    warnings: list[str]
    regulatory_citations: list[dict[str, Any]] = Field(default_factory=list)
    compliance_warnings: list[str] = Field(default_factory=list)
    customer_summary_lines: list[CustomerSummaryLineRead] = Field(default_factory=list)
    margin_indicator: MarginIndicatorRead | None = None
    retrieval_evidence: RetrievalEvidenceRead | None = None
    standard: str | None
    line_items: list[BoQLineItemRead]
    created_at: datetime
    updated_at: datetime

    @staticmethod
    def _clean_summary_lines(customer_summary_lines: Any) -> list[Any]:
        """Drop malformed customer summary lines persisted by older code."""
        if not isinstance(customer_summary_lines, list):
            return []
        return [
            item
            for item in customer_summary_lines
            if isinstance(item, dict)
            and item.get("description") not in (None, "")
            and item.get("total") is not None
        ]

    @staticmethod
    def _clean_nested_object(data: Any) -> dict[str, Any] | None:
        """Normalise a JSONB object field into a dict the nested model accepts.

        Persisted ``margin_indicator`` / ``retrieval_evidence`` payloads written
        by earlier code versions may be ``None``, an empty ``{}``, or a partial
        object where some keys hold ``null``. The nested Read models expose
        non-nullable fields with defaults, so an explicit ``null`` value fails
        validation even though a *missing* key would fall back to the default.
        Strip ``null`` values so the defaults apply, and collapse an empty
        result to ``None`` so the field is reported as absent.
        """
        if not isinstance(data, dict):
            return None
        cleaned = {key: val for key, val in data.items() if val is not None}
        return cleaned or None

    @model_validator(mode="before")
    @classmethod
    def _sanitize_jsonb_fields(cls, value: Any) -> Any:
        if isinstance(value, dict):
            value["customer_summary_lines"] = cls._clean_summary_lines(
                value.get("customer_summary_lines")
            )
            for key in ("margin_indicator", "retrieval_evidence"):
                value[key] = cls._clean_nested_object(value.get(key))
            return value

        value.customer_summary_lines = cls._clean_summary_lines(
            getattr(value, "customer_summary_lines", None)
        )
        for key in ("margin_indicator", "retrieval_evidence"):
            setattr(value, key, cls._clean_nested_object(getattr(value, key, None)))

        return value


class BillOfQuantitiesUpdate(BaseModel):
    notes: str | None = None
    line_items: list[BoQLineItemUpdate] = Field(default_factory=list)


def _strip_tz(value: datetime | None) -> datetime | None:
    """Store naive UTC — schedule/due-date columns are `DateTime` (no timezone)."""
    if value is not None and value.tzinfo is not None:
        return value.astimezone(UTC).replace(tzinfo=None)
    return value


class QuoteCreate(BaseModel):
    contact_id: UUID
    title: str = Field(..., min_length=1, max_length=255)
    description: str | None = None
    # Staff notes; the router merges the contact's CRM notes in at creation.
    notes: str | None = None
    line_items: list[QuoteLineItemCreate] = Field(default_factory=list)
    vat_rate: NonNegativeDocumentVatRate = Decimal("0.20")
    valid_until: datetime | None = None
    estimated_hours: NonNegativeEstimatedHours | None = None

    _normalize_valid_until = field_validator("valid_until", mode="after")(_strip_tz)

    @field_validator("vat_rate", "estimated_hours", mode="after")
    @classmethod
    def _finite_decimals(cls, value: Decimal | None) -> Decimal | None:
        return _finite_decimal(value, field="numeric field")


class QuoteRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    tenant_id: UUID
    contact_id: UUID
    title: str
    description: str | None
    notes: str | None = None
    status: str
    subtotal: Decimal
    vat_rate: Decimal
    vat_amount: Decimal
    total: Decimal
    valid_until: datetime | None
    approved_at: datetime | None
    sent_at: datetime | None
    accepted_dates: list[str] = Field(default_factory=list)
    line_items: list[QuoteLineItemRead]
    bill_of_quantities: BillOfQuantitiesRead | None
    quote_request_id: UUID | None
    created_at: datetime
    updated_at: datetime
    customer: ContactRead = Field(validation_alias="contact", serialization_alias="customer")

    # AI generation metadata, derived from extra_data["rag"] and the line
    # items rather than stored as dedicated columns.
    ai_generated: bool = False
    ai_confidence: float | None = None
    ai_warnings: list[str] = Field(default_factory=list)
    ai_assumptions: list[str] = Field(default_factory=list)
    # Factual observations captioned from the customer's photos by the vision
    # step (empty when no photos were attached or captioning failed).
    ai_observations: list[str] = Field(default_factory=list)
    ai_notes: str | None = None
    retrieval_status: str | None = None
    # One-sentence summary of what the last /refine changed (LLM-supplied when
    # available, otherwise a server-side diff of the before/after line items).
    ai_refine_summary: str | None = None
    # The electrician's thumbs up/down on the last refine, when rated.
    ai_refine_rating: str | None = None
    # Uplift from the tenant's quote-rounding setting (0 when off). ``total``
    # already includes it; the UI shows a "rounded up" indicator when > 0.
    rounding_adjustment: Decimal = Decimal("0.00")
    # Estimated total working hours for the job (AI-estimated or manually
    # set). ``is_multi_day`` is derived against the tenant's daily working
    # hours, attached transiently by the router as ``_tenant_daily_hours``.
    estimated_hours: Decimal | None = None
    is_multi_day: bool = False
    # True when sent/approved and not explicitly unlocked: edits reject
    # with 409 quote_locked (unlock via POST /quotes/{id}/unlock).
    locked: bool = False

    @model_validator(mode="before")
    @classmethod
    def _extract_ai_metadata(cls, value: Any) -> Any:
        """Populate the AI fields from the ORM object's extra_data/line_items."""
        if isinstance(value, dict):
            extra_data = value.get("extra_data") or {}
            line_items = value.get("line_items") or []
            daily_hours = value.get("_tenant_daily_hours")
            estimated = value.get("estimated_hours")
        else:
            extra_data = getattr(value, "extra_data", None) or {}
            line_items = getattr(value, "line_items", None) or []
            daily_hours = getattr(value, "_tenant_daily_hours", None)
            estimated = getattr(value, "estimated_hours", None)

        rag = extra_data.get("rag") if isinstance(extra_data, dict) else None
        if not isinstance(rag, dict):
            rag = {}

        def _is_ai(item: Any) -> bool:
            if isinstance(item, dict):
                return bool(item.get("ai_generated"))
            return bool(getattr(item, "ai_generated", False))

        status_value = (
            value.get("status") if isinstance(value, dict) else getattr(value, "status", None)
        )
        locked = status_value in {"sent", "approved"} and not (
            isinstance(extra_data, dict) and extra_data.get("unlocked")
        )
        multi_day = False
        if daily_hours and estimated is not None:
            try:
                multi_day = float(estimated) > float(daily_hours)
            except (TypeError, ValueError):
                multi_day = False

        ai_fields = {
            "ai_generated": any(_is_ai(item) for item in line_items),
            "ai_confidence": rag.get("confidence"),
            "ai_warnings": rag.get("warnings") or [],
            "ai_assumptions": rag.get("assumptions") or [],
            "ai_observations": rag.get("observations") or [],
            "ai_notes": rag.get("notes"),
            "retrieval_status": rag.get("retrieval_status"),
            "ai_refine_summary": rag.get("refine_summary"),
            "ai_refine_rating": rag.get("refine_rating"),
            "is_multi_day": multi_day,
            "locked": locked,
        }
        if isinstance(value, dict):
            merged = {**ai_fields, **value}
            return merged
        for key, val in ai_fields.items():
            setattr(value, key, val)
        return value


class QuoteApprove(BaseModel):
    approved: bool = True


class QuoteUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=255)
    description: str | None = None
    # Explicit null clears the notes; omitting the key leaves them untouched.
    notes: str | None = None
    valid_until: datetime | None = None
    status: str | None = None
    line_items: list[QuoteLineItemCreate] | None = None
    # Explicit null clears the estimate; omitting the key leaves it untouched.
    estimated_hours: NonNegativeEstimatedHours | None = None
    # Per-quote VAT override (zero-rated jobs such as new builds): a fraction
    # between 0 and 1 (0.20 = 20%). Omitting the key leaves the rate untouched;
    # the router rejects values above the tenant's registered rate.
    vat_rate: NonNegativeDocumentVatRate | None = None

    _normalize_valid_until = field_validator("valid_until", mode="after")(_strip_tz)

    @model_validator(mode="after")
    def _vat_rate_not_null(self) -> "QuoteUpdate":
        # Unlike estimated_hours, a null VAT rate has no defined meaning —
        # calculate_quote_totals would fall back to 20% — so reject it outright.
        if "vat_rate" in self.model_fields_set and self.vat_rate is None:
            raise ValueError(
                "vat_rate must be a number between 0 and 1; omit the field to leave it unchanged"
            )
        return self

    @field_validator("vat_rate", "estimated_hours", mode="after")
    @classmethod
    def _finite_decimals(cls, value: Decimal | None) -> Decimal | None:
        return _finite_decimal(value, field="numeric field")


class ForwardedMessagesSummaryRequest(BaseModel):
    messages: list[str] = Field(min_length=1, max_length=20)

    @model_validator(mode="after")
    def _validate_messages(self) -> "ForwardedMessagesSummaryRequest":
        self.messages = [message.strip() for message in self.messages if message.strip()]
        if not self.messages:
            raise ValueError("At least one non-empty message is required")
        if sum(len(message) for message in self.messages) > 50_000:
            raise ValueError("Forwarded messages must total 50,000 characters or fewer")
        return self


class ForwardedMessagesSummaryRead(BaseModel):
    description: str


class QuoteGenerateRequest(BaseModel):
    contact_id: UUID | None = None
    # When set, generate from an existing lead: the description, contact and
    # captured questionnaire are taken from the quote request.
    quote_request_id: UUID | None = None
    customer_name: str | None = None
    customer_email: str | None = None
    customer_phone: str | None = None
    description: str = Field(default="", max_length=5000)
    property_type: str | None = None
    site_survey: dict[str, Any] | None = None
    use_ocerp: bool = False

    @model_validator(mode="after")
    def _require_description_or_lead(self) -> "QuoteGenerateRequest":
        if self.quote_request_id is None and len(self.description.strip()) < 5:
            raise ValueError("description (min 5 chars) or quote_request_id is required")
        return self


class QuoteRefineRequest(BaseModel):
    """Electrician's free-text instructions for refining an AI-generated quote."""

    instructions: str = Field(..., min_length=1, max_length=2000)


class QuoteRefineRatingRequest(BaseModel):
    """Thumbs up/down on the output of an AI refine (``POST /quotes/{id}/refine-rating``)."""

    rating: Literal["up", "down"]


class QuoteGenerateAsyncResponse(BaseModel):
    """202 ack for ``POST /quotes/generate-async``.

    The quote is generated by a background worker; the client polls
    ``GET /notifications`` (or the quote list) to learn the outcome.
    """

    status: str = "generating"
    quote_request_id: UUID | None = None


class QuoteTrainingEventRead(BaseModel):
    """One captured quote-edit event for the AI fine-tuning dataset.

    ``payload`` carries ``before``/``after`` line-item snapshots (and
    ``instructions`` for refine events) — the raw material for later export
    into an AI training set.
    """

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    tenant_id: UUID
    event_type: str  # quote_lines_edited | quote_refined
    entity_id: UUID  # the quote id
    actor_id: UUID | None
    payload: dict[str, Any]
    created_at: datetime


# ---------------------------------------------------------------------------
# Notifications
# ---------------------------------------------------------------------------


class NotificationRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    tenant_id: UUID
    recipient_type: str  # staff | customer
    recipient_id: UUID | None
    type: str
    title: str
    body: str
    link: str | None
    read_at: datetime | None
    created_at: datetime
    updated_at: datetime


class UnreadCountRead(BaseModel):
    unread_count: int


class PushTokenCreate(BaseModel):
    token: str = Field(..., min_length=1, max_length=255)
    platform: str = Field(..., min_length=1, max_length=50)


class PushTokenRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    tenant_id: UUID
    owner_type: str
    owner_id: UUID
    token: str
    platform: str
    created_at: datetime


# ---------------------------------------------------------------------------
# Job
# ---------------------------------------------------------------------------


class MeasurementEntry(BaseModel):
    """One structured measurement recorded against a job (label + value)."""

    label: str = Field(..., min_length=1, max_length=100)
    value: str = Field(..., min_length=1, max_length=255)


class JobCreate(BaseModel):
    contact_id: UUID
    quote_id: UUID | None = None
    title: str = Field(..., min_length=1, max_length=255)
    description: str | None = None
    scheduled_start: datetime | None = None
    scheduled_end: datetime | None = None
    notes: str | None = None
    measurements: list[MeasurementEntry] = Field(default_factory=list)
    assigned_user_id: UUID | None = None
    # Site address when the work is not at the customer's address (e.g. a
    # landlord's rental). Defaults to the contact address at creation;
    # certificates prefill the installation address from here.
    address: str | None = None
    postcode: str | None = Field(default=None, max_length=20)

    _normalize_schedule = field_validator("scheduled_start", "scheduled_end", mode="after")(
        _strip_tz
    )

    @model_validator(mode="after")
    def _validate_schedule_window(self) -> "JobCreate":
        if (
            self.scheduled_start is not None
            and self.scheduled_end is not None
            and self.scheduled_end <= self.scheduled_start
        ):
            raise ValueError("scheduled_end must be after scheduled_start")
        return self


class JobConvertRequest(BaseModel):
    """Optional scheduling for quote → job conversion."""

    scheduled_start: datetime | None = None
    scheduled_end: datetime | None = None
    notes: str | None = None
    measurements: list[MeasurementEntry] = Field(default_factory=list)
    assigned_user_id: UUID | None = None

    _normalize_schedule = field_validator("scheduled_start", "scheduled_end", mode="after")(
        _strip_tz
    )


class JobUpdate(BaseModel):
    scheduled_start: datetime | None = None
    scheduled_end: datetime | None = None
    notes: str | None = None
    measurements: list[MeasurementEntry] | None = None
    assigned_user_id: UUID | None = None

    _normalize_schedule = field_validator("scheduled_start", "scheduled_end", mode="after")(
        _strip_tz
    )

    @field_validator("measurements", mode="before")
    @classmethod
    def _null_clears_measurements(cls, value: Any) -> Any:
        """An explicit null clears the list; omitting the key leaves it alone."""
        return [] if value is None else value

    @model_validator(mode="after")
    def _validate_schedule_window(self) -> "JobUpdate":
        if (
            self.scheduled_start is not None
            and self.scheduled_end is not None
            and self.scheduled_end <= self.scheduled_start
        ):
            raise ValueError("scheduled_end must be after scheduled_start")
        return self


# Before/after labelling for job photos; anything without a label is general.
MediaAssetKind = Literal["before", "after", "general"]


class JobMediaAssetRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    file_url: str
    file_key: str | None
    mime_type: str | None
    kind: str


class JobRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    tenant_id: UUID
    contact_id: UUID
    quote_id: UUID | None
    title: str
    description: str | None
    status: str
    scheduled_start: datetime | None
    scheduled_end: datetime | None
    completed_at: datetime | None
    notes: str | None
    # Structured measurements recorded for the job (validated label/value pairs).
    measurements: list[MeasurementEntry] = Field(default_factory=list)
    assigned_user_id: UUID | None
    # Denormalised from the contact at job creation — display-only thereafter,
    # so a later contact edit does not rewrite the job's history.
    address: str | None
    postcode: str | None
    # Display name of the assignee, derived from the ORM `assignee` relationship.
    assigned_to: str | None = None
    # Photo/file URLs carried over from the source quote's quote request.
    photos: list[str] = Field(default_factory=list)
    # Same assets with their before/after/general label, for grouped display.
    media_assets: list[JobMediaAssetRead] = Field(default_factory=list)
    created_at: datetime
    updated_at: datetime
    customer: ContactRead = Field(validation_alias="contact", serialization_alias="customer")

    @model_validator(mode="before")
    @classmethod
    def _derive_assignee_and_photos(cls, value: Any) -> Any:
        """Populate assigned_to/photos from the ORM relationships when present."""
        if isinstance(value, dict):
            return value
        try:
            assignee = getattr(value, "assignee", None)
            value.assigned_to = assignee.full_name if assignee is not None else None
        except Exception:  # unloaded relationship outside a session
            value.assigned_to = None
        try:
            media = getattr(value, "media", None) or []
            value.photos = [asset.file_url for asset in media]
            value.media_assets = [JobMediaAssetRead.model_validate(asset) for asset in media]
        except Exception:  # unloaded relationship outside a session
            value.photos = []
            value.media_assets = []
        return value


class ScheduleSuggestionDay(BaseModel):
    """One working day's share of a suggested multi-day schedule."""

    date: date
    hours: float


class ScheduleSuggestion(BaseModel):
    """Earliest start where the full block sequence fits the calendar.

    Returned by ``GET /jobs/suggest-schedule``: day 1 starts at
    ``start_time`` (the tenant's working-day start) on ``start_date``;
    subsequent days are consecutive working days, each capped at the daily
    working hours.
    """

    start_date: date
    start_time: str
    days: list[ScheduleSuggestionDay]
    is_multi_day: bool


# ---------------------------------------------------------------------------
# Appointment
# ---------------------------------------------------------------------------


class AppointmentCreate(BaseModel):
    contact_id: UUID | None = None
    job_id: UUID | None = None
    title: str = Field(..., min_length=1, max_length=255)
    start_at: datetime
    end_at: datetime
    address: str | None = None
    notes: str | None = None
    assigned_user_id: UUID | None = None

    _normalize_window = field_validator("start_at", "end_at", mode="after")(_strip_tz)

    @model_validator(mode="after")
    def _validate_window(self) -> "AppointmentCreate":
        if self.end_at <= self.start_at:
            raise ValueError("end_at must be after start_at")
        return self


class AppointmentUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=255)
    start_at: datetime | None = None
    end_at: datetime | None = None
    status: str | None = None
    address: str | None = None
    notes: str | None = None
    assigned_user_id: UUID | None = None

    _normalize_window = field_validator("start_at", "end_at", mode="after")(_strip_tz)

    @model_validator(mode="after")
    def _validate_window(self) -> "AppointmentUpdate":
        if self.start_at is not None and self.end_at is not None and self.end_at <= self.start_at:
            raise ValueError("end_at must be after start_at")
        return self


class AppointmentRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    tenant_id: UUID
    contact_id: UUID
    job_id: UUID | None
    title: str
    start_at: datetime
    end_at: datetime
    status: str
    address: str | None
    notes: str | None
    assigned_user_id: UUID | None
    created_at: datetime
    updated_at: datetime


# ---------------------------------------------------------------------------
# Invoice
# ---------------------------------------------------------------------------


class InvoiceLineItemCreate(BaseModel):
    description: str
    quantity: PositiveLineQuantity = Decimal("1.00")
    unit_price: PositiveLineUnitPrice

    @field_validator("description")
    @classmethod
    def _normalize_description(cls, value: str) -> str:
        return _strip_non_empty(value, field="description")

    @field_validator("quantity", "unit_price", mode="after")
    @classmethod
    def _finite_line_numbers(cls, value: Decimal) -> Decimal:
        finite = _finite_decimal(value, field="line item numeric value")
        assert finite is not None
        return finite

    @model_validator(mode="after")
    def _line_total_within_storage(self) -> "InvoiceLineItemCreate":
        # Line total is stored Numeric(12,4); reject instead of 500 overflow (#733).
        if self.quantity * self.unit_price > Decimal("99999999"):
            raise ValueError("line item total is too large")
        return self


class InvoiceLineItemRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    description: str
    quantity: Decimal
    unit_price: Decimal
    total: Decimal


class InvoiceCreate(BaseModel):
    contact_id: UUID
    job_id: UUID | None = None
    quote_id: UUID | None = None
    invoice_number: str | None = Field(default=None, min_length=1, max_length=50)
    due_date: datetime | None = None
    vat_rate: NonNegativeDocumentVatRate = Decimal("0.20")
    line_items: list[InvoiceLineItemCreate] = Field(default_factory=list)

    _normalize_due_date = field_validator("due_date", mode="after")(_strip_tz)

    @field_validator("vat_rate", mode="after")
    @classmethod
    def _finite_vat_rate(cls, value: Decimal) -> Decimal:
        finite = _finite_decimal(value, field="vat_rate")
        assert finite is not None
        return finite


class InvoiceUpdate(BaseModel):
    due_date: datetime | None = None
    notes: str | None = None
    status: str | None = None
    # Per-invoice VAT override (zero-rated jobs such as new builds): a fraction
    # between 0 and 1 (0.20 = 20%). Omitting the key leaves the rate untouched;
    # the router rejects values above the tenant's registered rate.
    vat_rate: NonNegativeDocumentVatRate | None = None
    # Per-invoice card-payment override; explicit null restores tenant-default
    # inheritance (see app.routers.payments.invoice_accepts_card).
    accept_card_payments: bool | None = None
    # Full replacement when provided (same semantics as QuoteUpdate).
    line_items: list[InvoiceLineItemCreate] | None = None

    _normalize_due_date = field_validator("due_date", mode="after")(_strip_tz)

    @model_validator(mode="after")
    def _vat_rate_not_null(self) -> "InvoiceUpdate":
        # A null VAT rate would silently fall back to 20% in
        # calculate_invoice_totals, so reject it outright.
        if "vat_rate" in self.model_fields_set and self.vat_rate is None:
            raise ValueError(
                "vat_rate must be a number between 0 and 1; omit the field to leave it unchanged"
            )
        return self

    @field_validator("vat_rate", mode="after")
    @classmethod
    def _finite_vat_rate(cls, value: Decimal | None) -> Decimal | None:
        return _finite_decimal(value, field="vat_rate")


class QuoteConvertToInvoice(BaseModel):
    invoice_number: str | None = Field(default=None, min_length=1, max_length=50)
    due_date: datetime | None = None

    _normalize_due_date = field_validator("due_date", mode="after")(_strip_tz)


class InvoiceMarkPaid(BaseModel):
    """Optional body for POST /invoices/{id}/mark-paid.

    ``paid_via`` records how the customer settled off-platform. It is written
    to the invoice and used as the Payment row's provider, so manual
    settlements appear in payment reporting alongside Stripe ones.
    """

    paid_via: Literal["manual", "bank_transfer"] = "manual"


class InvoiceRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    tenant_id: UUID
    contact_id: UUID
    job_id: UUID | None
    quote_id: UUID | None
    invoice_number: str
    status: str
    issue_date: datetime
    due_date: datetime | None
    subtotal: Decimal
    vat_rate: Decimal
    vat_amount: Decimal
    total: Decimal
    # Rounding uplift: inherited from the source quote (from-quote invoices are
    # never re-rounded) or applied once at creation for scratch invoices.
    rounding_adjustment: Decimal = Decimal("0.00")
    paid_at: datetime | None
    # "manual" / "bank_transfer" / "stripe" / None — how the invoice was settled.
    paid_via: str | None
    # Per-invoice card-payment override; None = inherit the tenant default.
    accept_card_payments: bool | None
    notes: str | None
    paddle_checkout_id: str | None
    paddle_transaction_id: str | None
    line_items: list[InvoiceLineItemRead]
    created_at: datetime
    updated_at: datetime
    customer: ContactRead = Field(validation_alias="contact", serialization_alias="customer")
    # SMS-send affordance for the UI: true only when SMS Works is configured, the
    # contact's phone normalises to E.164 and they have not replied STOP.
    # Computed on read by the invoices router — not a column.
    sms_available: bool = False


# ---------------------------------------------------------------------------
# Payment / Paddle
# ---------------------------------------------------------------------------


class PaymentRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    invoice_id: UUID
    amount: Decimal
    currency_code: str
    status: str
    provider: str
    provider_transaction_id: str | None
    provider_checkout_id: str | None
    paid_at: datetime | None
    created_at: datetime
    # Payment-margin fields (null for manual/historical payments).
    application_fee_amount_pence: int | None = None
    margin_schedule_version: str | None = None
    margin_tier_rate_percent: Decimal | None = None
    margin_tier_fixed_pence: int | None = None
    refunded_amount: Decimal | None = None
    stripe_cost_amount_pence: int | None = None
    margin_amount_pence: int | None = None
    payment_method_type: str | None = None


class TradifyComparisonRead(BaseModel):
    """Total-cost comparison vs Tradify Pro-style per-user + card pricing."""

    model_config = ConfigDict(from_attributes=True)

    our_subscription_pence: int
    our_card_fees_pence: int
    our_total_cost_pence: int
    tradify_subscription_pence: int
    tradify_card_fees_pence: int
    tradify_total_cost_pence: int
    monthly_saving_pence: int
    tradify_user_count: int
    tradify_rate_percent: Decimal


class PaymentMarginReportRead(BaseModel):
    """Staff reporting snapshot of the tenant's payment-margin position."""

    schedule_version: str
    enabled: bool
    live_enabled: bool
    volume_gbp: Decimal
    tier_index: int
    tier_label: str
    tier_rate_percent: Decimal
    tier_fixed_pence: int
    next_threshold_gbp: Decimal | None
    next_tier_rate_percent: Decimal | None
    volume_to_next_threshold_gbp: Decimal
    progress_percent: Decimal
    effective_rate_percent: Decimal
    total_fees_pence: int
    total_reversed_fees_pence: int
    net_fees_pence: int
    total_stripe_cost_pence: int
    total_margin_pence: int
    negative_margin_alert: bool
    tradify: TradifyComparisonRead


# ---------------------------------------------------------------------------
# Accounting integrations (Xero / QuickBooks Online)
# ---------------------------------------------------------------------------


class AccountingProviderRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    provider: str
    status: str
    connected: bool
    provider_account_id: str | None
    provider_account_name: str | None
    scope: str | None
    last_sync_at: datetime | None
    last_sync_status: str | None
    last_sync_error: str | None
    payment_account_id: str | None = None
    payment_account_code: str | None = None
    payment_account_name: str | None = None


class AccountingAuthorizeRead(BaseModel):
    authorization_url: str
    state: str


class AccountingSyncResultRead(BaseModel):
    status: str
    provider: str
    summary: dict[str, object]
    last_sync_at: datetime | None
    last_sync_error: str | None


class AccountingMappingRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    tenant_id: UUID
    provider: str
    local_id: UUID
    provider_id: str | None
    sync_status: str = "synced"
    sync_error: str | None = None
    created_at: datetime
    updated_at: datetime


class AccountingConflictResolve(BaseModel):
    direction: Literal["local", "remote"]


class AccountingPaymentAccountRead(BaseModel):
    id: str
    code: str | None
    name: str
    currency_code: str | None = None


class AccountingPaymentAccountUpdate(BaseModel):
    account_id: str
    account_code: str | None = None


class SupplierInvoiceLineCreate(BaseModel):
    description: str = Field(min_length=1, max_length=4000)
    category: Literal["materials", "labour", "plant", "waste", "other"] = "materials"
    quantity: Decimal = Field(default=Decimal("1"), gt=0)
    unit_cost: Decimal = Field(ge=0)

    @field_validator("description")
    @classmethod
    def _normalise_description(cls, value: str) -> str:
        return _strip_non_empty(value, field="description")

    @field_validator("quantity", "unit_cost", mode="after")
    @classmethod
    def _finite_cost_numbers(cls, value: Decimal) -> Decimal:
        finite = _finite_decimal(value, field="supplier line numeric value")
        assert finite is not None
        return finite


class SupplierInvoiceLineRead(SupplierInvoiceLineCreate):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    total: Decimal


class SupplierInvoiceCreate(BaseModel):
    supplier_name: str = Field(min_length=1, max_length=255)
    invoice_number: str = Field(min_length=1, max_length=100)
    issue_date: date = Field(default_factory=date.today)
    due_date: date | None = None
    status: Literal["draft", "authorised", "paid"] = "authorised"
    currency_code: str = Field(default="GBP", pattern="^[A-Z]{3}$")
    vat_rate: Decimal = Field(default=Decimal("0.20"), ge=0, le=1)
    notes: str | None = None
    lines: list[SupplierInvoiceLineCreate] = Field(min_length=1)

    @field_validator("supplier_name", "invoice_number")
    @classmethod
    def _normalise_required(cls, value: str) -> str:
        return _strip_non_empty(value, field="supplier invoice field")

    @field_validator("vat_rate", mode="after")
    @classmethod
    def _finite_vat(cls, value: Decimal) -> Decimal:
        finite = _finite_decimal(value, field="vat_rate")
        assert finite is not None
        return finite


class SupplierInvoiceUpdate(BaseModel):
    job_id: UUID | None = None
    status: Literal["draft", "authorised", "paid", "voided"] | None = None
    notes: str | None = None


class SupplierInvoiceRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    job_id: UUID | None
    supplier_name: str
    invoice_number: str
    issue_date: date
    due_date: date | None
    status: str
    currency_code: str
    subtotal: Decimal
    vat_rate: Decimal
    vat_amount: Decimal
    total: Decimal
    source: str
    notes: str | None
    lines: list[SupplierInvoiceLineRead]
    created_at: datetime
    updated_at: datetime


class JobMarginRead(BaseModel):
    job_id: UUID
    job_title: str
    job_status: str
    currency_code: str = "GBP"
    quoted_revenue: Decimal
    invoiced_revenue: Decimal
    margin_revenue: Decimal
    revenue_basis: Literal["invoiced", "quoted", "none"]
    supplier_cost: Decimal
    margin_amount: Decimal
    margin_percent: Decimal | None
    projected_margin: Decimal | None
    supplier_invoice_count: int
    cost_by_category: dict[str, Decimal]


class JobMarginReportRead(BaseModel):
    jobs: list[JobMarginRead]
    total_invoiced_revenue: Decimal
    total_supplier_cost: Decimal
    total_margin: Decimal
    margin_percent: Decimal | None


class PaddleCheckoutCreate(BaseModel):
    invoice_id: UUID
    success_url: str | None = None
    customer_email: str | None = None


class PaddleCheckoutRead(BaseModel):
    checkout_id: str
    checkout_url: str


# ---------------------------------------------------------------------------
# Subscription / Billing
# ---------------------------------------------------------------------------


class BillingCheckoutCreate(BaseModel):
    plan_key: str  # sole_trader | pro | team (legacy: starter | pro | business)
    success_url: str | None = None
    interval: Literal["month", "year"] = "month"
    # Billing postcode collected by the web subscribe page when the tenant
    # profile lacks one — Paddle requires postal_code for GB addresses, so a
    # cardless-trial checkout cannot be created without it. Persisted into the
    # tenant settings when supplied.
    postcode: str | None = Field(default=None, min_length=3, max_length=16)
    # Deprecated and ignored: flat pricing has no per-seat tiers (one
    # subscription per business). Kept because stale clients still send it.
    seats: int | None = Field(default=None, ge=1, le=100)


class BillingCheckoutRead(BaseModel):
    transaction_id: str
    checkout_url: str


class BillingPlanChangeCreate(BaseModel):
    plan_key: str  # sole_trader | pro | team (legacy: starter | pro | business)
    interval: Literal["month", "year"] = "month"


class SubscriptionRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    plan_key: str
    status: str
    paddle_subscription_id: str | None
    paddle_customer_id: str | None
    trial_ends_at: datetime | None
    # ISO timestamp when the 3-AI-quote extension fired (tenant settings marker).
    trial_extended_at: datetime | None = None
    current_period_start: datetime | None
    current_period_end: datetime | None
    scheduled_change_action: str | None
    scheduled_change_at: datetime | None
    canceled_at: datetime | None
    created_at: datetime
    updated_at: datetime
    # Seat context resolved from the plan catalog (legacy plan keys mapped):
    # clients gate team features (assignee pickers, invites) on these.
    seats: int
    seats_in_use: int


class EntitlementChannelRead(BaseModel):
    plan: str
    channel: Literal["paddle", "app_store"]
    product_id: str
    subscription_id: str
    status: Literal["active", "canceled", "expired", "grace", "refunded", "billing_retry"]
    is_active: bool
    auto_renew_enabled: bool | None
    expires_at: datetime | None
    started_at: datetime | None
    canceled_at: datetime | None
    local_access_revoked_at: datetime | None
    cancellation_pending_at: datetime | None
    provider_error: str | None
    updated_at: datetime


class EntitlementRead(EntitlementChannelRead):
    channels: list[EntitlementChannelRead] = Field(default_factory=list)


class AiOverageRead(BaseModel):
    """Current-period AI overage status for the tenant billing screen."""

    period: str
    threshold: int
    usage: int
    overage_units: int
    chargeable_units: int
    block_250_count: int
    block_100_count: int
    projected_charge_gbp: str
    block_250_gbp: str
    block_100_gbp: str
    cap_gbp: str | None
    billing_enabled: bool
    consented: bool
    charged: str | None
    transaction_id: str | None
    price_250_id: str | None
    price_100_id: str | None


class AiOverageConsentCreate(BaseModel):
    """Empty body: recording consent is a deliberate user action."""

    accepted_terms: bool = True


# ---------------------------------------------------------------------------
# Communication
# ---------------------------------------------------------------------------


class CommunicationCreate(BaseModel):
    contact_id: UUID | None = None
    quote_request_id: UUID | None = None
    channel: str
    direction: str = "outbound"
    sender_role: str = "business"  # customer | business | ai
    subject: str | None = None
    body: str | None = None
    status: str | None = "sent"
    ai_metadata: dict[str, Any] | None = None


class CommunicationRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    tenant_id: UUID
    contact_id: UUID | None
    quote_request_id: UUID | None
    channel: str
    direction: str
    sender_role: str
    subject: str | None
    body: str | None
    status: str
    ai_metadata: dict[str, Any] | None = None
    created_at: datetime


# ---------------------------------------------------------------------------
# Review
# ---------------------------------------------------------------------------


class ReviewCreate(BaseModel):
    contact_id: UUID
    rating: int = Field(..., ge=1, le=5)
    comment: str | None = None
    source: str | None = None


class ReviewRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    tenant_id: UUID
    contact_id: UUID
    rating: int
    comment: str | None
    source: str | None
    status: str
    response: str | None
    responded_at: datetime | None
    created_at: datetime
    updated_at: datetime


class ReviewStats(BaseModel):
    average_rating: float
    total_count: int
    pending_count: int
    approved_count: int
    rejected_count: int


# ---------------------------------------------------------------------------
# Analytics
# ---------------------------------------------------------------------------


class DashboardKPIs(BaseModel):
    revenue_this_month: float
    revenue_change: float
    active_jobs: int
    jobs_capacity: int
    pending_quotes: int
    pending_quotes_value: float
    quotes_expiring_soon: int
    average_rating: float
    review_count: int
    # Quotes drafted by the AI pipeline (ai_draft snapshot or AI line items).
    ai_generated_quotes: int = 0
    # Estimated hours saved by AI drafting (ai_generated_quotes x per-quote
    # manual drafting time; see AI_DRAFT_MANUAL_MINUTES in routers/analytics.py).
    ai_time_saved_hours: float = 0.0


class RevenueChartData(BaseModel):
    labels: list[str]
    revenue: list[float]
    target: list[float]


class ServiceBreakdownItem(BaseModel):
    service: str
    percentage: float
    revenue: float
    color: str


class Activity(BaseModel):
    id: UUID
    type: str
    title: str
    description: str | None
    entity_type: str
    entity_id: UUID
    created_at: datetime


class VoiceStats(BaseModel):
    calls_today: int
    resolution_rate: int
    quotes_from_voice: int
    avg_call_duration: str


class DashboardData(BaseModel):
    kpi: DashboardKPIs
    revenue_chart: RevenueChartData
    service_breakdown: list[ServiceBreakdownItem]
    recent_activity: list[Activity]
    voice_stats: VoiceStats | None = None


class AiQuotePerformanceMonthlyData(BaseModel):
    month: str
    ai_quotes: int
    manual_quotes: int
    ai_acceptance: int
    manual_acceptance: int


class AiQuotePerformance(BaseModel):
    total_generated: int
    acceptance_rate: float
    average_value: float
    # Mean of extra_data["rag"]["generation_seconds"] across AI quotes; None
    # when no AI quote has recorded a generation time yet.
    average_generation_time: float | None = None
    # Fraction of AI quotes the electrician edited after generation; None when
    # no AI quote has feedback recorded yet.
    edit_rate: float | None = None
    # Mean of extra_data["ai_feedback"]["price_drift_pct"]; None when no
    # feedback with a price drift exists yet.
    avg_price_drift_pct: float | None = None
    # Sum of extra_data["rag"]["llm_usage"]["est_cost_usd"] across the tenant's
    # AI quotes; None when no quote has a priced usage record yet.
    total_ai_cost_usd: float | None = None
    # Number of AI quotes that recorded LLM token usage.
    ai_quotes_with_usage: int = 0
    monthly_data: list[AiQuotePerformanceMonthlyData]


class VoiceCall(BaseModel):
    caller: str
    duration: str
    outcome: str
    quote_adjusted: bool
    date: str


class VoiceAnalytics(BaseModel):
    total_calls: int
    average_duration: str
    resolution_rate: float
    total_revenue: float
    recent_calls: list[VoiceCall]


class DemandForecastPrediction(BaseModel):
    week: str
    predicted_jobs: int
    confidence: float


class DemandForecast(BaseModel):
    predictions: list[DemandForecastPrediction]
    insight: str


class AIInsights(BaseModel):
    ai_quote_performance: AiQuotePerformance
    demand_forecast: DemandForecast | None = None
    voice_analytics: VoiceAnalytics | None = None


ClientAnalyticsScalar = str | int | float | bool | None


class ClientAnalyticsEvent(BaseModel):
    category: Literal["screen_view", "action", "error", "performance", "session"]
    name: str = Field(..., pattern=r"^[a-z][a-z0-9_]{0,79}$")
    occurred_at: datetime
    session_id: UUID
    properties: dict[str, ClientAnalyticsScalar] = Field(default_factory=dict, max_length=30)

    @field_validator("occurred_at", mode="after")
    @classmethod
    def _normalise_occurred_at(cls, value: datetime) -> datetime:
        if value.tzinfo is not None:
            return value.astimezone(UTC).replace(tzinfo=None)
        return value


class ClientAnalyticsBatch(BaseModel):
    events: list[ClientAnalyticsEvent] = Field(..., min_length=1, max_length=50)


# ---------------------------------------------------------------------------
# File upload
# ---------------------------------------------------------------------------


class PresignedUploadRequest(BaseModel):
    filename: str = Field(..., min_length=1, max_length=255)
    content_type: str | None = None


class PresignedUploadResponse(BaseModel):
    url: str
    fields: dict[str, str]
    key: str


# ---------------------------------------------------------------------------
# User / Auth
# ---------------------------------------------------------------------------


class UserCreate(BaseModel):
    email: str = Field(..., min_length=1, max_length=255)
    full_name: str = Field(..., min_length=1, max_length=255)
    password: str = Field(..., min_length=8, max_length=128)
    role: str = Field(default="technician")
    phone: str | None = Field(default=None, max_length=50)


class UserUpdate(BaseModel):
    email: str | None = Field(default=None, min_length=1, max_length=255)
    full_name: str | None = Field(default=None, min_length=1, max_length=255)
    role: str | None = None
    phone: str | None = Field(default=None, max_length=50)
    is_active: bool | None = None


class UserRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    tenant_id: UUID
    email: str
    full_name: str
    role: str
    is_active: bool
    phone: str | None
    # True while the user was invited but has not yet set a password.
    invite_pending: bool = False
    created_at: datetime
    updated_at: datetime


class UserInviteCreate(BaseModel):
    """Invite a team member: creates an unactivated user and emails a link."""

    email: str = Field(..., min_length=3, max_length=255)
    full_name: str = Field(..., min_length=1, max_length=255)
    role: str = Field(default="engineer", max_length=50)
    phone: str | None = Field(default=None, max_length=50)


class UserInviteLinkRequest(BaseModel):
    """Ask for a fresh invite magic link (pending invites only)."""

    email: str = Field(..., min_length=3, max_length=255)


class UserInviteAccept(BaseModel):
    """Accept an invite: set a password and activate the account."""

    token: str = Field(..., min_length=32, max_length=128)
    password: str = Field(..., min_length=8, max_length=128)
    full_name: str | None = Field(default=None, min_length=1, max_length=255)


class UserLogin(BaseModel):
    email: str = Field(..., min_length=1, max_length=255)
    password: str = Field(..., min_length=1, max_length=128)
    # Optional explicit tenant slug. When provided it takes precedence over
    # Host-subdomain resolution so login works on bare domains (e.g.
    # Railway's *.up.railway.app) where every tenant shares one hostname.
    tenant_slug: str | None = Field(default=None, min_length=2, max_length=63)

    @field_validator("email")
    @classmethod
    def _normalize_email(cls, v: str) -> str:
        """Normalize to lowercase+stripped before any lookup: email casing is
        not significant to any provider we authenticate against, and exact
        case-sensitive matching is what locked out onboarding-created admins
        (stored via EmailStr, which preserves local-part case)."""
        return v.strip().lower()


class PasswordResetRequest(BaseModel):
    """Kick off a password-reset flow. Email must match an active user."""

    email: str = Field(..., min_length=3, max_length=255)


class PasswordResetConfirm(BaseModel):
    """Complete a password-reset flow with the token issued by /request."""

    token: str = Field(..., min_length=32, max_length=128)
    new_password: str = Field(..., min_length=8, max_length=128)


class PublicBusinessSignupCreate(BaseModel):
    """Public, rate-limited signup for a trade business and its owner.

    Used by web subscribe and native onboarding alike: the setup token is
    injected server-side, so no client ever carries that secret (#689).
    """

    business_name: str = Field(..., min_length=2, max_length=255)
    full_name: str = Field(..., min_length=2, max_length=255)
    email: EmailStr
    password: str = Field(..., min_length=8, max_length=128)
    phone: str | None = Field(default=None, max_length=50)
    # Trading address/postcode captured in native onboarding; persisted on
    # the tenant settings exactly as the old POST /tenants path did.
    address: str | None = Field(default=None, max_length=2000)
    postcode: str | None = Field(default=None, max_length=20)
    plan_key: str = "pro"
    interval: Literal["month", "year"] = "month"
    terms_accepted: Literal[True]
    # Where the signup happened, for legal-acceptance/analytics attribution.
    source: Literal["web_signup", "native_onboarding"] = "web_signup"


class TokenResponse(BaseModel):
    """Bearer token response for native (iOS) clients.

    Web clients use the cookie-based ``/auth/login`` endpoint; native clients
    that cannot rely on cookies use ``/auth/token`` and send the token as an
    ``Authorization: Bearer`` header on subsequent requests.
    """

    access_token: str
    token_type: str = "bearer"
    tenant_slug: str
    user: UserRead


class TenantBootstrapRead(TenantRead):
    """Tenant plus the first admin user created alongside it (if requested)."""

    admin_user: UserRead | None = None


class TenantOffboardRequest(BaseModel):
    """Confirmation payload for tenant offboarding (GDPR deletion).

    ``confirm_slug`` must equal the tenant's slug so an offboard can never be
    triggered by an accidental click or a CSRF-style replay against the wrong
    tenant context.
    """

    confirm_slug: str
    reason: str | None = None


class TenantOffboardRead(BaseModel):
    """Summary of what the offboarding run changed."""

    tenant_id: UUID
    status: str
    offboarded_at: datetime
    users_deactivated: int
    customers_deactivated: int
    contacts_anonymised: int
    tokens_revoked: int
    paddle_subscription_cancelled: bool
    stripe_account_detached: bool


class AccountDeletionChannelDisclosure(BaseModel):
    channel: Literal["paddle", "app_store"]
    subscription_id: str
    status: str
    expires_at: datetime | None
    auto_renew_enabled: bool | None
    acknowledgement: str
    disclosure: str


class AccountDeletionDisclosureRead(BaseModel):
    tenant_id: UUID
    required_acknowledgements: list[str]
    local_access_disclosure: str
    retention_disclosure: str
    billing_channels: list[AccountDeletionChannelDisclosure]


class AccountDeletionRequest(BaseModel):
    password: str = Field(..., min_length=1, max_length=128)
    confirm_slug: str = Field(..., min_length=1, max_length=63)
    reason: str | None = Field(default=None, max_length=2000)
    acknowledgements: list[str] = Field(default_factory=list, max_length=8)


class AccountDeletionRead(BaseModel):
    tenant_id: UUID
    status: str
    deleted_at: datetime
    users_deactivated: int
    customers_deactivated: int
    contacts_anonymised: int
    tokens_revoked: int
    paddle_subscription_cancelled: bool
    paddle_cancellation_pending: bool
    app_store_revocation_required: bool
    app_store_note: str | None
    stripe_account_detached: bool
    provider_errors: list[str]
    confirmation_email_sent: bool


class CustomerDeletionDisclosureRead(BaseModel):
    required_acknowledgements: list[str]
    access_disclosure: str
    retention_disclosure: str


class CustomerDeletionRequest(BaseModel):
    confirm_email: EmailStr
    password: str | None = Field(default=None, min_length=1, max_length=128)
    verification_secret: str | None = Field(default=None, min_length=1, max_length=128)
    acknowledgements: list[str] = Field(default_factory=list, max_length=4)


class CustomerDeletionVerificationResponse(BaseModel):
    expires_at: datetime


class CustomerDeletionRead(BaseModel):
    customer_id: UUID
    tenant_id: UUID
    status: str
    deleted_at: datetime
    tokens_revoked: int
    confirmation_email_sent: bool
    quote_requests_anonymised: int = 0
    communications_anonymised: int = 0
    notifications_deleted: int = 0
    media_assets_deleted: int = 0
    media_objects_failed: int = 0


# ---------------------------------------------------------------------------
# Mobile pivot schemas
# ---------------------------------------------------------------------------


class BusinessPublicConfig(BaseModel):
    """White-label config returned to the iOS app before authentication."""

    slug: str
    code: str | None = None
    name: str
    logo_url: str | None = Field(default=None, serialization_alias="logoUrl")
    primary_color: str = Field(default="#2563EB", serialization_alias="primaryColor")
    secondary_color: str = Field(default="#1D4ED8", serialization_alias="secondaryColor")
    business_services: list[str] = Field(
        default_factory=list, serialization_alias="businessServices"
    )
    contact_phone: str | None = Field(default=None, serialization_alias="contactPhone")
    address: str | None = None
    # Tenant contact email homeowners can reply to, and the public review link
    # (from tenant settings) the portal surfaces after completed work.
    reply_email: str | None = Field(default=None, serialization_alias="replyEmail")
    review_url: str | None = Field(default=None, serialization_alias="reviewUrl")


class PublicContactInput(BaseModel):
    """Homeowner contact details captured by the public quote-request form."""

    name: str = Field(..., min_length=1, max_length=255)
    email: EmailStr | None = None
    phone: str | None = Field(default=None, max_length=50)
    address: str | None = Field(default=None, max_length=2000)
    postcode: str | None = Field(default=None, max_length=20)
    preferred_contact_method: str | None = Field(default=None, max_length=20)


class PublicQuoteRequestCreate(BaseModel):
    """A quote request submitted by a homeowner via the white-label app.

    No authentication is required: the target business is identified by slug in
    the URL. Everything else is the captured questionnaire data.
    """

    contact: PublicContactInput
    category: str | None = Field(default=None, max_length=100)
    title: str | None = Field(default=None, max_length=255)
    raw_text: str | None = None
    structured_data: dict[str, Any] = Field(default_factory=dict)
    urgency: str = Field(default="normal", max_length=50)
    media_urls: list[str] = Field(default_factory=list)
    preferred_dates: list[dict[str, Any]] = Field(default_factory=list)
    safety_review_required: bool = False
    marketing_consent: bool = False
    # When true the ack awaits a single bounded quick AI check (hard timeout,
    # fail-open) and may carry an inline follow-up question + guest thread
    # token. The background draft runs regardless.
    sync_check: bool = False
    # How the customer arrived at the intake form; persisted on the lead
    # (QuoteRequest.entry_channel) and recorded on AI telemetry.
    entry_channel: Literal["qr", "code", "widget", "direct", "app"] | None = None


class PublicIntakeCheck(BaseModel):
    """Result of the quick AI check embedded in the quote-request ack.

    ``status`` is ``questions`` (a follow-up question + guest thread token are
    included), ``ok`` (the AI needs nothing more) or ``unavailable`` (the
    check timed out or errored — the background draft still runs).
    """

    status: str
    question: str | None = None
    thread_token: str | None = None
    thread_expires_at: datetime | None = None


class PublicQuoteRequestAck(BaseModel):
    """Minimal acknowledgement returned to the (unauthenticated) homeowner."""

    id: UUID
    status: str
    reference: str
    ai_check: PublicIntakeCheck | None = None


class CustomerCreate(BaseModel):
    full_name: str = Field(..., min_length=1, max_length=255)
    email: EmailStr
    phone: str | None = Field(default=None, max_length=50)
    password: str | None = Field(default=None, min_length=8, max_length=128)
    marketing_consent: bool = False
    preferred_contact_method: str | None = Field(default=None, max_length=50)
    address: str | None = Field(default=None, max_length=2000)
    postcode: str | None = Field(default=None, max_length=20)
    parking_notes: str | None = None
    access_notes: str | None = None


class CustomerUpdate(BaseModel):
    full_name: str | None = Field(default=None, min_length=1, max_length=255)
    phone: str | None = Field(default=None, max_length=50)
    address: str | None = Field(default=None, max_length=2000)
    postcode: str | None = Field(default=None, max_length=20)
    preferred_contact_method: str | None = Field(default=None, max_length=50)
    parking_notes: str | None = None
    access_notes: str | None = None
    marketing_consent: bool | None = None


class CustomerRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    tenant_id: UUID
    contact_id: UUID | None
    email: str
    full_name: str
    phone: str | None
    address: str | None
    postcode: str | None
    property_profile: dict[str, Any] = Field(default_factory=dict)
    is_active: bool
    marketing_consent: bool
    preferred_contact_method: str | None
    parking_notes: str | None = None
    access_notes: str | None = None
    created_at: datetime
    updated_at: datetime


class CustomerRegister(BaseModel):
    """Homeowner self-registration against a specific business (by slug)."""

    slug: str = Field(..., min_length=2, max_length=63)
    full_name: str = Field(..., min_length=1, max_length=255)
    email: EmailStr
    phone: str | None = Field(default=None, max_length=50)
    password: str = Field(..., min_length=8, max_length=128)
    marketing_consent: bool = False
    address: str | None = Field(default=None, max_length=2000)
    postcode: str | None = Field(default=None, max_length=20)
    preferred_contact_method: str | None = Field(default=None, max_length=50)
    quote_request_id: UUID | None = Field(
        default=None,
        validation_alias=AliasChoices("quote_request_id", "quoteRequestId"),
        serialization_alias="quoteRequestId",
    )


class PreferredDateInput(BaseModel):
    """One preferred visit date in the portal client shape (``{"date": "YYYY-MM-DD"}``).

    ``time`` is an optional coarse window label ("morning" / "afternoon") —
    the public availability is by date only, so customers never pick exact
    clock times against the electrician's calendar.
    """

    date: str = Field(..., min_length=1, max_length=40)
    time: str | None = Field(default=None, max_length=20)

    def as_string(self) -> str:
        """Storage form on ``Quote.accepted_dates`` ("YYYY-MM-DD (morning)")."""
        return format_preferred_date(self.date, self.time)


class CustomerQuoteAccept(BaseModel):
    """Acceptance payload: the customer reconfirms preferred visit dates.

    Accepts both the app shape (``["Fri 12 Sep", ...]``) and the portal shape
    (``[{"date": "YYYY-MM-DD"}, ...]``); both normalise to the same
    ``accepted_dates`` string list stored on the quote. Ranked: the first
    entry is the customer's 1st choice. At most 3 preferences.
    """

    preferred_dates: list[str | PreferredDateInput] | None = Field(default=None, max_length=3)

    def preferred_date_strings(self) -> list[str] | None:
        """Normalise both accepted shapes to the stored string list."""
        if self.preferred_dates is None:
            return None
        return [d if isinstance(d, str) else d.as_string() for d in self.preferred_dates]


class PublicQuotePreferences(BaseModel):
    """Ranked date/time-window preferences submitted from the public quote page.

    Stored on ``Quote.accepted_dates`` in the same string form the acceptance
    payload normalises to, so every consumer (staff notification, draft job,
    convert-to-job prefill) reads one format.
    """

    preferences: list[PreferredDateInput] = Field(..., min_length=1, max_length=3)

    def preference_strings(self) -> list[str]:
        """Normalise to the stored string list."""
        return [p.as_string() for p in self.preferences]


class CustomerLogin(BaseModel):
    # Optional: when omitted, the account is located by email across tenants
    # (mobile is tenant-agnostic at login; tenants were a web-subdomain hangover).
    slug: str | None = Field(default=None, min_length=2, max_length=63)
    email: EmailStr
    password: str = Field(..., min_length=1, max_length=128)


class CustomerTenantAssociation(BaseModel):
    """One business (tenant) a customer account email is associated with.

    Login resolves a single current tenant today, but the response always
    carries the full association list so multi-tenant customers (a homeowner
    using several electricians on the platform) can be supported without an
    API shape change.
    """

    tenant_id: UUID
    slug: str
    name: str
    # True for the tenant the issued bearer token is scoped to.
    is_current: bool


class CustomerTokenResponse(BaseModel):
    access_token: str = Field(serialization_alias="accessToken")
    token_type: str = Field(default="bearer", serialization_alias="tokenType")
    customer: CustomerRead
    # Every active tenant association for this email; empty only in hand-built
    # responses. Post-auth tenant resolution, so this is never disclosed
    # before credentials check out.
    tenants: list[CustomerTenantAssociation] = Field(default_factory=list)


class CustomerMagicLinkExchange(BaseModel):
    """Token exchange payload for POST /customer/auth/magic."""

    token: str = Field(..., min_length=1, max_length=255)


class CustomerMagicLinkRequest(BaseModel):
    """Magic-link request payload for POST /customer/auth/magic/request."""

    email: EmailStr


class CustomerMagicLinkCustomer(BaseModel):
    """The customer identity returned by the magic-link exchange."""

    id: UUID
    full_name: str
    email: str


class CustomerMagicLinkTokenResponse(BaseModel):
    """Session returned by the magic-link exchange (portal web client)."""

    access_token: str
    token_type: str = "bearer"
    customer: CustomerMagicLinkCustomer
    expires_at: datetime


class CustomerAccountClaim(BaseModel):
    """Claim payload for POST /customer/auth/claim.

    The magic-link token proves inbox ownership; the password turns the
    auto-provisioned passwordless account into a full login account.
    """

    token: str = Field(..., min_length=1, max_length=255)
    password: str = Field(..., min_length=8, max_length=128)


class PropertyCreate(BaseModel):
    customer_id: UUID
    address: str = Field(..., min_length=1, max_length=2000)
    postcode: str = Field(..., min_length=1, max_length=20)
    lat: Decimal | None = None
    lng: Decimal | None = None
    property_type: str | None = Field(default=None, max_length=50)
    bedrooms: int | None = None
    tenure: str | None = Field(default=None, max_length=50)
    epc_rating: str | None = Field(default=None, max_length=10)
    notes: str | None = None


class PropertyRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    tenant_id: UUID
    customer_id: UUID
    address: str
    postcode: str
    lat: Decimal | None
    lng: Decimal | None
    property_type: str | None
    bedrooms: int | None
    tenure: str | None
    epc_rating: str | None
    is_active: bool
    created_at: datetime
    updated_at: datetime


class PricingProfileCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=255)
    profile_type: str = Field(default="time_materials")
    is_default: bool = False
    vat_rate: Decimal = Decimal("0.20")
    markup_percentage: Decimal = Decimal("0.00")
    call_out_fee: Decimal = Decimal("0.0000")
    minimum_charge: Decimal = Decimal("0.0000")


class PricingProfileRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    tenant_id: UUID
    name: str
    profile_type: str
    is_default: bool
    vat_rate: Decimal
    markup_percentage: Decimal
    call_out_fee: Decimal
    minimum_charge: Decimal
    created_at: datetime
    updated_at: datetime


class PricingRateCreate(BaseModel):
    pricing_profile_id: UUID
    category: str = Field(..., max_length=50)
    label: str = Field(..., min_length=1, max_length=255)
    unit: str | None = Field(default=None, max_length=50)
    rate: Decimal = Decimal("0.0000")
    cost: Decimal | None = None
    is_active: bool = True


class PricingRateRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    tenant_id: UUID
    pricing_profile_id: UUID
    category: str
    label: str
    unit: str | None
    rate: Decimal
    cost: Decimal | None
    is_active: bool
    created_at: datetime
    updated_at: datetime


class QuoteRequestCreate(BaseModel):
    contact_id: UUID | None = None
    customer_id: UUID | None = None
    property_id: UUID | None = None
    source: str = Field(default="qr")
    raw_text: str | None = None
    structured_data: dict[str, Any] = Field(default_factory=dict)
    urgency: str = Field(default="normal")
    media_urls: list[str] = Field(default_factory=list)
    preferred_dates: list[dict[str, Any]] = Field(default_factory=list)
    safety_review_required: bool = False


class QuoteRequestUpdate(BaseModel):
    """Fields a tradesperson may edit while reviewing a lead."""

    raw_text: str | None = Field(default=None, max_length=5000)
    structured_data: dict[str, Any] | None = None
    urgency: str | None = Field(default=None, max_length=50)
    status: str | None = Field(default=None, max_length=50)
    quote_id: UUID | None = None
    safety_review_required: bool | None = None
    ai_confidence: Decimal | None = None

    @field_validator("ai_confidence")
    @classmethod
    def _clamp_ai_confidence(cls, value: Decimal | None) -> Decimal | None:
        if value is None:
            return value
        if value < Decimal("0") or value > Decimal("1"):
            raise ValueError("ai_confidence must be between 0 and 1")
        return value.quantize(Decimal("0.0001"))


class QuoteRequestRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    tenant_id: UUID
    contact_id: UUID | None
    customer_id: UUID | None
    property_id: UUID | None
    source: str
    entry_channel: str | None
    raw_text: str | None
    structured_data: dict[str, Any]
    ai_extracted_summary: str | None
    urgency: str
    status: str
    quote_id: UUID | None
    media_urls: list[str]
    triage_flags: list[str]
    preferred_dates: list[dict[str, Any]]
    safety_review_required: bool
    requires_callback: bool
    ai_confidence: Decimal | None
    reviewed_by: UUID | None
    converted_at: datetime | None
    created_at: datetime
    updated_at: datetime
    # Staff follow-up hints, computed on read: the contact's preferred channel
    # (falling back to structured_data.preferredContact) and whether the linked
    # customer can be reached via in-app chat (claimed password account or a
    # registered push token). Unreachable leads need a phone/email follow-up.
    contact_preferred_method: str | None = None
    customer_reachable: bool = False
    quote_generation_status: str | None = None
    customer: ContactRead | None = Field(
        default=None, validation_alias="contact", serialization_alias="customer"
    )
    quote: QuoteRead | None = None

    @model_validator(mode="before")
    @classmethod
    def _extract_quote_generation_status(cls, value: Any) -> Any:
        quote = value.get("quote") if isinstance(value, dict) else getattr(value, "quote", None)
        if quote is None:
            return value
        extra_data = (
            quote.get("extra_data")
            if isinstance(quote, dict)
            else getattr(quote, "extra_data", None)
        ) or {}
        rag = extra_data.get("rag") if isinstance(extra_data, dict) else None
        status = rag.get("generation_status") if isinstance(rag, dict) else None
        if isinstance(value, dict):
            return {**value, "quote_generation_status": status}
        value.quote_generation_status = status
        return value


class QuoteRequestMediaCreate(BaseModel):
    file_url: str
    file_key: str | None = None
    mime_type: str | None = Field(default=None, max_length=100)
    size_bytes: int | None = None
    source: str = Field(default="in_app")
    kind: MediaAssetKind = "general"


class JobMediaCreate(BaseModel):
    """Attach an uploaded photo to a job (staff)."""

    file_url: str
    file_key: str | None = None
    mime_type: str | None = Field(default=None, max_length=100)
    size_bytes: int | None = None
    source: str = Field(default="in_app")
    kind: MediaAssetKind = "general"


class JobMediaUpdate(BaseModel):
    kind: MediaAssetKind


class AiInterpretLineItem(BaseModel):
    kind: str = Field(..., max_length=50)
    description: str
    qty: Decimal = Decimal("1")
    unit: str
    unit_price: Decimal


class AiInterpretQuoteRequest(BaseModel):
    quote_request_id: UUID


class AiInterpretQuoteResponse(BaseModel):
    confidence: float = Field(..., ge=0.0, le=1.0)
    route: str
    assumptions: list[str] = Field(default_factory=list)
    line_items: list[AiInterpretLineItem] = Field(default_factory=list)
    callout_fee: Decimal = Decimal("0.00")
    minimum_charge: Decimal = Decimal("0.00")
    emergency_multiplier: Decimal = Decimal("1.00")
    compliance_notes: list[str] = Field(default_factory=list)


class OnboardingStepUpdate(BaseModel):
    step: str
    value: dict[str, Any] = Field(default_factory=dict)


class OnboardingStatusRead(BaseModel):
    status: str
    onboarding_progress: dict[str, Any]
    launch_enabled: bool = False
    pending_steps: list[str] = Field(default_factory=list)


class CertificateObservation(BaseModel):
    code: Literal["C1", "C2", "C3", "FI"]
    description: str = ""
    circuit_reference: str = ""
    location: str = ""
    remedial_action: str = ""

    @field_validator("code", mode="before")
    @classmethod
    def _normalise_code(cls, value: Any) -> Any:
        return value.strip().upper() if isinstance(value, str) else value

    @field_validator(
        "description", "circuit_reference", "location", "remedial_action", mode="before"
    )
    @classmethod
    def _coerce_text(cls, value: Any) -> Any:
        if value is None:
            return ""
        if isinstance(value, (int, float, Decimal)) and not isinstance(value, bool):
            return format(Decimal(str(value)).normalize(), "f")
        return value


class CertificateCircuitResult(BaseModel):
    circuit_reference: str = ""
    description: str = ""
    protective_device: str = ""
    rating_amps: str = ""
    zs_ohms: str = ""
    insulation_resistance_megohms: str = ""
    polarity_verified: bool | None = None
    rcd_trip_ms: str = ""
    notes: str = ""

    @field_validator(
        "circuit_reference",
        "description",
        "protective_device",
        "rating_amps",
        "zs_ohms",
        "insulation_resistance_megohms",
        "rcd_trip_ms",
        "notes",
        mode="before",
    )
    @classmethod
    def _coerce_numbers_to_text(cls, value: Any) -> Any:
        # AI drafting naturally emits numbers for amps/ohms/ms; the report
        # stores them as text (">200", "0.85"). Coerce instead of failing
        # the whole draft (#696).
        if isinstance(value, bool) or value is None:
            return value
        if isinstance(value, (int, float, Decimal)):
            return format(Decimal(str(value)).normalize(), "f")
        return value

    @field_validator("polarity_verified", mode="before")
    @classmethod
    def _coerce_polarity(cls, value: Any) -> Any:
        if isinstance(value, str):
            lowered = value.strip().lower()
            if lowered in {"yes", "true", "pass", "passed", "verified", "ok"}:
                return True
            if lowered in {"no", "false", "fail", "failed", "not verified"}:
                return False
            return None
        return value


class CertificatePayload(BaseModel):
    client_name: str = ""
    client_address: str = ""
    client_email: str = ""
    client_phone: str = ""
    installation_address: str = ""
    # Prefilled from the job/contact/tenant record at draft time (see
    # routers.certificates._prefill_payload); every field stays editable and
    # ai_metadata["prefill_sources"] records where each value came from.
    job_reference: str = ""
    reason_for_report: str = ""
    premises_type: str = ""
    inspection_date: date | None = None
    inspector_name: str = ""
    inspector_company: str = ""
    inspector_address: str = ""
    inspector_contact: str = ""
    qualification_reference: str = ""
    extent: str = ""
    limitations: str = ""
    overall_assessment: Literal["satisfactory", "unsatisfactory", "needs_review"] = "needs_review"
    next_inspection_date: date | None = None
    supply_details: str = ""
    observations: list[CertificateObservation] = Field(default_factory=list)
    circuits: list[CertificateCircuitResult] = Field(default_factory=list)

    @field_validator("circuits", mode="after")
    @classmethod
    def _drop_empty_circuits(
        cls, circuits: list[CertificateCircuitResult]
    ) -> list[CertificateCircuitResult]:
        # An entirely empty circuit carries no information and must never
        # be persisted (UI pass 1 Jan: empty circuit accepted). The mobile
        # form rejects it with a message; server-side we drop it so an AI
        # draft emitting a blank circuit doesn't fail the whole draft.
        def _empty(c: CertificateCircuitResult) -> bool:
            texts = [
                c.circuit_reference,
                c.description,
                c.protective_device,
                c.rating_amps,
                c.zs_ohms,
                c.insulation_resistance_megohms,
                c.rcd_trip_ms,
                c.notes,
            ]
            return not any(t.strip() for t in texts) and c.polarity_verified is None

        return [c for c in circuits if not _empty(c)]

    notes: str = ""

    @field_validator("inspection_date", "next_inspection_date", mode="before")
    @classmethod
    def _coerce_dates(cls, value: Any) -> Any:
        # AI may emit prose ("5 years") or datetimes; keep ISO dates only.
        if isinstance(value, str):
            text = value.strip()
            if not text:
                return None
            try:
                return date.fromisoformat(text[:10])
            except ValueError:
                return None
        return value

    @field_validator("overall_assessment", mode="before")
    @classmethod
    def _coerce_assessment(cls, value: Any) -> Any:
        if isinstance(value, str):
            lowered = value.strip().lower().replace(" ", "_").replace("-", "_")
            if lowered in {"satisfactory", "unsatisfactory", "needs_review"}:
                return lowered
            if "unsatisfactory" in lowered:
                return "unsatisfactory"
            if "satisfactory" in lowered:
                return "satisfactory"
            return "needs_review"
        return value


class CertificateDraftCreate(BaseModel):
    job_id: UUID
    transcript: str = Field(min_length=5, max_length=12000)
    media_asset_id: UUID | None = None


class CertificateUpdate(BaseModel):
    payload: CertificatePayload


class CertificateIssueRequest(BaseModel):
    signer_name: str = Field(min_length=2, max_length=255)
    attestation: Literal[
        "I have verified this report against the inspection, test results and current BS 7671 requirements."
    ]


class CertificateRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    tenant_id: UUID
    job_id: UUID
    contact_id: UUID
    source_media_id: UUID | None
    remedial_quote_id: UUID | None
    remedial_quote_error: str | None
    certificate_number: str | None
    standard: str
    status: str
    payload: CertificatePayload
    ai_metadata: dict[str, Any]
    generation_error: str | None
    issued_by_id: UUID | None
    issued_by_name: str | None
    issued_at: datetime | None
    signature_attestation: str | None
    created_at: datetime
    updated_at: datetime
