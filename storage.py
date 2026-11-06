"""SQLite metadata and managed transparent PNGs for confirmed listings."""

from datetime import datetime, timezone
from contextlib import closing
import json
import os
from pathlib import Path
import sqlite3
from uuid import UUID

from workflow import validate_review


class ListingStorage:
    def __init__(self, root="data"):
        self.root = Path(root).resolve()
        self.images = self.root / "images"
        self.images.mkdir(parents=True, exist_ok=True)
        self.database = self.root / "listings.sqlite3"
        with closing(self._connect()) as db, db:
            db.execute("""CREATE TABLE IF NOT EXISTS listings (
                id TEXT PRIMARY KEY, session_id TEXT NOT NULL,
                status TEXT NOT NULL, category TEXT NOT NULL, colors TEXT NOT NULL,
                front_image_path TEXT NOT NULL, created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL, suggestions TEXT NOT NULL)""")
            # Serialize recovery with saves, including saves in another process.
            db.execute("BEGIN IMMEDIATE")
            managed = {row[0] for row in db.execute("SELECT front_image_path FROM listings")}
            for path in self.images.glob("*.png"):
                if path.name not in managed:
                    path.unlink()

    def _connect(self):
        db = sqlite3.connect(self.database)
        db.execute("PRAGMA synchronous=FULL")
        return db

    def save(self, review, session_id):
        validate_review(review.category, list(review.colors))
        if not isinstance(session_id, str) or not session_id.strip():
            raise ValueError("A session identifier is required.")
        listing_id = str(UUID(review.id))
        if review.image.mode != "RGBA" or review.image.getchannel("A").getextrema() != (0, 255):
            raise ValueError("A transparent garment cutout is required.")
        path = self.images / f"{listing_id}.png"
        db = self._connect()
        written = False
        try:
            db.execute("BEGIN IMMEDIATE")
            existing = db.execute("SELECT session_id FROM listings WHERE id = ?", (listing_id,)).fetchone()
            if existing:
                if existing[0] != session_id:
                    raise ValueError("This capture belongs to another session.")
                return listing_id
            # Exclusive creation prevents overwriting any existing asset.
            with path.open("xb") as output:
                written = True
                review.image.save(output, format="PNG")
                output.flush()
                os.fsync(output.fileno())
            now = datetime.now(timezone.utc).isoformat()
            db.execute("INSERT INTO listings VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)", (
                listing_id, session_id, "confirmed", review.category,
                json.dumps(review.colors), path.name, now, now,
                json.dumps({"category": review.original_category, "colors": review.original_colors}),
            ))
            db.commit()
            return listing_id
        except Exception:
            # Keep the writer lock during cleanup so another save/recovery
            # cannot reuse this filename before we remove the failed asset.
            try:
                if written:
                    path.unlink(missing_ok=True)
            finally:
                db.rollback()
            raise
        finally:
            db.close()

    def list_session(self, session_id):
        with closing(self._connect()) as db:
            db.row_factory = sqlite3.Row
            rows = db.execute("SELECT * FROM listings WHERE session_id = ? ORDER BY created_at, id",
                              (session_id,)).fetchall()
        result = []
        for row in rows:
            item = dict(row)
            item["colors"] = json.loads(item["colors"])
            item["suggestions"] = json.loads(item["suggestions"])
            item["front_image_path"] = str(self.images / item["front_image_path"])
            result.append(item)
        return result
