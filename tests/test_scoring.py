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
