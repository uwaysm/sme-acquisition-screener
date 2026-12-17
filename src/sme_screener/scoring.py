"""Deterministic scoring with a human-readable audit trail."""

from dataclasses import asdict
from math import asin, cos, isfinite, radians, sin, sqrt

import pandas as pd

from .criteria import LABELS, Criteria, Near, Rule
from .models import Target


def display(field: str, value: float) -> str:
    """Format money, ratios and counts for explanations."""
    if field.endswith("_aud"):
        return f"A${value:,.0f}"
    if field in {"ebitda_margin", "recurring_revenue_share"}:
        return f"{value:.1%}"
    return f"{value:g}"


def requirement(rule: Rule) -> str:
    """Text shared by the explanation and the workbook thesis sheet."""
    if rule.near:
        return f"within {rule.near.radius_km:g} km of {rule.near.label}"
    if rule.choices:
        return ", ".join(rule.choices)
    bounds = []
    if rule.minimum is not None:
        bounds.append(f"at least {display(rule.field, rule.minimum)}")
    if rule.maximum is not None:
        bounds.append(f"at most {display(rule.field, rule.maximum)}")
    target = " and ".join(bounds)
    if rule.ideal is not None:
        target += f", ideal {display(rule.field, rule.ideal)} ({rule.floor:.0%} at bounds)"
    return target


def _distance_km(lat: float, lon: float, centre: Near) -> float:
    """Haversine distance on a sphere with Earth's mean radius."""
    half_lat = radians(lat - centre.lat) / 2
    half_lon = radians(lon - centre.lon) / 2
    haversine = sin(half_lat)**2 + cos(radians(lat)) * cos(radians(centre.lat)) * sin(half_lon)**2
    return 2 * 6371.0088 * asin(sqrt(min(1, haversine)))


def _numeric_fit(value: float, rule: Rule) -> tuple[float, str]:
    low, high, ideal = rule.minimum, rule.maximum, rule.ideal
    edge = rule.floor if ideal is not None else 1.0
    if low is not None and value < low:
        return edge * max(0, value / low) if low else 0.0, "below"
    if high is not None and value > high:
        return edge * high / value, "above"
    if ideal is not None:
        bound = low if value < ideal else high
        if bound is not None:
            return 1 - (1 - edge) * (value - ideal) / (bound - ideal), "meets"
    return 1.0, "meets"


SIGNAL_STRENGTH = {
    "retirement": 0.9, "no family successor": 0.8, "succession": 0.75,
    "health reasons": 0.7, "owner relocating": 0.7, "owner 60+": 0.5, "long tenure": 0.25,
}


def _signals(value: str) -> set[str]:
    return {signal.strip().casefold().replace("owner over 60", "owner 60+")
            for signal in value.split("|")}


def _category_fit(value: str, rule: Rule) -> tuple[float, str, bool, bool]:
    label = LABELS[rule.field]
    if rule.field != "succession_signals":
        match = value.casefold() in {choice.casefold() for choice in rule.choices}
        result = "matches" if match else "outside"
        return float(match), f"{label} {value} {result} preference", True, match
    matches = _signals(value) & _signals("|".join(rule.choices))
    if not matches:
        return 0.0, f"{label} {value} outside preference", True, False
    strongest = max(SIGNAL_STRENGTH.get(signal, 0.5) for signal in matches)
    fit = min(1.0, strongest + 0.1 * (len(matches) - 1))
    reason = f"{label} {', '.join(sorted(matches))} earns {fit:.0%} credit"
    return fit, reason, True, True


def evaluate(row: Target, rule: Rule, credit: float) -> tuple[float, str, bool, bool]:
    """Return fit, rationale, observed flag and exact pass for hard exclusions."""
    field = rule.field
    label = LABELS[field]
    missing = (credit, f"{label} unknown. Missing-data credit {credit:.0%}", False, False)
    if rule.near:
        if row.lat is None or row.lon is None or not isfinite(row.lat) or not isfinite(row.lon):
            return missing
        distance = _distance_km(row.lat, row.lon, rule.near)
        ratio = distance / rule.near.radius_km
        fit = min(1.0, max(0.0, (3 - ratio) / 2))
        reason = f"Location {distance:.1f} km from {rule.near.label} (radius {rule.near.radius_km:g} km)"
        return fit, reason, True, ratio <= 1

    value = getattr(row, field)
    if value is None or (isinstance(value, float) and not isfinite(value)):
        return missing
    if rule.choices:
        return _category_fit(value, rule)
    fit, result = _numeric_fit(value, rule)
    reason = f"{label} {display(field, value)} {result} target of {requirement(rule)}"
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
        points = 0.0
        observed = 0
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
