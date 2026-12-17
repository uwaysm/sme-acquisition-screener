"""Bounded, fail-closed HTML fetching. Parsing never needs network access."""

import logging
import time
from hashlib import sha256
from pathlib import Path
from urllib.parse import urljoin
from urllib.robotparser import RobotFileParser

import requests

USER_AGENT = "sme-acquisition-screener/0.1 (+https://github.com/uwaysm/sme-acquisition-screener)"
logger = logging.getLogger(__name__)


class PoliteScraper:
    """Recheck robots before each page, including cache hits. No implicit redirects."""

    def __init__(self, max_pages: int = 2, delay: float = 3, timeout: float = 15,
                 cache: Path | None = None) -> None:
        if max_pages < 1 or delay < 3 or timeout <= 0:
            raise ValueError("Use positive page and timeout limits and a delay of at least 3s")
        self.max_pages = max_pages
        self.delay = delay
        self.timeout = timeout
        self.cache = cache
        self._pages = 0
        self._last: float | None = None

    def _request(self, url: str) -> requests.Response:
        if self._last is not None:
            time.sleep(max(0, self._last + self.delay - time.monotonic()))
        self._last = time.monotonic()
        response = requests.get(url, headers={"User-Agent": USER_AGENT},
                                timeout=self.timeout, allow_redirects=False)
        if 300 <= response.status_code < 400:
            raise requests.HTTPError(f"Redirect refused for {url}")
        return response

    def _allowed(self, url: str) -> bool:
        robots_url = urljoin(url, "/robots.txt")
        try:
            response = self._request(robots_url)
            if response.status_code == 404:
                return True
            response.raise_for_status()
            rules = RobotFileParser(robots_url)
            rules.parse(response.text.splitlines())
            self.delay = max(self.delay, rules.crawl_delay(USER_AGENT) or 0)
            return rules.can_fetch(USER_AGENT, url)
        except requests.RequestException as exc:
            logger.warning("Could not verify robots.txt at %s (%s)", robots_url, exc)
            return False

    def fetch(self, url: str) -> str:
        """Fetch an allowed page, counting attempted pages against the cap."""
        if self._pages >= self.max_pages:
            raise ValueError("Maximum page count reached")
        self._pages += 1
        if not self._allowed(url):
            logger.warning("Refused by robots.txt policy: %s", url)
            raise PermissionError(f"robots.txt did not permit {url}")
        path = None
        if self.cache:
            self.cache.mkdir(parents=True, exist_ok=True)
            path = self.cache / (sha256(url.encode()).hexdigest() + ".html")
            if path and path.exists():
                return path.read_text(encoding="utf-8")
        response = self._request(url)
        response.raise_for_status()
        if path:
            path.write_text(response.text, encoding="utf-8")
        return response.text
