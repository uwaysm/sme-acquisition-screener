"""Saved HTML and fake HTTP responses only."""

from datetime import date
from pathlib import Path
from unittest.mock import Mock, patch

import pytest
import requests

from sme_screener.ingest.scrapers.base import USER_AGENT, PoliteScraper
from sme_screener.ingest.scrapers.bsale import parse_page, scrape

HTML = (Path(__file__).parent / "fixtures/bsale_wa_sample.html").read_text(encoding="utf-8")
URL = "https://bsale.com.au/businesses-for-sale/wa"


def response(body: str, status: int = 200) -> requests.Response:
    result = requests.Response()
    result.status_code = status
    result._content = body.encode()
    result.encoding = "utf-8"
    return result


def test_fixture() -> None:
    rows = parse_page(HTML)
    assert len(rows) == 8
    assert all(t.state == "WA" and t.source == "bsale" for t in rows)
    assert all(t.revenue_aud is None and t.ebitda_aud is None for t in rows)
    assert [t.asking_price_aud for t in rows] == [
        1360000, 3400000, 98000, None, 1600000, 400000, None, 550000
    ]
    assert rows[0].suburb == "Perth Region"
    assert rows[1].source_url.endswith("carnarvon-wa-692636")
    assert rows[1].seller == "Private Seller"
    assert "Coral Coast" in rows[1].description
    assert rows[2].years_operating == date.today().year - 2012
    assert rows[2].industry == "Childcare"
    assert rows[4].sub_industry == "Building and Construction / Engineering Manufacturer"
    assert rows[7].industry == "Accounting"
    assert "@" not in HTML and all(tag not in HTML for tag in ("<script", "<style", "<img"))


def test_sparse_listing() -> None:
    row, = parse_page("""<div class="listing"><h3><a href="/listing/test-12">
        Retiring owner</a></h3><ul class="listReset"><li>Turnover: $2M</li></ul></div>
        <div class="listing"></div>""")
    assert row.succession_signals == "retirement"
    assert row.revenue_aud == 2000000
    assert row.asking_price_aud is None
    assert row.source_url == "https://bsale.com.au/listing/test-12"


@pytest.mark.parametrize("robots", [
    response("User-agent: *\nDisallow: /businesses-for-sale/"),
    response("", 403), response("", 500), response("", 302), requests.Timeout(),
])
def test_robots_refusal(robots: requests.Response | Exception, caplog: pytest.LogCaptureFixture) -> None:
    with patch("requests.get", side_effect=[robots]) as get:
        with pytest.raises(PermissionError):
            PoliteScraper().fetch(URL)
    assert get.call_count == 1
    assert get.call_args.args == ("https://bsale.com.au/robots.txt",)
    assert get.call_args.kwargs["headers"]["User-Agent"] == USER_AGENT
    assert "Refused" in caplog.text


def test_rate_limit_cache_and_cap(tmp_path: Path) -> None:
    rules = response("User-agent: *\nAllow: /\nCrawl-delay: 5")
    client = PoliteScraper(cache=tmp_path)
    with (patch("requests.get", side_effect=[rules, response(HTML), rules]) as get,
          patch("time.monotonic", return_value=10), patch("time.sleep") as sleep):
        assert client.fetch(URL) == client.fetch(URL) == HTML
        with pytest.raises(ValueError, match="Maximum"):
            client.fetch(URL)
        assert sleep.call_count == 2
        sleep.assert_called_with(5)
        assert get.call_count == 3
        assert get.call_args.kwargs["timeout"] > 0
        assert not get.call_args.kwargs["allow_redirects"]


def test_pagination_stops_on_repeated_results() -> None:
    client = Mock(max_pages=6)
    client.fetch.return_value = HTML
    assert len(scrape("wa", client)) == 8
    assert client.fetch.call_count == 2
    client.fetch.assert_called_with(URL + "/page-2")


def test_snapshot_round_trip(tmp_path: Path) -> None:
    from dataclasses import asdict

    import pandas as pd

    from sme_screener.export import csv_bytes
    from sme_screener.ingest.files import load_targets

    rows = parse_page(HTML)
    path = tmp_path / "snapshot.csv"
    path.write_bytes(csv_bytes(pd.DataFrame(map(asdict, rows))))
    assert load_targets(path) == rows
