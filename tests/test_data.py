"""Input mapping, Australian conventions and identity resolution."""

from dataclasses import replace
from pathlib import Path

import pandas as pd
import pytest

from sme_screener.dedupe import deduplicate
from sme_screener.ingest.files import load_targets, read_mapping
from sme_screener.models import Target
from sme_screener.normalise import clean_name, industry_label, parse_price, state_code, succession_signals


@pytest.mark.parametrize(("raw", "expected"), [
    ("Acorn Pty Ltd", "Acorn"), ("ACORN PTY. LTD.", "ACORN"),
    ("Old Co Trading As Acorn", "Acorn"), ("Example T/A  Acorn Ltd", "Acorn"),
])
def test_name(raw: str, expected: str) -> None:
    assert clean_name(raw) == expected


@pytest.mark.parametrize("state", ["WA", "w.a.", " Western Australia "])
def test_state(state: str) -> None:
    assert state_code(state) == "WA"


@pytest.mark.parametrize(("raw", "expected"), [
    ("Price: $3,400,000 WIWO", 3400000), ("$200,000 +SAV", 200000),
    ("$350,000 - $450,000", 400000), ("A$1.2m – $1.4m", 1300000),
    ("$1 to 2 million", 1500000), ("$850k-$1.15m", 1000000),
    ("Price: P.O.A.", None), ("Open to offers", None), ("price on application", None),
    ("-$100,000", -100000), ("0", 0), ("POA", None),
])
def test_aud(raw: str, expected: float | None) -> None:
    assert parse_price(raw) == expected


def test_industry() -> None:
    assert industry_label("IT managed services") == "Managed IT"
    assert industry_label("Bookkeeping practices") == "Accounting"


def test_signals() -> None:
    flags = succession_signals("Owner relocating after 20 years for health reasons. "
                                "Plans to retire. No family successor.", 62)
    assert set(flags.split(" | ")) == {"owner relocating", "long tenure", "health reasons",
                                      "retirement", "no family successor", "owner over 60"}
    assert succession_signals("Under management") is None


@pytest.mark.parametrize("suffix", ["csv", "xlsx"])
def test_directory_mapping(suffix: str, tmp_path: Path) -> None:
    mapping = tmp_path / "map.yaml"
    mapping.write_text("Company: business_name\nSales: revenue_aud\n")
    path = tmp_path / f"directory.{suffix}"
    frame = pd.DataFrame([{"Company": "Axo Pty Ltd", "Sales": "$2m", "ebitda_aud": "500k",
                           "postcode": "0800", "industry": "Child care", "abn": "12 111 222 333"}])
    if suffix == "csv":
        frame.to_csv(path, index=False)
    else:
        frame.to_excel(path, index=False)
    row, = load_targets(tmp_path, read_mapping(mapping))
    assert (row.id, row.business_name, row.source) == ("directory-2", "Axo", "directory")
    assert (row.abn, row.postcode) == ("12111222333", "0800")
    assert row.ebitda_margin == 0.25
    assert row.anzsic_division == "Q"


def test_missing_column(tmp_path: Path) -> None:
    (tmp_path / "bad.csv").write_text("Sales\n100")
    with pytest.raises(ValueError, match="business_name"):
        load_targets(tmp_path)


def test_abn_precedes_location_and_keeps_provenance() -> None:
    a = Target("1", "One", "a", abn="SYN-00000000001", revenue_aud=1234)
    b = replace(a, id="2", business_name="Two", source="b", revenue_aud=None,
                employees=15, suburb="Perth")
    unique, report = deduplicate([a, b])
    assert len(unique) == 1
    assert (unique[0].source, unique[0].employees, unique[0].revenue_aud) == ("a | b", 15, 1234)
    assert report[0].method == "ABN"
    assert report[0].kept_id == "2"


def test_fuzzy_and_conflicting_identifiers() -> None:
    a = Target("a", "Zeta Plumbing Pty Ltd", "one", postcode="6000", abn="SYN-00000000001")
    b = replace(a, id="b", business_name="PLUMBING ZETA Services", source="two", abn=None)
    c = replace(a, id="c", abn="SYN-00000000002")
    d = replace(b, id="d", postcode="6100")
    unique, report = deduplicate([a, b, c, d])
    assert len(unique) == 3
    assert report[0].method == "name + locality"
    assert deduplicate([b, c, a, d]) == (unique, report)


def test_synthetic_portfolio() -> None:
    rows = load_targets(Path("data/sample"))
    unique, report = deduplicate(rows)
    assert (len(rows), len(unique), len(report)) == (325, 300, 25)
    assert {r.method for r in report} == {"ABN", "name + locality"}
    assert all(t.abn.startswith("SYN-") and t.anzsic_division for t in unique)
    assert len({t.state for t in unique}) == 8


def test_price_with_reference_and_negative() -> None:
    assert parse_price("Ref 5342, now $1.2m") == 1200000
    assert parse_price("(A$32,000)") == -32000


def test_complementary_financials(tmp_path: Path) -> None:
    (tmp_path / "partial.csv").write_text(
        "business_name,postcode,revenue_aud,ebitda_aud,employees\n"
        "Axo,6106,2000000,,N/A\nAxo Pty Ltd,6106,,500000,18\n"
    )
    rows, _ = deduplicate(load_targets(tmp_path))
    assert rows[0].ebitda_margin == 0.25
    assert rows[0].employees == 18


def test_recurring_share_and_age_threshold() -> None:
    from sme_screener.ingest.files import to_target

    raw = {"business_name": "Example", "recurring_revenue_share": "72%", "est_owner_age": "60"}
    row = to_target(raw, "vendor", 2)
    assert row.recurring_revenue_share == .72
    assert row.succession_signals == "owner 60+"
    with pytest.raises(ValueError, match="recurring_revenue_share"):
        to_target({**raw, "recurring_revenue_share": "101%"}, "vendor", 2)
