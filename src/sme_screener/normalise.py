"""Australian directory conventions and conservative text extraction."""

import re

STATES = {
    "western australia": "WA", "south australia": "SA", "victoria": "VIC",
    "new south wales": "NSW", "queensland": "QLD", "tasmania": "TAS",
    "northern territory": "NT", "australian capital territory": "ACT",
}

# Canonical label, ANZSIC division code and indicative directory terms.
INDUSTRIES = {
    "HVAC": ("E", r"hvac|air conditioning"),
    "Light manufacturing": ("C", r"manufactur|fabrication"),
    "Electrical": ("E", r"electric"),
    "Plumbing": ("E", r"plumb"),
    "Fire safety": ("E", r"fire (safety|protection)"),
    "Commercial cleaning": ("N", r"cleaning"),
    "Pest control": ("N", r"pest"),
    "Accounting": ("M", r"account|bookkeep"),
    "Managed IT": ("M", r"managed it|it managed|it services|\bmsp\b"),
    "Distribution": ("F", r"distribut|wholesale|export|import"),
    "Healthcare": ("Q", r"health|clinic|medical|aged care|dental"),
    "Childcare": ("Q", r"child ?care"),
    "Logistics": ("I", r"logistic|transport|freight"),
    "Landscaping": ("E", r"landscap"),
    "Engineering": ("M", r"engineering"),
    "Construction": ("E", r"construction|builder"),
    "Hospitality": ("H", r"café|cafe|restaurant|caravan park|hospitality"),
    "Education": ("P", r"educat|training"),
    "Retail": ("G", r"retail|newsagen"),
    "Personal services": ("S", r"salon|personal services"),
}


def clean_name(name: str) -> str:
    """Prefer the trading name and remove common Australian legal suffixes."""
    trading = re.split(r"\b(?:trading\s+as|t/a)\s+", name, flags=re.I)[-1]
    trading = re.sub(r"\b(?:pty\.?\s*)?(?:ltd\.?|limited)\s*$", "", trading.strip(), flags=re.I)
    return " ".join(trading.strip(" ,").split())


def state_code(value: str) -> str:
    """Accept abbreviated, dotted and full state names."""
    key = value.replace(".", "").strip().lower()
    return STATES.get(key, key.upper())


def industry_label(value: str) -> str:
    """Preserve an unfamiliar sector for manual review."""
    for label, (_, pattern) in INDUSTRIES.items():
        if re.search(pattern, value, re.I):
            return label
    return value.strip()


def division(industry: str) -> str | None:
    """Return the indicative ANZSIC division for a canonical industry."""
    return INDUSTRIES.get(industry, (None, ""))[0]


_AMOUNT = re.compile(r"(?:a?\$\s*)?(\d[\d,]*(?:\.\d+)?)\s*(million|thousand|[mk])?\b", re.I)


def parse_price(value: str) -> float | None:
    """Use the midpoint of explicit ranges. Exclude unspecified stock adjustments."""
    if re.search(r"p\.?o\.?a|on application|not disclosed", value, re.I):
        return None
    # Ignore reference numbers and years that precede an advertised dollar value.
    start = value.find("$")
    match = _AMOUNT.search(value, max(0, start))
    if not match:
        return None

    def amount(number: str, unit: str | None) -> float:
        """Expand a price suffix to whole dollars."""
        scale = {"k": 1e3, "t": 1e3, "m": 1e6}.get((unit or "").lower()[:1], 1)
        return float(number.replace(",", "")) * scale

    tail = value[match.end():]
    separator = re.match(r"\s*(?:[-–—]|to)\s*", tail, re.I)
    if separator and (upper := _AMOUNT.match(tail, separator.end())):
        unit = match[2] or (upper[2] if "," not in match[1] and float(match[1]) < 1000 else None)
        return (amount(match[1], unit) + amount(upper[1], upper[2])) / 2
    prefix = value[:match.start()].strip()
    sign = -1 if prefix.endswith(("-", "(", "-A", "(A")) else 1
    return sign * amount(*match.groups())


def succession_signals(text: str, age: int | None = None) -> str | None:
    """Return evidence labels for review, without imputing a sale intention."""
    patterns = {
        "retirement": r"\bretir(?:e\w*|ing)\b",
        "health reasons": r"health reasons",
        "owner relocating": r"owner (?:is )?relocat",
        "succession": r"\bsuccession\b",
        "long tenure": r"after (?:[2-9]\d|twenty)\+? years",
        "no family successor": r"no family successor",
    }
    flags = [label for label, pattern in patterns.items() if re.search(pattern, text, re.I)]
    if age == 60:
        flags.append("owner 60+")
    elif age and age > 60:
        flags.append("owner over 60")
    return " | ".join(flags) or None
