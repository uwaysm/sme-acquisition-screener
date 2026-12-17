"""Capture two stills of the running Streamlit sample with Playwright."""

import argparse
import re
from pathlib import Path

from playwright.sync_api import Page, expect, sync_playwright

IMAGES = Path(__file__).resolve().parents[1] / "docs/img"


def _wait_for_charts(page: Page) -> None:
    charts = page.get_by_test_id("stPlotlyChart")
    expect(charts).to_have_count(4, timeout=30_000)
    for index in (0, 2, 3):
        # The first criterion can be an unweighted filter with a zero-width bar.
        charts.nth(index).locator(".barlayer path:visible").first.wait_for()
    charts.nth(1).locator(".scattergeo path.point").first.wait_for()
    page.evaluate("document.fonts.ready")


def capture(page: Page, url: str) -> None:
    """Run the default screen and capture the shortlist and second-ranked target."""
    IMAGES.mkdir(parents=True, exist_ok=True)
    page.goto(url, wait_until="domcontentloaded")
    main = page.locator('section.main, [data-testid="stMain"]').first
    main.get_by_role("button", name="Run screen", exact=True).click()
    main.get_by_test_id("stDataFrame").wait_for()
    _wait_for_charts(page)
    page.mouse.move(0, 0)
    main.evaluate("element => element.scrollTop = 0")
    page.screenshot(path=IMAGES / "dashboard.png", animations="disabled")

    detail = main.locator(".st-key-detail")
    score = detail.get_by_text(re.compile(r"^\d+\.\d+ / 100$")).first
    previous = score.inner_text()
    detail.get_by_role("combobox").click()
    page.get_by_role("option").nth(1).click()
    expect(score).not_to_have_text(previous, timeout=30_000)
    _wait_for_charts(page)
    page.mouse.move(0, 0)
    # The document itself stays fixed while Streamlit scrolls its main section.
    main.evaluate("""element => {
        const top = element.querySelector('.st-key-detail').getBoundingClientRect().top;
        element.scrollBy({top: top - 65, behavior: 'instant'});
    }""")
    page.screenshot(path=IMAGES / "breakdown.png", animations="disabled")


def main() -> None:
    """Open a 1600 by 1000 Chromium viewport at the supplied Streamlit URL."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("url", nargs="?", help="Running app URL")
    parser.add_argument("--url", dest="app_url", help="Running app URL (alternative to positional URL)")
    args = parser.parse_args()
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        try:
            page = browser.new_page(viewport={"width": 1600, "height": 1000})
            capture(page, args.app_url or args.url or "http://localhost:8501")
        finally:
            browser.close()


if __name__ == "__main__":
    main()
