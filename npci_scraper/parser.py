import hashlib
import re
from dataclasses import asdict, dataclass
from typing import Optional
from urllib.parse import urljoin

from .config import BASE_URL

_OC_NUMBER = re.compile(r"(?<![A-Za-z])OC[\s\-_.]*(?:No\.?\s*)?(\d+(?:[\s-]?[A-Z])?)(?![0-9A-Za-z])")

_FINANCIAL_YEAR = re.compile(r"FY\s*(\d{2,4})\s*[-–—]\s*(\d{2,4})", re.IGNORECASE)

_LEADING_FY = re.compile(r"^FY\s*\d{2,4}\s*[-–—]\s*\d{2,4}[\s_:\-–—|]*", re.IGNORECASE)

_SEPARATORS = " _:-–—|"


@dataclass
class Circular:
    npci_id: int
    product: str
    raw_title: str
    title: str
    circular_number: Optional[str]
    financial_year: Optional[str]
    listing_year: int
    pdf_url: Optional[str]
    has_document: bool

    @property
    def fingerprint(self) -> str:
        source = f"{self.raw_title}\n{self.pdf_url or ''}"
        return hashlib.sha256(source.encode("utf-8")).hexdigest()[:16]

    def to_document(self) -> dict:
        doc = asdict(self)
        doc["fingerprint"] = self.fingerprint
        return doc


def find_circular_number(text: str) -> Optional[str]:
    match = _OC_NUMBER.search(text)
    if not match:
        return None
    return "OC " + re.sub(r"[\s-]", "", match.group(1))


def normalise_financial_year(text: Optional[str]) -> Optional[str]:
    if not text:
        return None
    match = _FINANCIAL_YEAR.search(text)
    if not match:
        return None
    start, end = match.groups()
    return f"FY {start[-2:]}-{end[-2:]}"


def extract_title(raw_title: str, product: str) -> str:
    text = " ".join(raw_title.split())

    if "|" in text:
        kept = []
        for part in (p.strip() for p in text.split("|")):
            is_noise = (
                not part
                or part.upper() == product.upper()
                or _OC_NUMBER.fullmatch(part)
                or _FINANCIAL_YEAR.fullmatch(part)
            )
            if not is_noise:
                kept.append(part)
        if kept:
            kept[0] = _LEADING_FY.sub("", kept[0]) or kept[0]
            return " | ".join(kept)

    match = _OC_NUMBER.search(text)
    if match:
        rest = text[match.end():].strip(_SEPARATORS)
        rest = _LEADING_FY.sub("", rest) or rest
        if rest:
            return rest

    return text


def parse_circular(item: dict, product: str, listing_year: int) -> Circular:
    raw_title = (item.get("fileName") or "").strip()

    media = item.get("media") or {}
    relative_url = media.get("url")
    pdf_url = urljoin(BASE_URL, relative_url) if relative_url else None

    return Circular(
        npci_id=int(item["id"]),
        product=product.upper(),
        raw_title=raw_title,
        title=extract_title(raw_title, product),
        circular_number=find_circular_number(raw_title),
        financial_year=normalise_financial_year(item.get("yearLabel"))
        or normalise_financial_year(raw_title),
        listing_year=listing_year,
        pdf_url=pdf_url,
        has_document=bool(pdf_url and item.get("isDownloadable", True)),
    )


def parse_listing(payload: dict, product: str, listing_year: int) -> tuple[list[Circular], int]:
    data = payload.get("data") or {}
    items = data.get("files") or []
    total = int(data.get("totalCount") or 0)
    circulars = [parse_circular(item, product, listing_year) for item in items if item.get("id") is not None]
    return circulars, total


def parse_available_years(payload: dict) -> list[int]:
    pages = payload.get("data") or []
    if not pages:
        return []
    for tab in pages[0].get("tabDetails") or []:
        if tab.get("tabKey") is None:
            years = [int(y["year"]) for y in tab.get("years") or [] if str(y.get("year", "")).isdigit()]
            return sorted(years, reverse=True)
    return []
