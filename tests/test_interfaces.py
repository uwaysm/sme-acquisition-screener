"""Exercise the public interfaces against the same sample portfolio."""

from io import BytesIO
from pathlib import Path

import pandas as pd
from openpyxl import load_workbook
from streamlit.testing.v1 import AppTest
from typer.testing import CliRunner

from sme_screener.cli import app
from sme_screener.criteria import load_criteria
from sme_screener.export import csv_bytes, excel_bytes
from sme_screener.models import Target
from sme_screener.scoring import score_targets

PERTH = Path("criteria/example_perth_services.yaml")
runner = CliRunner()


def test_screen_and_explain(tmp_path: Path) -> None:
    path = tmp_path / "ranked.xlsx"
    result = runner.invoke(app, ["screen", "--criteria", str(PERTH), "--input", "data/sample",
                                 "--top", "5", "--out", str(path)])
    assert result.exit_code == 0, result.output
    data = pd.read_csv(path.with_suffix(".csv"))
    assert data.shape[0] == 5
    assert data.score.is_monotonic_decreasing
    assert data.id[0] in result.output
    book = load_workbook(path)
    assert book.sheetnames == ["Shortlist", "Criteria", "Score breakdown"]
    sheet = book["Shortlist"]
    assert sheet.freeze_panes == "A2"
    assert sheet.auto_filter.ref == sheet.dimensions
    assert sheet["A1"].font.bold and "A$" in sheet["I2"].number_format
    assert sheet["B2"].value == data.business_name[0]
    assert book["Score breakdown"].max_row == 36
    assert book["Criteria"]["A2"].value == "Perth & WA essential services"
    explanation = runner.invoke(app, ["explain", data.id[0]])
    assert explanation.exit_code == 0
    assert "Points" in explanation.output and "EBITDA" in explanation.output


def test_dedupe(tmp_path: Path) -> None:
    path = tmp_path / "unique.csv"
    result = runner.invoke(app, ["dedupe", "--out", str(path)])
    assert result.exit_code == 0
    assert len(pd.read_csv(path)) == 300
    assert len(pd.read_csv(tmp_path / "unique_merges.csv")) == 25


def test_empty_and_untrusted_text() -> None:
    thesis = load_criteria(PERTH)
    empty = score_targets([], thesis)
    assert load_workbook(BytesIO(excel_bytes(empty, thesis)))["Shortlist"].max_row == 1
    frame = score_targets([Target("A", "=1+2", "vendor", state="WA")], thesis)
    assert "'=1+2" in csv_bytes(frame).decode()
    assert load_workbook(BytesIO(excel_bytes(frame, thesis)))["Shortlist"]["B2"].data_type == "s"


def test_dashboard_run_and_filter() -> None:
    page = AppTest.from_file(Path("app/streamlit_app.py").resolve(), default_timeout=10).run()
    assert not page.exception
    assert page.button(key="run").label == "Run screen"
    page.button(key="run").click().run()
    assert not page.exception
    assert [m.value for m in page.metric] == ["325", "141", "25", "43"]
    assert len(page.dataframe[0].value) == 141
    assert len(page.get("plotly_chart")) == 3
    assert "Download Excel" in [d.label for d in page.get("download_button")]
    page.slider(key="minimum").set_value(100).run()
    assert not page.exception
    assert page.dataframe[0].value.Score.eq(100).all()
    page.multiselect(key="states").select("VIC").run()
    assert not page.exception
    assert "No matching targets" in page.info[0].value
