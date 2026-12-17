"""Bounded, fail-closed HTML fetching. Parsing never needs network access."""

import logging
import time
from hashlib import sha256
from pathlib import Path
from urllib.parse import urljoin, urlsplit
from urllib.robotparser import RobotFileParser

import requests

USER_AGENT = "sme-acquisition-screener/0.1 (+https://github.com/uwaysm/sme-acquisition-screener)"
logger = logging.getLogger(__name__)


MAX_REDIRECTS = 3
BSALE_HOSTS = {"bsale.com.au", "www.bsale.com.au"}


def _redirect(url: str, response: requests.Response, hops: int) -> str | None:
    """Allow only explicit redirects within the original scheme, site and port."""
    if not 300 <= response.status_code < 400:
        return None
    location = response.headers.get("Location", "").strip()
    if (response.status_code not in {301, 302, 303, 307, 308}
            or not location or hops >= MAX_REDIRECTS):
        raise requests.HTTPError(f"Invalid or excessive redirects at {url}")
    try:
        target = urljoin(url, location)
        origin, destination = urlsplit(url), urlsplit(target)
        hosts = BSALE_HOSTS if origin.hostname in BSALE_HOSTS else {origin.hostname}
        if (destination.scheme != origin.scheme or destination.hostname not in hosts
                or destination.port != origin.port or destination.username is not None):
            raise requests.HTTPError(f"Off-site redirect refused at {url}")
    except ValueError as exc:
        raise requests.HTTPError(f"Malformed redirect at {url}") from exc
    return target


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
        return requests.get(url, headers={"User-Agent": USER_AGENT},
                            timeout=self.timeout, allow_redirects=False)

    def _allowed(self, url: str) -> bool:
        robots_url = urljoin(url, "/robots.txt")
        try:
            for hops in range(MAX_REDIRECTS + 1):
                response = self._request(robots_url)
                target = _redirect(robots_url, response, hops)
                if target is None:
                    break
                robots_url = target
            if response.status_code == 404:
                return True
            if not 200 <= response.status_code < 300:
                raise requests.HTTPError(f"Robots status {response.status_code}")
            rules = RobotFileParser(robots_url)
            rules.parse(response.text.splitlines())
            self.delay = max(self.delay, rules.crawl_delay(USER_AGENT) or 0)
            return rules.can_fetch(USER_AGENT, url)
        except (requests.RequestException, ValueError) as exc:
            logger.warning("Could not verify robots.txt at %s (%s)", robots_url, exc)
            return False

    def _checked_cache_path(self, url: str) -> Path | None:
        if not self._allowed(url):
            logger.warning("Refused by robots.txt policy: %s", url)
            raise PermissionError(f"robots.txt did not permit {url}")
        if not self.cache:
            return None
        self.cache.mkdir(parents=True, exist_ok=True)
        return self.cache / (sha256(url.encode()).hexdigest() + ".html")

    def fetch(self, url: str) -> str:
        """Count attempted pages and check each redirect before fetching or reading cache."""
        if self._pages >= self.max_pages:
            raise ValueError("Maximum page count reached")
        self._pages += 1
        for hops in range(MAX_REDIRECTS + 1):
            path = self._checked_cache_path(url)
            if path and path.exists():
                return path.read_text(encoding="utf-8")
            response = self._request(url)
            target = _redirect(url, response, hops)
            if target is None:
                response.raise_for_status()
                # Cache only the final URL so redirects never bypass a policy check.
                if path:
                    path.write_text(response.text, encoding="utf-8")
                return response.text
            url = target
        raise requests.HTTPError("Maximum redirects exceeded")
