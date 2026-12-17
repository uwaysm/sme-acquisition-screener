"""Exercise the public interfaces against the same sample portfolio."""

import json
from io import BytesIO
from unittest.mock import patch
from pathlib import Path

import pandas as pd
from bs4 import BeautifulSoup
from openpyxl import load_workbook
from streamlit.testing.v1 import AppTest
from typer.testing import CliRunner

from sme_screener.cli import app
from sme_screener.criteria import load_criteria
from sme_screener.export import csv_bytes, excel_bytes
from sme_screener.ingest.scrapers.bsale import parse_page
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
    assert book["Score breakdown"].max_row == 1 + 5 * len(load_criteria(PERTH).rules)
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
    assert [m.value for m in page.metric] == ["325", "141", "25", "12"]
    assert len(page.dataframe[0].value) == 141
    assert "Thesis" in [expander.label for expander in page.expander]
    charts = [json.loads(plot.proto.spec) for plot in page.get("plotly_chart")]
    assert [chart["data"][-1]["type"] for chart in charts] == [
        "bar", "scattergeo", "bar", "histogram"
    ]
    assert charts[1]["layout"]["geo"]["visible"] is False
    page.selectbox(key="target_id").select("SYN-123").run()
    assert not page.exception
    assert "91.78 / 100" in page.markdown[0].value
    assert "Download Excel" in [d.label for d in page.get("download_button")]
    page.slider(key="minimum").set_value(80).run()
    assert not page.exception
    assert len(page.dataframe[0].value) == 12
    assert page.dataframe[0].value.Score.ge(80).all()
    page.multiselect(key="states").select("VIC").run()
    assert not page.exception
    assert "No matching targets" in page.info[0].value


def test_dashboard_chart_labels_and_selection() -> None:
    page = AppTest.from_file(Path("app/streamlit_app.py").resolve(), default_timeout=10).run()
    page.selectbox(key="target_id").select("SYN-123").run()
    assert not page.exception
    contributions, locations, industries, scores = [
        json.loads(plot.proto.spec) for plot in page.get("plotly_chart")
    ]
    for chart in (contributions, industries, scores):
        assert chart["layout"]["yaxis"]["automargin"]
    assert scores["layout"]["xaxis"]["automargin"]
    assert scores["layout"]["xaxis"]["title"]["text"] == "Score"
    assert scores["layout"]["yaxis"]["title"]["text"] == "Targets"

    bars = contributions["data"][-1]
    assert contributions["layout"]["yaxis"]["autorange"] == "reversed"
    assert bars["y"][:5] == ["State", "Location", "Industry", "Revenue", "EBITDA"]
    assert bars["text"][4] == "16.2 / 20"
    html = "".join(element.proto.body for element in page.get("html"))
    reasons = BeautifulSoup(html, "html.parser").select(".fit-reasons li")
    assert len(reasons) == len(bars["y"])
    for reason, label in zip(reasons, bars["y"]):
        assert reason.get_text()[1:].startswith(label)
    assert reasons[0].span.text == "✓"
    assert reasons[4].span.text == "△"

    others, selected = locations["data"][-2:]
    assert len(others["text"]) == len(page.dataframe[0].value) - 1
    assert len(set(others["marker"]["color"])) == 3
    assert selected["marker"]["line"]["width"] > others["marker"]["line"]["width"]
    assert selected["text"] == [page.dataframe[0].value.iloc[1].Business]
    assert selected["customdata"] == [[91.78, "A", "Malaga"]]


def test_scrape_then_screen_with_and_without_sample(tmp_path: Path) -> None:
    fixture = Path("tests/fixtures/bsale_wa_sample.html").read_text(encoding="utf-8")
    snapshot = tmp_path / "bsale_wa.csv"
    with patch("sme_screener.cli.scrape_bsale", return_value=parse_page(fixture)):
        result = runner.invoke(app, ["scrape", "bsale", "--out", str(snapshot)])
    assert result.exit_code == 0, result.output

    inputs = ["--input", str(snapshot)]
    output = tmp_path / "shortlist.csv"
    result = runner.invoke(app, ["screen", *inputs, "--out", str(output)])
    assert result.exit_code == 0, result.output
    listings = pd.read_csv(output)
    assert len(listings) == 8
    assert listings.score_ebitda_aud.eq(0.4).all()
    assert listings.data_completeness.lt(1).all()

    inputs.extend(["--input", "data/sample"])
    result = runner.invoke(app, ["screen", *inputs, "--top", "200", "--out", str(output)])
    assert result.exit_code == 0, result.output
    combined = pd.read_csv(output)
    assert len(combined) == 149
    assert combined.source.eq("bsale").sum() == 8
    result = runner.invoke(app, ["explain", listings.id[0], *inputs])
    assert result.exit_code == 0, result.output
    assert "unknown" in result.output
