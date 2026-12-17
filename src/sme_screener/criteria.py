"""Parse a small, explicit acquisition thesis language."""

from dataclasses import dataclass
from math import isfinite
from pathlib import Path
from typing import Any

import yaml

from .normalise import STATES, industry_label, state_code

LABELS = {
    "state": "State", "industry": "Industry", "revenue_aud": "Revenue",
    "ebitda_aud": "EBITDA", "ebitda_margin": "EBITDA margin",
    "est_owner_age": "Owner age", "succession_signals": "Succession",
    "years_operating": "Years operating", "employees": "Employees",
    "asking_price_aud": "Asking price", "location": "Location",
    "recurring_revenue_share": "Recurring revenue share",
}


@dataclass(frozen=True)
class Near:
    """Centre and full-credit radius for a geographic preference."""

    lat: float
    lon: float
    radius_km: float
    label: str


@dataclass(frozen=True)
class Rule:
    """One eligibility condition or weighted preference in a thesis."""

    field: str
    weight: float
    hard: bool = False
    minimum: float | None = None
    maximum: float | None = None
    choices: tuple[str, ...] = ()
    ideal: float | None = None
    floor: float = 0.6
    near: Near | None = None


@dataclass(frozen=True)
class Criteria:
    """Validated rules and the credit assigned to unknown soft inputs."""

    name: str
    rules: tuple[Rule, ...]
    missing_credit: float = 0.4

    @property
    def weights(self) -> dict[str, float]:
        """Normalise after validation or dashboard edits."""
        total = sum(rule.weight for rule in self.rules)
        if total <= 0:
            raise ValueError("Give at least one criterion a positive weight")
        return {rule.field: rule.weight / total for rule in self.rules}


def _number(value: object, label: str) -> float:
    if type(value) not in (int, float) or not isfinite(value) or value < 0:
        raise ValueError(f"{label} must be a finite non-negative number")
    return float(value)


def _near(options: object) -> Near:
    if not isinstance(options, dict) or set(options) != {"lat", "lon", "radius_km", "label"}:
        raise ValueError("location.near requires lat, lon, radius_km and label")
    for key, limit in (("lat", 90), ("lon", 180)):
        value = options[key]
        if type(value) not in (float, int) or not -limit <= value <= limit:
            raise ValueError(f"Invalid location.near.{key}")
    radius = _number(options["radius_km"], "radius_km")
    label = options["label"]
    if not radius or not isinstance(label, str) or not label.strip():
        raise ValueError("Provide a positive radius_km and a nonempty label")
    return Near(options["lat"], options["lon"], radius, label.strip())


def _choices(field: str, values: object) -> tuple[str, ...]:
    if not isinstance(values, list) or not values or not all(
        isinstance(value, str) and value.strip() for value in values
    ):
        raise ValueError(f"{field}.in requires a nonempty list of strings")
    choices = [value.strip() for value in values]
    if field == "state":
        choices = [state_code(value) for value in choices]
        if not set(choices).issubset(STATES.values()):
            raise ValueError("state.in contains an unknown Australian state or territory")
    elif field == "industry":
        choices = [industry_label(value) for value in choices]
    return tuple(choices)


def _numeric_rule(field: str, weight: float, hard: bool, options: dict[str, Any]) -> Rule:
    low, high, ideal = (
        _number(options[key], f"{field}.{key}") if key in options else None
        for key in ("min", "max", "ideal")
    )
    if low is None and high is None:
        raise ValueError(f"{field} needs a min or max")
    if low is not None and high is not None and low > high:
        raise ValueError(f"{field}.min exceeds max")
    if field in {"ebitda_margin", "recurring_revenue_share"} and max(
        low or 0, high or 0, ideal or 0
    ) > 1:
        raise ValueError(f"{field} must be a fraction such as 0.12")
    if ideal is not None and ((low is not None and ideal <= low)
                              or (high is not None and ideal >= high)):
        raise ValueError(f"{field}.ideal must be strictly inside the bounds")
    floor = _number(options.get("floor", 0.6), f"{field}.floor")
    if floor > 1 or ("floor" in options and ideal is None):
        raise ValueError(f"{field}.floor requires an ideal and must be between 0 and 1")
    return Rule(field, weight, hard, low, high, ideal=ideal, floor=floor)


def _parse_rule(field: str, options: dict[str, Any]) -> Rule:
    if field not in LABELS or not isinstance(options, dict):
        raise ValueError(f"Invalid criterion {field}. Choose from {', '.join(LABELS)}")
    categorical = field in {"state", "industry", "succession_signals"}
    specific = {"in"} if categorical else {"min", "max", "ideal", "floor"}
    if field == "location":
        specific = {"near"}
    if unknown := set(options) - specific - {"weight", "hard"}:
        raise ValueError(f"{field}: unsupported keys {unknown}")
    weight = _number(options.get("weight", 0), f"{field}.weight")
    hard = options.get("hard", False)
    if not isinstance(hard, bool):
        raise ValueError(f"{field}.hard must be true or false")
    if categorical:
        return Rule(field, weight, hard, choices=_choices(field, options.get("in")))
    if field == "location":
        return Rule(field, weight, hard, near=_near(options.get("near")))
    return _numeric_rule(field, weight, hard, options)


def parse_criteria(text: str) -> Criteria:
    """Parse YAML from an upload or file, rejecting unknown keys and invalid ranges."""
    try:
        data = yaml.safe_load(text)
    except yaml.YAMLError as exc:
        raise ValueError(f"Invalid YAML: {exc}") from exc
    if not isinstance(data, dict) or not isinstance(data.get("name"), str) or not data["name"].strip():
        raise ValueError("Provide a nonempty thesis name")
    if unknown := set(data) - {"name", "criteria", "missing_credit"}:
        raise ValueError(f"Unknown thesis keys {unknown}")
    rules = data.get("criteria")
    if not isinstance(rules, dict) or not rules:
        raise ValueError("criteria must be a nonempty mapping")
    credit = _number(data.get("missing_credit", 0.4), "missing_credit")
    if credit > 1:
        raise ValueError("missing_credit must be between 0 and 1")
    parsed = tuple(_parse_rule(field, options) for field, options in rules.items())
    thesis = Criteria(data["name"], parsed, credit)
    if not any(rule.weight for rule in thesis.rules):
        raise ValueError("Give at least one criterion a positive weight")
    return thesis


def load_criteria(path: Path) -> Criteria:
    """Read a UTF-8 thesis from disk and validate it."""
    return parse_criteria(path.read_text(encoding="utf-8"))
