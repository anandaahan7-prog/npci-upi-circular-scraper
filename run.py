import argparse
import logging
import sys
import time
from datetime import datetime, timedelta

from npci_scraper.browser import NpciBrowser, ScrapeError
from npci_scraper.config import Settings, load_settings
from npci_scraper.database import CircularStore
from npci_scraper.scraper import all_available_years, run_once

log = logging.getLogger("npci_scraper")


def setup_logging(verbose: bool) -> None:
    logging.basicConfig(
        level=logging.DEBUG if verbose else logging.INFO,
        format="%(asctime)s | %(levelname)-7s | %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )
    for noisy in ("pymongo", "asyncio"):
        logging.getLogger(noisy).setLevel(logging.WARNING)


def check_once(settings: Settings, store: CircularStore, all_years: bool) -> bool:
    try:
        with NpciBrowser(settings) as browser:
            years = all_available_years(browser) if all_years else None
            summary = run_once(settings, browser, store, years=years)
        log.info("Done: %s", summary.describe())
        return True
    except ScrapeError as exc:
        log.error("This run failed: %s", exc)
    except Exception:
        log.exception("This run crashed unexpectedly")
    return False


def watch_forever(settings: Settings, store: CircularStore, all_years: bool) -> None:
    interval = timedelta(minutes=settings.interval_minutes)
    log.info("Watching %s every %s minutes. Press Ctrl+C to stop.", settings.listing_page_url, settings.interval_minutes)

    first_run = True
    while True:
        started = datetime.now()
        check_once(settings, store, all_years=all_years and first_run)
        first_run = False

        next_run = started + interval
        log.info("Next check at %s", next_run.strftime("%H:%M:%S"))
        while datetime.now() < next_run:
            time.sleep(min(30, max(0.0, (next_run - datetime.now()).total_seconds())))


def main() -> int:
    parser = argparse.ArgumentParser(description="Collect NPCI circulars into MongoDB.")
    parser.add_argument("--once", action="store_true", help="check once and exit instead of every hour")
    parser.add_argument("--all-years", action="store_true", help="fetch every year on the site, not just recent ones")
    parser.add_argument("-v", "--verbose", action="store_true", help="show debug logging")
    args = parser.parse_args()

    setup_logging(args.verbose)
    settings = load_settings()

    try:
        store = CircularStore.connect(settings)
    except Exception as exc:
        log.error("Couldn't reach MongoDB at %s (%s). Is it running?", settings.mongo_uri, exc)
        return 1

    if args.once:
        return 0 if check_once(settings, store, args.all_years) else 1

    try:
        watch_forever(settings, store, args.all_years)
    except KeyboardInterrupt:
        log.info("Stopped. Bye!")
    return 0


if __name__ == "__main__":
    sys.exit(main())
