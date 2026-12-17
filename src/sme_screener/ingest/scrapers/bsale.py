"""Bsale search results only. Do not follow individual listings or contact links."""

import re
from datetime import date
from hashlib import sha256
from urllib.parse import urljoin

from bs4 import BeautifulSoup, Tag

from ...models import Target
from ...normalise import STATES, division, industry_label, parse_price, succession_signals
from .base import PoliteScraper

BASE = "https://bsale.com.au"


def _text(block: Tag, selector: str) -> str:
    node = block.select_one(selector)
    return node.get_text(" ", strip=True) if node else ""


def _operating_years(established: str) -> int | None:
    year = re.search(r"\b(19\d{2}|20\d{2})\b", established)
    current_year = date.today().year
    if year and int(year[1]) <= current_year:
        return current_year - int(year[1])
    duration = re.search(r"(\d+)\+?\s*years", established, re.I)
    return int(duration[1]) if duration else None


def _facts(block: Tag) -> tuple[str, float | None]:
    facts = {}
    for item in block.select("ul.listReset li"):
        label, _, value = item.get_text(" ", strip=True).partition(":")
        facts[label.lower()] = value.strip()
    turnover = facts.get("turnover", "")
    revenue = parse_price(turnover) if re.fullmatch(
        r"A?\$[\d,.]+\s*[km]?", turnover, re.I
    ) else None
    return facts.get("established", ""), revenue


def parse_page(html: str) -> list[Target]:
    """Extract advertised facts. Net profit, forecast and asking price are not EBITDA."""
    results = []
    for block in BeautifulSoup(html, "html.parser").select("div.listing"):
        link = block.select_one("h3 a[href]")
        if not link or not (title := link.get_text(" ", strip=True)):
            continue
        url = urljoin(BASE, link["href"])
        identifier = re.search(r"-(\d+)/?$", url)
        key = identifier[1] if identifier else sha256(url.encode()).hexdigest()[:16]
        location = _text(block, "p.small:not(.text-muted):not(.pricedisplayx)")
        match = re.search(r"\b(WA|NSW|VIC|TAS|NT|SA|QLD|ACT)$", location, re.I)
        suburb = location[:match.start()].rstrip(", ") if match else location
        price = _text(block, "p.pricedisplayx strong")
        description = _text(block, "p.small a:not(.catbadge)")
        badges = [badge.get_text(strip=True) for badge in block.select("a.catbadge")]
        sector = industry_label(" / ".join(badges)) if badges else None
        established, revenue = _facts(block)
        results.append(Target(
            id=f"bsale-{key}", source="bsale", source_url=url, business_name=title,
            seller=_text(block, "p.small.text-muted") or None,
            suburb=suburb or None, state=match[1].upper() if match else None,
            asking_price_aud=parse_price(price), price_text=price or None,
            industry=sector, anzsic_division=division(sector) if sector else None,
            sub_industry=" / ".join(badges) or None, description=description or None,
            established=established or None, years_operating=_operating_years(established),
            revenue_aud=revenue,
            succession_signals=succession_signals(f"{title} {description} {established}"),
        ))
    return results


def scrape(region: str, client: PoliteScraper) -> list[Target]:
    """Follow only the bounded region pagination pattern in the saved fixture."""
    if region.upper() not in STATES.values():
        raise ValueError("Use an Australian state or territory code")
    root = f"{BASE}/businesses-for-sale/{region.lower()}"
    records = {}
    for page in range(1, client.max_pages + 1):
        url = root if page == 1 else f"{root}/page-{page}"
        count = len(records)
        records.update((target.id, target) for target in parse_page(client.fetch(url)))
        if len(records) == count:
            break
    return list(records.values())
