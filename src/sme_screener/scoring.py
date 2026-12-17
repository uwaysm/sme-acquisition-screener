"""Deterministic scoring with a human-readable audit trail."""

from dataclasses import asdict
from math import isfinite

import pandas as pd

from .criteria import LABELS, Criteria, Rule
from .models import Target


def display(field: str, value: float) -> str:
    if field.endswith("_aud"):
        return f"A${value:,.0f}"
    if field == "ebitda_margin":
        return f"{value:.1%}"
    return f"{value:g}"


def requirement(rule: Rule) -> str:
    """Text shared by the explanation and the workbook thesis sheet."""
    if rule.choices:
        return ", ".join(rule.choices)
    bounds = [(label, display(rule.field, v)) for label, v in
              (("≥", rule.minimum), ("≤", rule.maximum)) if v is not None]
    return " and ".join(f"{label} {value}" for label, value in bounds)


def evaluate(row: Target, rule: Rule, credit: float) -> tuple[float, str, bool, bool]:
    """Return fit, rationale, observed flag and exact pass for hard exclusions."""
    field = rule.field
    label = LABELS[field]
    value = getattr(row, field)
    if value is None or (isinstance(value, float) and not isfinite(value)):
        return credit, f"{label} unknown. Missing-data credit {credit:.0%}", False, False
    if rule.choices:
        observed = {s.strip().casefold() for s in value.split("|")}
        match = any(s.casefold() in observed for s in rule.choices)
        result = "matches" if match else "outside"
        return float(match), f"{label} {value} {result} preference", True, match

    low, high = rule.minimum, rule.maximum
    fit, result = 1.0, "meets"
    if low is not None and value < low:
        fit, result = (max(0, value / low) if low else 0), "below"
    elif high is not None and value > high:
        fit, result = high / value, "above"
    reason = f"{label} {display(field, value)} {result} target {requirement(rule)}"
    return fit, reason, True, result == "meets"


def score_targets(rows: list[Target], thesis: Criteria) -> pd.DataFrame:
    """Filter, rank and keep component scores and reasons alongside source data."""
    weights = thesis.weights
    columns = ["rank", "score", "tier", "data_completeness", *Target.__annotations__]
    for rule in thesis.rules:
        columns.extend([f"score_{rule.field}", f"reason_{rule.field}"])
    results = []
    for row in rows:
        record = asdict(row)
        points = observed = 0
        for rule in thesis.rules:
            fit, reason, known, passed = evaluate(row, rule, thesis.missing_credit)
            if rule.hard and not passed:
                break
            record[f"score_{rule.field}"] = fit
            record[f"reason_{rule.field}"] = reason
            points += weights[rule.field] * fit
            observed += known
        else:
            score = round(100 * points, 2)
            record.update(score=score, tier="A" if score >= 80 else "B" if score >= 60 else "C",
                          data_completeness=observed / len(thesis.rules))
            results.append(record)
    frame = pd.DataFrame(results, columns=columns).sort_values(
        ["score", "data_completeness", "id"], ascending=[False, False, True], ignore_index=True
    )
    frame["rank"] = frame.index + 1
    return frame


def breakdown(record: pd.Series, thesis: Criteria) -> pd.DataFrame:
    """Return unrounded points for plotting, export and CLI explanations."""
    weights = thesis.weights
    return pd.DataFrame([
        {"criterion": LABELS[key], "weight": weight, "fit": record[f"score_{key}"],
         "points": 100 * weight * record[f"score_{key}"], "reason": record[f"reason_{key}"]}
        for key, weight in weights.items()
    ])
