"""Parse a small, explicit acquisition thesis language."""

from dataclasses import dataclass
from math import isfinite
from pathlib import Path

import yaml

from .normalise import STATES, industry_label, state_code

LABELS = {
    "state": "State", "industry": "Industry", "revenue_aud": "Revenue",
    "ebitda_aud": "EBITDA", "ebitda_margin": "EBITDA margin",
    "est_owner_age": "Owner age", "succession_signals": "Succession",
    "years_operating": "Years operating", "employees": "Employees",
    "asking_price_aud": "Asking price",
}


@dataclass(frozen=True)
class Rule:
    field: str
    weight: float
    hard: bool = False
    minimum: float | None = None
    maximum: float | None = None
    choices: tuple[str, ...] = ()


@dataclass(frozen=True)
class Criteria:
    name: str
    rules: tuple[Rule, ...]
    missing_credit: float = 0.4

    @property
    def weights(self) -> dict[str, float]:
        """Normalise after validation or dashboard edits."""
        total = sum(r.weight for r in self.rules)
        if total <= 0:
            raise ValueError("Give at least one criterion a positive weight")
        return {r.field: r.weight / total for r in self.rules}


def _number(value: object, label: str) -> float:
    if type(value) not in (int, float) or not isfinite(value) or value < 0:
        raise ValueError(f"{label} must be a finite non-negative number")
    return float(value)


def _parse_rule(field: str, options: dict) -> Rule:
    if field not in LABELS or not isinstance(options, dict):
        raise ValueError(f"Invalid criterion {field}. Choose from {', '.join(LABELS)}")
    categorical = field in {"state", "industry", "succession_signals"}
    allowed = {"weight", "hard"} | ({"in"} if categorical else {"min", "max"})
    if unknown := set(options) - allowed:
        raise ValueError(f"{field}: unsupported keys {unknown}")
    weight = _number(options.get("weight", 0), f"{field}.weight")
    hard = options.get("hard", False)
    if not isinstance(hard, bool):
        raise ValueError(f"{field}.hard must be true or false")
    if categorical:
        choices = options.get("in")
        if not isinstance(choices, list) or not choices or not all(
            isinstance(s, str) and s.strip() for s in choices
        ):
            raise ValueError(f"{field}.in requires a nonempty list of strings")
        choices = [s.strip() for s in choices]
        if field == "state":
            choices = [state_code(s) for s in choices]
            if not set(choices).issubset(STATES.values()):
                raise ValueError("state.in contains an unknown Australian state or territory")
        elif field == "industry":
            choices = [industry_label(s) for s in choices]
        return Rule(field, weight, hard, choices=tuple(choices))

    bounds = [_number(options[k], f"{field}.{k}") if k in options else None
              for k in ("min", "max")]
    low, high = bounds
    if low is None and high is None:
        raise ValueError(f"{field} needs a min or max")
    if low is not None and high is not None and low > high:
        raise ValueError(f"{field}.min exceeds max")
    if field == "ebitda_margin" and max(low or 0, high or 0) > 1:
        raise ValueError("ebitda_margin must be a fraction such as 0.12")
    return Rule(field, weight, hard, low, high)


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
    thesis = Criteria(data["name"], tuple(_parse_rule(k, v) for k, v in rules.items()), credit)
    if not any(rule.weight for rule in thesis.rules):
        raise ValueError("Give at least one criterion a positive weight")
    return thesis


def load_criteria(path: Path) -> Criteria:
    return parse_criteria(path.read_text(encoding="utf-8"))
