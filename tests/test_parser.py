import pytest

from npci_scraper.parser import (
    extract_title,
    find_circular_number,
    normalise_financial_year,
    parse_available_years,
    parse_circular,
)


@pytest.mark.parametrize(
    "raw, number, title",
    [
        ("UPI | OC 242 | FY 26-27 | Revision of dispute routing logic",
         "OC 242", "Revision of dispute routing logic"),
        (" UPI | OC No. 161A | FY 2026-27 | Addition of New Countries",
         "OC 161A", "Addition of New Countries"),
        ("UPI OC-229A_ ISD GSTIN (Input Service Distributor) Option in UPI URCS Back-office system",
         "OC 229A", "ISD GSTIN (Input Service Distributor) Option in UPI URCS Back-office system"),
        ("RuPay OC 019-A: Operating circular for RuPay Credit Cards linked to UPI- (Amended)",
         "OC 019A", "Operating circular for RuPay Credit Cards linked to UPI- (Amended)"),
        ("UPI | OC No. 227A | FY 2026-27 | Addendum to UPI OC 227 – MyUPI",
         "OC 227A", "Addendum to UPI OC 227 – MyUPI"),
        ("UPI | OC No. 230 A | FY 2025-26 | Addendum to implementation of automated process",
         "OC 230A", "Addendum to implementation of automated process"),
        ("UPI | OC 141 E | FY 26-27 | Please get in touch with your bank",
         "OC 141E", "Please get in touch with your bank"),
        ("UPI | OC No. 233 | FY 2026–27 | Introduction of Limit Management Member Portal",
         "OC 233", "Introduction of Limit Management Member Portal"),
        ("UPI | OC No. 219 | FY 25-26 - Please get in touch with your bank",
         "OC 219", "Please get in touch with your bank"),
        ("UPI | OC No. 100B | FY 2026-27  Addendum to Mandatory Brand Guidelines",
         "OC 100B", "Addendum to Mandatory Brand Guidelines"),
        ("UPI | OC No. 193 C | FY 24-25 – Addendum to OC 193 - compliance to UPI technical specifications",
         "OC 193C", "Addendum to OC 193 - compliance to UPI technical specifications"),
        ("UPI  OC No. 234  FY 2026-27  Safeguarding User Information in UPI",
         "OC 234", "Safeguarding User Information in UPI"),
        ("UPI | OC No. 206 A | FY 2024-25 | Addendum to OC 206 Implementation of Generic Good Faith",
         "OC 206A", "Addendum to OC 206 Implementation of Generic Good Faith"),
        ("Process for refunds", None, "Process for refunds"),
    ],
)
def test_number_and_title(raw, number, title):
    assert find_circular_number(raw) == number
    assert extract_title(raw, "upi") == title


@pytest.mark.parametrize("raw, expected", [
    ("FY 26-27", "FY 26-27"),
    ("FY 2026-27", "FY 26-27"),
    ("FY2025-2026", "FY 25-26"),
    ("FY 2026–27", "FY 26-27"),
    ("no year here", None),
    (None, None),
])
def test_financial_year(raw, expected):
    assert normalise_financial_year(raw) == expected


def test_parse_circular_with_pdf():
    item = {
        "id": 4484,
        "fileName": "UPI | OC 242 | FY 26-27 | UPI Vyapaar Saksham Scheme",
        "isDownloadable": True,
        "yearLabel": "FY 26-27",
        "media": {"url": "/uploads/UPI_OC_242_x.pdf"},
    }
    c = parse_circular(item, "upi", 2026)
    assert c.npci_id == 4484
    assert c.product == "UPI"
    assert c.pdf_url == "https://www.npci.org.in/uploads/UPI_OC_242_x.pdf"
    assert c.has_document is True
    assert c.circular_number == "OC 242"


def test_parse_circular_without_pdf():
    item = {"id": 4070, "fileName": "UPI | OC No. 238 | FY 2026-27 | Please get in touch with your bank",
            "isDownloadable": False, "yearLabel": "FY 26-27", "media": None}
    c = parse_circular(item, "upi", 2026)
    assert c.pdf_url is None
    assert c.has_document is False


def test_fingerprint_changes_when_pdf_changes():
    base = {"id": 1, "fileName": "UPI | OC 1 | FY 26-27 | X", "media": {"url": "/uploads/a.pdf"}}
    edited = {**base, "media": {"url": "/uploads/a_corrected.pdf"}}
    assert parse_circular(base, "upi", 2026).fingerprint != parse_circular(edited, "upi", 2026).fingerprint
    assert parse_circular(base, "upi", 2026).fingerprint == parse_circular(dict(base), "upi", 2026).fingerprint


def test_available_years_reads_main_tab_only():
    payload = {"data": [{"tabDetails": [
        {"tabName": "Circulars", "tabKey": None, "years": [{"year": "2026"}, {"year": "2025"}, {"year": "2022"}]},
        {"tabName": "Consolidated Circulars", "tabKey": "upi-consolidated", "years": [{"year": "2026"}]},
    ]}]}
    assert parse_available_years(payload) == [2026, 2025, 2022]
