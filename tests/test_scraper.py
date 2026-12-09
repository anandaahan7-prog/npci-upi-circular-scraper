import copy
import json
from pathlib import Path

import mongomock
import pytest

from npci_scraper.browser import ScrapeError
from npci_scraper.config import Settings
from npci_scraper.database import CircularStore
from npci_scraper.scraper import run_once

FIXTURE = json.loads((Path(__file__).parent / "fixtures" / "upi_2026_files.json").read_text(encoding="utf-8"))
FAKE_PDF = b"%PDF-1.7 pretend this is a circular"


class FakeBrowser:
    def __init__(self, files_by_year, page_size=4):
        self.files_by_year = files_by_year
        self.page_size = page_size
        self.downloads = []
        self.broken_urls = set()

    def fetch_listing(self, year, page_num):
        files = self.files_by_year.get(year, [])
        start = (page_num - 1) * self.page_size
        return {"status": 200, "data": {
            "pageNum": page_num, "size": self.page_size, "totalCount": len(files),
            "files": files[start:start + self.page_size],
        }}

    def download(self, url):
        if url in self.broken_urls:
            raise ScrapeError("HTTP 503")
        self.downloads.append(url)
        return FAKE_PDF


@pytest.fixture
def settings(tmp_path):
    return Settings(download_dir=tmp_path / "downloads", pause_seconds=0)


@pytest.fixture
def store():
    return CircularStore(mongomock.MongoClient()["npci"]["circulars"])


def test_first_run_saves_everything_and_downloads_pdfs(settings, store):
    browser = FakeBrowser({2026: FIXTURE})

    summary = run_once(settings, browser, store, years=[2026, 2025])

    assert summary.seen == 10
    assert len(summary.new) == 10
    assert store.collection.count_documents({}) == 10
    assert summary.downloaded == 8

    doc = store.get(4484)
    assert doc["circular_number"] == "OC 242"
    assert doc["financial_year"] == "FY 26-27"
    assert doc["revision"] == 1
    assert Path(doc["local_file"]).read_bytes() == FAKE_PDF
    assert "UPI" in doc["local_file"] and "FY_26-27" in doc["local_file"]


def test_second_run_changes_nothing(settings, store):
    browser = FakeBrowser({2026: FIXTURE})
    run_once(settings, browser, store, years=[2026])
    browser.downloads.clear()

    summary = run_once(settings, browser, store, years=[2026])

    assert summary.new == [] and summary.changed == []
    assert summary.unchanged == 10
    assert browser.downloads == []
    assert store.collection.count_documents({}) == 10


def test_new_circular_is_picked_up(settings, store):
    browser = FakeBrowser({2026: FIXTURE})
    run_once(settings, browser, store, years=[2026])

    brand_new = {"id": 5000, "fileName": "UPI | OC 243 | FY 26-27 | Something new",
                 "isDownloadable": True, "yearLabel": "FY 26-27", "media": {"url": "/uploads/new.pdf"}}
    browser.files_by_year[2026] = [brand_new] + FIXTURE

    summary = run_once(settings, browser, store, years=[2026])

    assert summary.new == ["OC 243 - Something new"]
    assert store.collection.count_documents({}) == 11


def test_edited_circular_is_updated_with_history(settings, store):
    browser = FakeBrowser({2026: FIXTURE})
    run_once(settings, browser, store, years=[2026])

    edited = copy.deepcopy(FIXTURE)
    edited[0]["media"]["url"] = "/uploads/UPI_OC_242_corrected.pdf"
    browser.files_by_year[2026] = edited

    summary = run_once(settings, browser, store, years=[2026])

    assert len(summary.changed) == 1
    doc = store.get(4484)
    assert doc["revision"] == 2
    assert doc["pdf_url"].endswith("UPI_OC_242_corrected.pdf")
    assert doc["history"][0]["pdf_url"].endswith("1842428cd7.pdf")
    assert store.collection.count_documents({}) == 10


def test_failed_download_is_retried_next_run(settings, store):
    browser = FakeBrowser({2026: FIXTURE})
    pdf = "https://www.npci.org.in" + FIXTURE[0]["media"]["url"]
    browser.broken_urls.add(pdf)

    first = run_once(settings, browser, store, years=[2026])
    assert first.download_failures == 1
    assert store.get(4484)["download_error"] == "HTTP 503"
    assert "local_file" not in store.get(4484)

    browser.broken_urls.clear()
    second = run_once(settings, browser, store, years=[2026])

    assert second.downloaded == 1
    assert store.get(4484)["download_error"] is None
    assert Path(store.get(4484)["local_file"]).exists()


def test_deleted_local_pdf_is_downloaded_again(settings, store):
    browser = FakeBrowser({2026: FIXTURE})
    run_once(settings, browser, store, years=[2026])
    Path(store.get(4484)["local_file"]).unlink()

    summary = run_once(settings, browser, store, years=[2026])

    assert summary.downloaded == 1
    assert Path(store.get(4484)["local_file"]).exists()


def test_downloads_can_be_switched_off(tmp_path, store):
    settings = Settings(download_dir=tmp_path / "downloads", download_pdfs=False, pause_seconds=0)
    browser = FakeBrowser({2026: FIXTURE})

    summary = run_once(settings, browser, store, years=[2026])

    assert summary.downloaded == 0 and browser.downloads == []
    assert store.collection.count_documents({}) == 10
