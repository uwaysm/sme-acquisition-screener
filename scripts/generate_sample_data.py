"""Rebuild the fictional portfolio using a fixed seed and suburb centroids."""

import csv
import random
from dataclasses import asdict, replace
from pathlib import Path

from sme_screener.models import Target
from sme_screener.normalise import division, succession_signals

LOCATIONS = [
    ("Welshpool", "WA", "6106", -31.99, 115.95),
    ("Osborne Park", "WA", "6017", -31.90, 115.81),
    ("Malaga", "WA", "6090", -31.86, 115.89),
    ("Fremantle", "WA", "6160", -32.06, 115.75),
    ("Joondalup", "WA", "6027", -31.74, 115.77),
    ("Canning Vale", "WA", "6155", -32.07, 115.91),
    ("Midland", "WA", "6056", -31.89, 116.01),
    ("Bunbury", "WA", "6230", -33.33, 115.64),
    ("Geraldton", "WA", "6530", -28.78, 114.61),
    ("Parramatta", "NSW", "2150", -33.81, 151.00),
    ("Newcastle", "NSW", "2300", -32.93, 151.78),
    ("Dandenong", "VIC", "3175", -37.99, 145.21),
    ("Geelong", "VIC", "3220", -38.15, 144.36),
    ("Rocklea", "QLD", "4106", -27.54, 153.00),
    ("Townsville", "QLD", "4810", -19.26, 146.82),
    ("Wingfield", "SA", "5013", -34.84, 138.56),
    ("Hobart", "TAS", "7000", -42.88, 147.33),
    ("Fyshwick", "ACT", "2609", -35.33, 149.17),
    ("Darwin", "NT", "0800", -12.46, 130.84),
]

# Service line, margin range (%) and indicative turnover per employee ($000).
SECTORS = {
    "HVAC": ("Chiller maintenance", 11, 24, 240),
    "Electrical": ("Industrial testing", 10, 21, 220),
    "Plumbing": ("Drain maintenance", 10, 23, 210),
    "Commercial cleaning": ("Office contracts", 7, 16, 105),
    "Pest control": ("Termite inspections", 14, 28, 180),
    "Accounting": ("Bookkeeping practices", 18, 34, 175),
    "Managed IT": ("Network support", 13, 26, 265),
    "Distribution": ("Industrial consumables", 6, 15, 510),
    "Light manufacturing": ("Sheet metal fabrication", 8, 19, 285),
    "Healthcare": ("Allied health clinics", 13, 28, 195),
    "Childcare": ("Early learning centres", 10, 22, 125),
    "Logistics": ("Regional freight", 6, 16, 265),
    "Landscaping": ("Commercial installations", 8, 17, 150),
    "Fire safety": ("Sprinkler servicing", 14, 26, 215),
    "Engineering": ("Civil consulting", 12, 24, 235),
}


def _recurring_share(sector: str, rng: random.Random) -> float:
    """Simulate more contract revenue for ongoing service providers."""
    if sector in {"Managed IT", "Commercial cleaning", "Pest control", "Fire safety"}:
        bounds = (0.55, 0.95)
    elif sector in {"HVAC", "Electrical", "Plumbing", "Accounting", "Childcare"}:
        bounds = (0.35, 0.85)
    else:
        bounds = (0.05, 0.60)
    return round(rng.uniform(*bounds), 3)


def generate() -> list[Target]:
    """Create 300 distinct companies and 25 overlapping directory records."""
    rng = random.Random(2026)
    shares = random.Random("recurring-2026")  # Preserve existing company IDs and facts.
    prefixes = "Avo Bex Ciro Doro Evi Feno Gavi Hexi Ixo Jovi Kivo Lumo Mavi Noro Orvi Pax Quo Rilo Sovi Tovi"
    suffixes = "bryn cove dael fern glen hale ix jora kest lune mere nex orra pike quay"
    brands = [prefix + suffix for prefix in prefixes.split() for suffix in suffixes.split()]
    rng.shuffle(brands)
    rows = []
    for index, brand in enumerate(brands, 1):
        suburb, state, postcode, lat, lon = rng.choice(LOCATIONS)
        sector = rng.choice(list(SECTORS))
        service, low, high, per_head = SECTORS[sector]
        revenue = round(500_000 * 60 ** rng.random(), -3)
        margin = round(rng.uniform(low, high) / 100, 3)
        age = rng.randint(37, 74)
        tenure = rng.randint(3, min(40, age - 22))
        note = rng.choice(["", "", "Planning retirement.", "No family successor.",
                           "Succession discussions underway."]) if age >= 55 else ""
        if tenure >= 20:
            note = f"Founder still active after {tenure} years. {note}".strip()
        title = " ".join(word if word.isupper() else word.title() for word in sector.split())
        rows.append(Target(
            id=f"SYN-{index:03}", business_name=f"{brand} {title} Pty Ltd",
            abn=f"SYN-{index:011}", source="directory_a" if index <= 200 else "directory_b",
            industry=sector, anzsic_division=division(sector), sub_industry=service,
            suburb=suburb, state=state, postcode=postcode, lat=lat, lon=lon,
            revenue_aud=revenue, ebitda_aud=round(revenue * margin), ebitda_margin=margin,
            employees=max(2, round(revenue / (per_head * 1000) * rng.uniform(.8, 1.2))),
            recurring_revenue_share=_recurring_share(sector, shares),
            years_operating=tenure, est_owner_age=age,
            succession_signals=succession_signals(note, age) or "none",
            description=f"{service} in {suburb}. {note}".strip(),
        ))
    for index, row in enumerate(rng.sample(rows[:200], 25)):
        rows.append(replace(row, id=f"ALT-{index:03}", source="directory_b",
                            business_name=row.business_name.removesuffix(" Pty Ltd"),
                            abn=row.abn if index % 2 else None, est_owner_age=None, description=None))
    return rows


if __name__ == "__main__":
    records = generate()
    path = Path(__file__).resolve().parents[1] / "data/sample/businesses.csv"
    with path.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=asdict(records[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(map(asdict, records))
