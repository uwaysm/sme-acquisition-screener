"""Common record shared by directory and listing adapters."""

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class Target:
    """Missing values are None. Amounts are AUD and margins are fractions."""

    id: str
    business_name: str
    source: str
    abn: str | None = None
    industry: str | None = None
    anzsic_division: str | None = None
    sub_industry: str | None = None
    suburb: str | None = None
    state: str | None = None
    postcode: str | None = None
    lat: float | None = None
    lon: float | None = None
    revenue_aud: float | None = None
    ebitda_aud: float | None = None
    ebitda_margin: float | None = None
    employees: int | None = None
    years_operating: int | None = None
    est_owner_age: int | None = None
    succession_signals: str | None = None
    asking_price_aud: float | None = None
    source_url: str | None = None
    listing_date: str | None = None
    description: str | None = None
    seller: str | None = None
    price_text: str | None = None
    established: str | None = None
    recurring_revenue_share: float | None = None
