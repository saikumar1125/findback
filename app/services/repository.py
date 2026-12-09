"""SQLite storage for items, photos, claims and notifications.

Each record is stored as validated JSON plus a few indexed columns used for
filtering, so candidate searches stay cheap (no full-table Python scans).
"""

from __future__ import annotations

import sqlite3
import threading
from contextlib import contextmanager
from typing import Iterator

from app.models import Claim, Item, ItemKind, ItemStatus, Notification

_SCHEMA = """
CREATE TABLE IF NOT EXISTS items (
    id TEXT PRIMARY KEY,
    kind TEXT NOT NULL,
    status TEXT NOT NULL,
    category TEXT NOT NULL,
    created_at TEXT NOT NULL,
    data TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_items_lookup ON items(kind, status, category);
CREATE TABLE IF NOT EXISTS images (
    item_id TEXT PRIMARY KEY,
    mime TEXT NOT NULL,
    body BLOB NOT NULL
);
CREATE TABLE IF NOT EXISTS claims (
    id TEXT PRIMARY KEY,
    lost_item_id TEXT NOT NULL,
    found_item_id TEXT NOT NULL,
    data TEXT NOT NULL,
    UNIQUE(lost_item_id, found_item_id)
);
CREATE TABLE IF NOT EXISTS notifications (
    id TEXT PRIMARY KEY,
    item_id TEXT NOT NULL,
    created_at TEXT NOT NULL,
    data TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_notifications_item ON notifications(item_id);
"""


class Repository:
    """Thread-safe SQLite repository (one shared connection, guarded by a lock)."""

    def __init__(self, path: str) -> None:
        self._conn = sqlite3.connect(path, check_same_thread=False)
        self._lock = threading.Lock()
        with self._tx() as cur:
            cur.executescript(_SCHEMA)

    @contextmanager
    def _tx(self) -> Iterator[sqlite3.Cursor]:
        with self._lock:
            cur = self._conn.cursor()
            try:
                yield cur
                self._conn.commit()
            except Exception:
                self._conn.rollback()
                raise
            finally:
                cur.close()

    # ---- items -------------------------------------------------------------
    def save_item(self, item: Item) -> None:
        with self._tx() as cur:
            cur.execute(
                "INSERT OR REPLACE INTO items VALUES (?, ?, ?, ?, ?, ?)",
                (
                    item.id,
                    item.kind.value,
                    item.status.value,
                    item.profile.category,
                    item.created_at.isoformat(),
                    item.model_dump_json(),
                ),
            )

    def get_item(self, item_id: str) -> Item | None:
        with self._tx() as cur:
            row = cur.execute("SELECT data FROM items WHERE id = ?", (item_id,)).fetchone()
        return Item.model_validate_json(row[0]) if row else None

    def candidates(self, kind: ItemKind, category: str, limit: int = 200) -> list[Item]:
        """Open items of the given kind in the same category (or 'other')."""
        with self._tx() as cur:
            rows = cur.execute(
                "SELECT data FROM items WHERE kind = ? AND status = ? "
                "AND (category = ? OR category = 'other' OR ? = 'other') "
                "ORDER BY created_at DESC LIMIT ?",
                (kind.value, ItemStatus.OPEN.value, category, category, limit),
            ).fetchall()
        return [Item.model_validate_json(r[0]) for r in rows]

    def recent(self, kind: ItemKind, limit: int = 12) -> list[Item]:
        with self._tx() as cur:
            rows = cur.execute(
                "SELECT data FROM items WHERE kind = ? AND status = ? "
                "ORDER BY created_at DESC LIMIT ?",
                (kind.value, ItemStatus.OPEN.value, limit),
            ).fetchall()
        return [Item.model_validate_json(r[0]) for r in rows]

    def count_open(self, kind: ItemKind) -> int:
        with self._tx() as cur:
            return cur.execute(
                "SELECT COUNT(*) FROM items WHERE kind = ? AND status = ?",
                (kind.value, ItemStatus.OPEN.value),
            ).fetchone()[0]

    def all_items(self, limit: int = 300) -> list[Item]:
        """Newest reports first, any kind or status (used for the public history log)."""
        with self._tx() as cur:
            rows = cur.execute(
                "SELECT data FROM items ORDER BY created_at DESC LIMIT ?", (limit,)
            ).fetchall()
        return [Item.model_validate_json(r[0]) for r in rows]

    def stats(self) -> dict[str, int]:
        """Totals for the history page: reports per kind and items handed back."""
        with self._tx() as cur:
            rows = cur.execute("SELECT kind, status, COUNT(*) FROM items GROUP BY kind, status").fetchall()
        out = {"lost": 0, "found": 0, "returned": 0}
        for kind, status, n in rows:
            out[kind] += n
            if kind == ItemKind.FOUND.value and status == ItemStatus.RETURNED.value:
                out["returned"] += n
        return out

    # ---- images ------------------------------------------------------------
    def save_image(self, item_id: str, mime: str, body: bytes) -> None:
        with self._tx() as cur:
            cur.execute("INSERT OR REPLACE INTO images VALUES (?, ?, ?)", (item_id, mime, body))

    def get_image(self, item_id: str) -> tuple[str, bytes] | None:
        with self._tx() as cur:
            row = cur.execute(
                "SELECT mime, body FROM images WHERE item_id = ?", (item_id,)
            ).fetchone()
        return (row[0], bytes(row[1])) if row else None

    # ---- claims ------------------------------------------------------------
    def save_claim(self, claim: Claim) -> None:
        with self._tx() as cur:
            cur.execute(
                "INSERT OR REPLACE INTO claims VALUES (?, ?, ?, ?)",
                (claim.id, claim.lost_item_id, claim.found_item_id, claim.model_dump_json()),
            )

    def get_claim(self, claim_id: str) -> Claim | None:
        with self._tx() as cur:
            row = cur.execute("SELECT data FROM claims WHERE id = ?", (claim_id,)).fetchone()
        return Claim.model_validate_json(row[0]) if row else None

    def find_claim(self, lost_item_id: str, found_item_id: str) -> Claim | None:
        with self._tx() as cur:
            row = cur.execute(
                "SELECT data FROM claims WHERE lost_item_id = ? AND found_item_id = ?",
                (lost_item_id, found_item_id),
            ).fetchone()
        return Claim.model_validate_json(row[0]) if row else None

    # ---- notifications -----------------------------------------------------
    def add_notification(self, note: Notification) -> None:
        with self._tx() as cur:
            cur.execute(
                "INSERT INTO notifications VALUES (?, ?, ?, ?)",
                (note.id, note.item_id, note.created_at.isoformat(), note.model_dump_json()),
            )

    def notifications_for(self, item_id: str) -> list[Notification]:
        with self._tx() as cur:
            rows = cur.execute(
                "SELECT data FROM notifications WHERE item_id = ? ORDER BY created_at DESC",
                (item_id,),
            ).fetchall()
        return [Notification.model_validate_json(r[0]) for r in rows]
