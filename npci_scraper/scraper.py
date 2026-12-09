import hashlib
import logging
import re
import time
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from typing import Iterable, Optional

from .browser import ScrapeError, save_pdf
from .config import Settings
from .database import Change, CircularStore
from .parser import Circular, parse_available_years, parse_listing

log = logging.getLogger(__name__)

MAX_PAGES_PER_YEAR = 40


@dataclass
class RunSummary:
    years_checked: list[int] = field(default_factory=list)
    seen: int = 0
    new: list[str] = field(default_factory=list)
    changed: list[str] = field(default_factory=list)
    unchanged: int = 0
    downloaded: int = 0
    download_failures: int = 0
    seconds: float = 0.0

    def describe(self) -> str:
        parts = [
            f"checked {self.seen} circulars across {self.years_checked}",
            f"{len(self.new)} new",
            f"{len(self.changed)} updated",
            f"{self.unchanged} unchanged",
            f"{self.downloaded} PDFs downloaded",
        ]
        if self.download_failures:
            parts.append(f"{self.download_failures} downloads failed (will retry next run)")
        return ", ".join(parts) + f" in {self.seconds:.1f}s"


def years_to_check(today: Optional[date] = None) -> list[int]:
    today = today or date.today()
    return [today.year, today.year - 1]


def collect_year(browser, settings: Settings, year: int) -> list[Circular]:
    circulars: list[Circular] = []
    for page_num in range(1, MAX_PAGES_PER_YEAR + 1):
        payload = browser.fetch_listing(year=year, page_num=page_num)
        page, total = parse_listing(payload, settings.product, year)
        circulars.extend(page)
        log.debug("Year %s page %s: %s items (total %s)", year, page_num, len(page), total)
        if not page or len(circulars) >= total:
            break
    return circulars


def pdf_filename(circular: Circular) -> str:
    original = Path(circular.pdf_url or "").name or "circular.pdf"
    safe = re.sub(r"[^A-Za-z0-9._-]+", "_", original)[:120]
    if not safe.lower().endswith(".pdf"):
        safe += ".pdf"
    return f"{circular.npci_id}_{safe}"


def pdf_folder(settings: Settings, circular: Circular) -> Path:
    year_part = (circular.financial_year or str(circular.listing_year)).replace(" ", "_")
    return settings.download_dir / circular.product / year_part


def needs_download(settings: Settings, circular: Circular, change: Change, stored: Optional[dict]) -> bool:
    if not settings.download_pdfs or not circular.has_document:
        return False
    if change is not Change.UNCHANGED:
        return True
    if not stored or not stored.get("local_file"):
        return True
    if stored.get("downloaded_from") != circular.pdf_url:
        return True
    return not Path(stored["local_file"]).exists()


def download_pdf(browser, settings: Settings, circular: Circular) -> dict:
    content = browser.download(circular.pdf_url)
    path = save_pdf(content, pdf_folder(settings, circular), pdf_filename(circular))
    return {
        "local_file": str(path),
        "downloaded_from": circular.pdf_url,
        "file_size_bytes": len(content),
        "file_sha256": hashlib.sha256(content).hexdigest(),
        "download_error": None,
    }


def run_once(settings: Settings, browser, store: CircularStore, years: Optional[Iterable[int]] = None) -> RunSummary:
    started = time.monotonic()
    summary = RunSummary()

    if years is None:
        years = years_to_check()
    summary.years_checked = list(years)

    circulars: dict[int, Circular] = {}
    for year in summary.years_checked:
        for circular in collect_year(browser, settings, year):
            circulars.setdefault(circular.npci_id, circular)
    summary.seen = len(circulars)
    log.info("The site lists %s circulars for %s", summary.seen, summary.years_checked)

    for circular in circulars.values():
        change = store.classify(circular)
        stored = store.get(circular.npci_id) if change is Change.UNCHANGED else None

        file_info = None
        download_error = None
        if needs_download(settings, circular, change, stored):
            try:
                file_info = download_pdf(browser, settings, circular)
                summary.downloaded += 1
            except (ScrapeError, OSError) as exc:
                download_error = str(exc)
                summary.download_failures += 1
                log.warning("Couldn't download the PDF for %s: %s", circular.circular_number or circular.npci_id, exc)

        store.save(circular, change, file_info)
        if download_error:
            store.record_download_error(circular.npci_id, download_error)

        label = f"{circular.circular_number or '#' + str(circular.npci_id)} - {circular.title}"
        if change is Change.NEW:
            summary.new.append(label)
            log.info("NEW      %s", label)
        elif change is Change.CHANGED:
            summary.changed.append(label)
            log.info("UPDATED  %s", label)
        else:
            summary.unchanged += 1

    summary.seconds = time.monotonic() - started
    return summary


def all_available_years(browser) -> list[int]:
    years = parse_available_years(browser.fetch_page_config())
    if not years:
        raise ScrapeError("Couldn't find the list of years on the circulars page")
    return years
