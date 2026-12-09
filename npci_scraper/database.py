import logging
from datetime import datetime, timezone
from enum import Enum
from typing import Optional

from pymongo import ASCENDING, DESCENDING, MongoClient
from pymongo.collection import Collection

from .config import Settings
from .parser import Circular

log = logging.getLogger(__name__)


class Change(str, Enum):
    NEW = "new"
    CHANGED = "changed"
    UNCHANGED = "unchanged"


def _now() -> datetime:
    return datetime.now(timezone.utc)


class CircularStore:
    def __init__(self, collection: Collection):
        self.collection = collection
        self.ensure_indexes()

    @classmethod
    def connect(cls, settings: Settings) -> "CircularStore":
        client = MongoClient(settings.mongo_uri, serverSelectionTimeoutMS=5000, tz_aware=True)
        client.admin.command("ping")
        log.info("Connected to MongoDB: %s.%s", settings.mongo_db, settings.mongo_collection)
        return cls(client[settings.mongo_db][settings.mongo_collection])

    def ensure_indexes(self) -> None:
        self.collection.create_index([("npci_id", ASCENDING)], unique=True, name="npci_id_unique")
        self.collection.create_index([("product", ASCENDING), ("listing_year", DESCENDING)], name="product_year")
        self.collection.create_index([("circular_number", ASCENDING)], name="circular_number")
        self.collection.create_index([("first_seen_at", DESCENDING)], name="first_seen_at")

    def classify(self, circular: Circular) -> Change:
        existing = self.collection.find_one({"npci_id": circular.npci_id}, {"fingerprint": 1})
        if existing is None:
            return Change.NEW
        if existing.get("fingerprint") != circular.fingerprint:
            return Change.CHANGED
        return Change.UNCHANGED

    def get(self, npci_id: int) -> Optional[dict]:
        return self.collection.find_one({"npci_id": npci_id})

    def save(self, circular: Circular, change: Change, file_info: Optional[dict] = None) -> None:
        now = _now()
        fields = circular.to_document()
        if file_info:
            fields.update(file_info)

        if change is Change.NEW:
            self.collection.update_one(
                {"npci_id": circular.npci_id},
                {
                    "$set": {**fields, "last_seen_at": now, "last_changed_at": now},
                    "$setOnInsert": {"first_seen_at": now, "revision": 1},
                },
                upsert=True,
            )

        elif change is Change.CHANGED:
            previous = self.collection.find_one(
                {"npci_id": circular.npci_id},
                {"raw_title": 1, "pdf_url": 1, "fingerprint": 1, "local_file": 1},
            ) or {}
            previous.pop("_id", None)
            previous["replaced_at"] = now

            self.collection.update_one(
                {"npci_id": circular.npci_id},
                {
                    "$set": {**fields, "last_seen_at": now, "last_changed_at": now},
                    "$inc": {"revision": 1},
                    "$push": {"history": previous},
                },
            )

        else:
            self.collection.update_one(
                {"npci_id": circular.npci_id},
                {"$set": {**fields, "last_seen_at": now}},
            )

    def record_download_error(self, npci_id: int, message: str) -> None:
        self.collection.update_one(
            {"npci_id": npci_id},
            {"$set": {"download_error": message, "download_error_at": _now()}},
        )
