"""Shared exports for command line and in-memory dashboard downloads."""

from io import BytesIO
from pathlib import Path

import pandas as pd
from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from .criteria import LABELS, Criteria
from .scoring import breakdown, requirement

AUD = '"A$"#,##0;[Red]("A$"#,##0)'


def _safe(value: object) -> object:
    """Keep externally supplied text from becoming spreadsheet formulas."""
    if isinstance(value, str) and value.lstrip().startswith(("=", "+", "-", "@")):
        return "'" + value
    return None if pd.isna(value) else value


def csv_bytes(frame: pd.DataFrame) -> bytes:
    """Encode a spreadsheet-safe CSV with a UTF-8 byte order mark."""
    return frame.map(_safe).to_csv(index=False, lineterminator="\n").encode("utf-8-sig")


def _sheet(book: Workbook, name: str, frame: pd.DataFrame) -> None:
    sheet = book.create_sheet(name)
    sheet.append(list(frame.columns))
    for values in frame.itertuples(index=False, name=None):
        sheet.append([_safe(value) for value in values])
    sheet.freeze_panes = "A2"
    sheet.auto_filter.ref = sheet.dimensions
    sheet.sheet_view.showGridLines = False
    sheet.row_dimensions[1].height = 25
    for index, key in enumerate(frame.columns, 1):
        col = get_column_letter(index)
        header = sheet.cell(1, index)
        header.font = Font(color="FFFFFF", bold=True)
        header.fill = PatternFill("solid", fgColor="102D46")
        header.alignment = Alignment(vertical="center")
        width = max([len(key), *(len(str(value)) for value in frame[key])])
        sheet.column_dimensions[col].width = min(75, max(15, width + 4))
        fmt = "General"
        if key.endswith("_aud"):
            fmt = AUD
        elif key in {"ebitda_margin", "recurring_revenue_share", "data_completeness",
                     "weight", "fit", "missing_credit"}:
            fmt = "0.0%"
        elif key in {"points", "score"}:
            fmt = "0.00"
        for cell in sheet[col][1:]:
            cell.number_format = fmt
            if cell.row % 2 == 0:
                cell.fill = PatternFill("solid", fgColor="EFF7F6")
            if key == "tier" and cell.value == "A":
                cell.font = Font(bold=True, color="00766B")


def excel_bytes(frame: pd.DataFrame, thesis: Criteria) -> bytes:
    """Write a readable shortlist, thesis settings and per-target points ledger."""
    book = Workbook()
    book.remove(book.active)
    first = ["rank", "business_name", "score", "tier", "data_completeness", "industry",
             "suburb", "state", "revenue_aud", "ebitda_aud", "ebitda_margin"]
    rest = [key for key in frame if key not in first and not key.startswith(("score_", "reason_"))]
    _sheet(book, "Shortlist", frame[first + rest])
    weights = thesis.weights
    settings = pd.DataFrame([
        {"thesis": thesis.name, "criterion": LABELS[rule.field], "target": requirement(rule),
         "hard": rule.hard, "raw_weight": rule.weight, "weight": weights[rule.field],
         "missing_credit": thesis.missing_credit} for rule in thesis.rules
    ])
    _sheet(book, "Criteria", settings)
    details = []
    for _, row in frame.iterrows():
        for entry in breakdown(row, thesis).to_dict("records"):
            details.append({"id": row["id"], "business_name": row["business_name"], **entry})
    _sheet(book, "Score breakdown", pd.DataFrame(details, columns=[
        "id", "business_name", "criterion", "weight", "fit", "points", "reason"
    ]))
    stream = BytesIO()
    book.save(stream)
    return stream.getvalue()


def write_shortlist(frame: pd.DataFrame, thesis: Criteria, path: Path) -> None:
    """Always create paired files with the same stem."""
    if path.suffix.lower() not in {".csv", ".xlsx"}:
        raise ValueError("--out must end in .xlsx or .csv")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.with_suffix(".xlsx").write_bytes(excel_bytes(frame, thesis))
    path.with_suffix(".csv").write_bytes(csv_bytes(frame))
