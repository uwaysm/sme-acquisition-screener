"""Thesis validation, exact arithmetic and deterministic rankings."""

from dataclasses import replace
from pathlib import Path

import pytest

from sme_screener.criteria import Criteria, load_criteria, parse_criteria
from sme_screener.models import Target
from sme_screener.scoring import breakdown, score_targets

THESIS = """
name: Test
missing_credit: 0.25
criteria:
  state: {in: [WA], hard: true}
  industry: {in: [Plumbing], weight: 1}
  revenue_aud: {min: 100, max: 200, weight: 3}
"""
ROW = Target("1", "Fictional", "sample", state="WA", industry="Plumbing", revenue_aud=150)


@pytest.fixture
def thesis() -> Criteria:
    return parse_criteria(THESIS)


@pytest.mark.parametrize("path", sorted(Path("criteria").glob("*.yaml")))
def test_examples(path: Path) -> None:
    thesis = load_criteria(path)
    assert sum(thesis.weights.values()) == pytest.approx(1)


@pytest.mark.parametrize(("old", "new", "message"), [
    ("name", "typo", "name"), ("industry", "size", "criterion"),
    ("weight: 1", "weight: -1", "weight"), ("weight: 3", "weight: true", "weight"),
    ("min: 100", "min: 300", "exceeds"), ("min: 100", "min: .nan", "finite"),
    ("max: 200", "maximum: 200", "unsupported"), ("hard: true", "hard: 1", "hard"),
    ("[WA]", "[ZZ]", "state"), ("[WA]", "WA", "list"),
    ("0.25", "1.1", "missing_credit"), ("revenue_aud", "ebitda_margin", "fraction"),
])
def test_bad_thesis(old: str, new: str, message: str) -> None:
    with pytest.raises(ValueError, match=message):
        parse_criteria(THESIS.replace(old, new))


def test_no_weight() -> None:
    with pytest.raises(ValueError, match="positive"):
        parse_criteria("name: Test\ncriteria: {state: {in: [WA], hard: true}}")


@pytest.mark.parametrize(("revenue", "score", "tier"), [
    (100, 100, "A"), (200, 100, "A"), (50, 62.5, "B"), (400, 62.5, "B"),
    (0, 25, "C"), (None, 43.75, "C"), (float("nan"), 43.75, "C"),
])
def test_math(thesis: Criteria, revenue: float | None, score: float, tier: str) -> None:
    row = score_targets([replace(ROW, revenue_aud=revenue)], thesis).iloc[0]
    assert row.score == score and row.tier == tier
    assert row.data_completeness == (2 / 3 if score == 43.75 else 1)
    assert row.score_industry == 1
    assert row.reason_revenue_aud.startswith("Revenue")
    assert breakdown(row, thesis).points.sum() == pytest.approx(score)


def test_hard_excludes_missing_and_mismatched(thesis: Criteria) -> None:
    frame = score_targets([replace(ROW, state=None), replace(ROW, state="NSW")], thesis)
    assert frame.empty and "rank" in frame


def test_ties(thesis: Criteria) -> None:
    rows = [replace(ROW, id=str(i)) for i in (5, 1, 3)]
    frame = score_targets(rows, thesis)
    assert frame.equals(score_targets(rows[::-1], thesis))
    assert frame.id.tolist() == ["1", "3", "5"]
    assert frame["rank"].tolist() == [1, 2, 3]


@pytest.mark.parametrize(("value", "expected"), [
    (50, .2), (100, .4), (125, .7), (150, 1), (175, .7), (200, .4), (400, .2),
])
def test_sweet_spot(value: float, expected: float) -> None:
    thesis = parse_criteria(THESIS.replace("weight: 3", "weight: 3, ideal: 150, floor: 0.4"))
    row = score_targets([replace(ROW, revenue_aud=value)], thesis).iloc[0]
    assert row.score_revenue_aud == pytest.approx(expected)
    assert "ideal A$150" in row.reason_revenue_aud


def test_one_sided_ideal_and_hard_bounds() -> None:
    thesis = parse_criteria("""
name: Established
criteria:
  years_operating: {min: 5, ideal: 15, weight: 1, hard: true}
  employees: {max: 30, ideal: 15, weight: 1, hard: true}
""")
    rows = [replace(ROW, id=str(years), years_operating=years, employees=staff)
            for years, staff in [(4, 10), (5, 30), (10, 31), (20, 10)]]
    result = score_targets(rows, thesis)
    assert result.id.tolist() == ["20", "5"]
    assert result.score.tolist() == [100, 60]


@pytest.mark.parametrize("rule", [
    "employees: {min: 1, ideal: 0}", "employees: {min: 1, ideal: 3, floor: 1.1}",
    "recurring_revenue_share: {min: 45}", "location: {near: {lat: 45}}",
    "location: {near: {lat: 95, lon: 0, radius_km: 1, label: Origin}}",
    "location: {near: {lat: 0, lon: 0, radius_km: 0, label: Origin}}",
])
def test_invalid_preference(rule: str) -> None:
    with pytest.raises(ValueError):
        parse_criteria(THESIS + "  " + rule)


def test_location_fit_and_hard_radius() -> None:
    text = """
name: Equator
criteria:
  location:
    near: {lat: 0, lon: 0, radius_km: 111.195, label: Origin}
    weight: 1
"""
    rows = [replace(ROW, id=str(lon), lat=0, lon=lon) for lon in (0.5, 2, 4, None)]
    result = score_targets(rows, parse_criteria(text))
    assert result.score.tolist() == [100, 50, 40, 0]
    assert "222.4 km from Origin" in result.iloc[1].reason_location
    assert result.iloc[2].data_completeness == 0
    assert score_targets(rows, parse_criteria(text + "    hard: true")).id.tolist() == ["0.5"]


def test_strength_counts_distinct_matching_signals_only() -> None:
    thesis = parse_criteria("""
name: Transition
criteria:
  succession_signals: {in: [retirement, owner 60+, long tenure], weight: 1}
""")
    signals = ["none", "long tenure", "owner over 60 | owner 60+", "retirement | other",
               "retirement | long tenure"]
    rows = [replace(ROW, id=signal, succession_signals=signal) for signal in signals]
    assert score_targets(rows, thesis).score.tolist() == [100, 90, 50, 25, 0]


def test_perth_scores_are_discriminating() -> None:
    from sme_screener.dedupe import deduplicate
    from sme_screener.ingest.files import load_targets

    rows, _ = deduplicate(load_targets(Path("data/sample")))
    top = score_targets(rows, load_criteria(Path("criteria/example_perth_services.yaml"))).head(10)
    assert top.score.nunique() == 10
    assert top.score.max() < 100
    assert top.score.max() - top.score.min() >= 12
