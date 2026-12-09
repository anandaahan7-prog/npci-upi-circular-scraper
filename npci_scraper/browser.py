import logging
import time
from pathlib import Path
from typing import Optional

from playwright.sync_api import Error as PlaywrightError
from playwright.sync_api import sync_playwright

from .config import BASE_URL, Settings

log = logging.getLogger(__name__)


class ScrapeError(RuntimeError):
    pass


class NpciBrowser:
    def __init__(self, settings: Settings):
        self.settings = settings
        self._playwright = None
        self._browser = None
        self._context = None
        self._page = None
        self._last_request_at: Optional[float] = None

    def __enter__(self) -> "NpciBrowser":
        log.info("Opening Chromium (headless=%s)", self.settings.headless)
        self._playwright = sync_playwright().start()
        self._browser = self._playwright.chromium.launch(headless=self.settings.headless, args=["--disable-dev-shm-usage"])
        self._context = self._browser.new_context(locale="en-IN")
        self._page = self._context.new_page()

        url = self.settings.listing_page_url
        log.info("Loading %s", url)
        try:
            response = self._page.goto(url, wait_until="domcontentloaded", timeout=60_000)
        except PlaywrightError as exc:
            self.__exit__(None, None, None)
            raise ScrapeError(f"Could not open {url}: {exc}") from exc

        if response is None or not response.ok:
            status = response.status if response else "no response"
            self.__exit__(None, None, None)
            raise ScrapeError(
                f"The circulars page answered with {status}. "
                "NPCI may be blocking automated browsers right now."
            )
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        for closer in (self._context, self._browser):
            try:
                if closer:
                    closer.close()
            except PlaywrightError:
                pass
        if self._playwright:
            self._playwright.stop()
        self._playwright = self._browser = self._context = self._page = None

    def fetch_listing(self, year: int, page_num: int) -> dict:
        product = self.settings.product
        url = (
            f"{BASE_URL}/api/circulars/{product}"
            f"?pageNum={page_num}&year={year}&sort=desc&size={self.settings.page_size}&locale=en"
        )
        return self._get_json(url)

    def fetch_page_config(self) -> dict:
        url = f"{BASE_URL}/api/circulars-and-notifications-page/{self.settings.product}?locale=en"
        return self._get_json(url)

    def download(self, url: str) -> bytes:
        response = self._get(url)
        body = response.body()
        if not body.startswith(b"%PDF"):
            raise ScrapeError(f"Expected a PDF from {url}, got something else")
        return body

    def _get_json(self, url: str) -> dict:
        response = self._get(url, accept="application/json")
        try:
            return response.json()
        except Exception as exc:
            raise ScrapeError(f"{url} did not return JSON") from exc

    def _get(self, url: str, accept: str = "*/*"):
        if self._context is None:
            raise ScrapeError("The browser is not open. Use NpciBrowser as a `with` block.")

        self._wait_politely()
        log.debug("GET %s", url)
        try:
            response = self._context.request.get(
                url,
                headers={"Accept": accept, "Referer": self.settings.listing_page_url},
                timeout=60_000,
            )
        except PlaywrightError as exc:
            raise ScrapeError(f"Request to {url} failed: {exc}") from exc

        if not response.ok:
            raise ScrapeError(f"{url} answered with HTTP {response.status}")
        return response

    def _wait_politely(self) -> None:
        if self._last_request_at is not None:
            elapsed = time.monotonic() - self._last_request_at
            remaining = self.settings.pause_seconds - elapsed
            if remaining > 0:
                time.sleep(remaining)
        self._last_request_at = time.monotonic()


def save_pdf(content: bytes, folder: Path, filename: str) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / filename
    tmp = path.with_suffix(path.suffix + ".part")
    tmp.write_bytes(content)
    tmp.replace(path)
    return path
