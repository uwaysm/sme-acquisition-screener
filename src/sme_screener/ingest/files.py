"""Map vendor columns to a single schema before matching records."""

import re
from dataclasses import fields
from pathlib import Path
from typing import Any

import pandas as pd
import yaml

from ..models import Target
from ..normalise import (
    clean_name, division, industry_label, parse_price, state_code, succession_signals,
)

COLUMNS = {field.name for field in fields(Target)}


def read_mapping(path: Path) -> dict[str, str]:
    """Read a YAML mapping from original heading to Target field."""
    mapping = yaml.safe_load(path.read_text(encoding="utf-8"))
    if not isinstance(mapping, dict) or not all(
        isinstance(key, str) and isinstance(value, str) and value in COLUMNS
        for key, value in mapping.items()
    ):
        raise ValueError("Expected a mapping from input headings to Target fields")
    return mapping


def _normalise_directory_fields(data: dict[str, Any]) -> None:
    if "state" in data:
        data["state"] = state_code(data["state"])
    if "postcode" in data:
        data["postcode"] = data["postcode"].zfill(4)
    if "abn" in data:
        abn = data["abn"].upper()
        data["abn"] = abn if abn.startswith("SYN-") else re.sub(r"[\s-]", "", abn)
        if not re.fullmatch(r"(?:SYN-)?\d{11}", data["abn"]):
            raise ValueError("ABN must have 11 digits or a synthetic SYN- identifier")
    if "industry" in data:
        data["industry"] = industry_label(data["industry"])
        data.setdefault("anzsic_division", division(data["industry"]))


def _parse_numbers(data: dict[str, Any]) -> None:
    for key in ("employees", "est_owner_age", "years_operating"):
        if key in data:
            number = float(data[key].replace(",", ""))
            if not number.is_integer() or number < 0:
                raise ValueError(f"Invalid {key}")
            data[key] = int(number)
    for key, limit in (("lat", 90), ("lon", 180)):
        if key in data:
            data[key] = float(data[key])
            if not -limit <= data[key] <= limit:
                raise ValueError(f"Invalid {key}")
    for key in ("revenue_aud", "ebitda_aud", "asking_price_aud"):
        if key in data:
            data[key] = parse_price(data[key])
    for key in ("ebitda_margin", "recurring_revenue_share"):
        if key in data:
            value = data[key]
            data[key] = float(value.rstrip("%")) / (100 if value.endswith("%") else 1)
    if not 0 <= data.get("recurring_revenue_share", 0) <= 1:
        raise ValueError("recurring_revenue_share must be a fraction or percentage")
    if ("ebitda_margin" not in data and data.get("revenue_aud")
            and data.get("ebitda_aud") is not None):
        data["ebitda_margin"] = data["ebitda_aud"] / data["revenue_aud"]


def to_target(row: dict[str, str], source: str, row_number: int) -> Target:
    """Coerce nonempty values, preserving unknowns instead of assuming zero."""
    missing = {"", "n/a", "unknown", "not disclosed", "nan", "null"}
    data: dict[str, Any] = {}
    for key, raw in row.items():
        if key in COLUMNS and raw.strip().casefold() not in missing:
            # Reverse the spreadsheet formula guard on a previously exported text field.
            text = raw.strip()
            data[key] = text[1:] if text.startswith(("'=", "'+", "'-", "'@")) else text
    data.setdefault("source", source)
    data.setdefault("id", f"{source}-{row_number}")
    data["business_name"] = clean_name(data.get("business_name", ""))
    if not data["business_name"]:
        raise ValueError("Missing business_name")
    _normalise_directory_fields(data)
    _parse_numbers(data)
    data.setdefault("succession_signals", succession_signals(
        data.get("description", ""), data.get("est_owner_age")
    ))
    return Target(**data)


def load_targets(path: Path, mapping: dict[str, str] | None = None) -> list[Target]:
    """Read a file or all CSV/XLSX files in a directory, in stable order."""
    paths = sorted(path.iterdir()) if path.is_dir() else [path]
    targets = []
    for file in paths:
        if file.suffix.lower() not in {".csv", ".xlsx"} or file.name.startswith("~$"):
            continue
        reader = pd.read_csv if file.suffix.lower() == ".csv" else pd.read_excel
        frame = reader(file, dtype=str, keep_default_na=False).rename(columns=mapping or {})
        if not frame.columns.is_unique or "business_name" not in frame:
            raise ValueError(f"{file}: check mapping for duplicate fields or missing business_name")
        for index, row in enumerate(frame.to_dict("records"), start=2):
            try:
                targets.append(to_target(row, file.stem, index))
            except ValueError as exc:
                raise ValueError(f"{file}, row {index}: {exc}") from exc
    if not targets:
        raise ValueError(f"No CSV or XLSX records in {path}")
    return targets
