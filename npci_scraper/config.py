import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()

BASE_URL = "https://www.npci.org.in"


@dataclass(frozen=True)
class Settings:
    product: str = "upi"

    mongo_uri: str = "mongodb://localhost:27017"
    mongo_db: str = "npci"
    mongo_collection: str = "circulars"

    download_dir: Path = Path("downloads")
    download_pdfs: bool = True

    interval_minutes: int = 60

    headless: bool = True

    page_size: int = 50

    pause_seconds: float = 2.0

    @property
    def listing_page_url(self) -> str:
        return f"{BASE_URL}/circulars/{self.product}"


def _env_bool(name: str, default: bool) -> bool:
    raw = os.getenv(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


def load_settings() -> Settings:
    defaults = Settings()
    return Settings(
        product=os.getenv("NPCI_PRODUCT", defaults.product).strip().lower(),
        mongo_uri=os.getenv("MONGO_URI", defaults.mongo_uri),
        mongo_db=os.getenv("MONGO_DB", defaults.mongo_db),
        mongo_collection=os.getenv("MONGO_COLLECTION", defaults.mongo_collection),
        download_dir=Path(os.getenv("DOWNLOAD_DIR", str(defaults.download_dir))),
        download_pdfs=_env_bool("DOWNLOAD_PDFS", defaults.download_pdfs),
        interval_minutes=int(os.getenv("INTERVAL_MINUTES", defaults.interval_minutes)),
        headless=_env_bool("HEADLESS", defaults.headless),
        page_size=int(os.getenv("PAGE_SIZE", defaults.page_size)),
        pause_seconds=float(os.getenv("PAUSE_SECONDS", defaults.pause_seconds)),
    )
