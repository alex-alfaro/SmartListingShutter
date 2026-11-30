"""SQLite metadata and position-specific PNGs for confirmed listings."""

from datetime import datetime, timezone
from contextlib import closing
import json
import os
from pathlib import Path
import sqlite3
from uuid import UUID

from sls.workflow import POSITIONS, validate_review
from sls.metadata import validate_metadata, size_array, corrections


class ListingStorage:
    def __init__(self, root=None):
        if root is None:
            root = os.environ.get("SLS_DATA_DIR") or Path(__file__).resolve().parents[1] / "data"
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
            db.execute("""CREATE TABLE IF NOT EXISTS item_numbers (
                number INTEGER PRIMARY KEY AUTOINCREMENT, id TEXT UNIQUE NOT NULL,
                session_id TEXT NOT NULL)""")
            db.execute("""CREATE TABLE IF NOT EXISTS item_photos (
                id TEXT NOT NULL, position TEXT NOT NULL, filename TEXT NOT NULL,
                PRIMARY KEY(id, position))""")
            db.execute("""CREATE TABLE IF NOT EXISTS item_raw_photos (
                id TEXT NOT NULL, position TEXT NOT NULL, filename TEXT NOT NULL,
                PRIMARY KEY(id, position))""")
            columns = {row[1] for row in db.execute("PRAGMA table_info(listings)")}
            for column in ("brand", "size"):
                if column not in columns:
                    db.execute(f"ALTER TABLE listings ADD COLUMN {column} TEXT NOT NULL DEFAULT ''")
            for column, default in (("patterns", "[]"), ("prints", "[]"), ("corrections", "null"), ("size_values", "null")):
                if column not in columns:
                    db.execute(f"ALTER TABLE listings ADD COLUMN {column} TEXT NOT NULL DEFAULT '{default}'")
            db.execute("""CREATE TABLE IF NOT EXISTS choices (
                field TEXT, value TEXT COLLATE NOCASE, PRIMARY KEY(field, value))""")
            db.execute("""CREATE TABLE IF NOT EXISTS capture_sessions (
                number INTEGER PRIMARY KEY, session_id TEXT UNIQUE NOT NULL, started_at TEXT NOT NULL)""")
            # Old listings have confirmation times, but no session-open timestamp.
            db.execute("""INSERT OR IGNORE INTO capture_sessions(session_id, started_at)
                          SELECT session_id, MIN(created_at) FROM listings GROUP BY session_id""")
            old_queue = {row[1] for row in db.execute("PRAGMA table_info(pending_ground_truth)")}
            if old_queue and "session_id" not in old_queue:
                db.execute("ALTER TABLE pending_ground_truth RENAME TO old_pending_ground_truth")
            db.execute("""CREATE TABLE IF NOT EXISTS pending_ground_truth (
                id TEXT PRIMARY KEY, session_id TEXT NOT NULL, folder TEXT, name TEXT, timestamps TEXT,
                UNIQUE(session_id, folder, name))""")
            if old_queue and "session_id" not in old_queue:
                db.execute("""INSERT INTO pending_ground_truth
                              SELECT id, session_id, folder, name, timestamps
                              FROM old_pending_ground_truth JOIN listings USING(id)""")
                db.execute("DROP TABLE old_pending_ground_truth")
            managed = {row[0] for row in db.execute("SELECT front_image_path FROM listings")}
            managed.update(row[0] for row in db.execute("SELECT filename FROM item_photos"))
            managed.update(row[0] for row in db.execute("SELECT filename FROM item_raw_photos"))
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
        return self._save_images(listing_id, session_id, review.category, review.colors,
                                 {"front": review.image}, {"category": review.original_category,
                                                          "colors": review.original_colors})

    def reserve(self, listing_id, session_id):
        """Allocate once per draft UUID, including repeated opens and save retries."""
        listing_id = str(UUID(listing_id))
        with closing(self._connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            db.execute("INSERT OR IGNORE INTO capture_sessions(session_id, started_at) VALUES (?, ?)",
                       (session_id, datetime.now(timezone.utc).isoformat()))
            db.execute("""INSERT INTO item_numbers(id,session_id) SELECT ?,?
                          WHERE NOT EXISTS (SELECT 1 FROM item_numbers WHERE id=?)""",
                       (listing_id, session_id, listing_id))
            row = db.execute("SELECT number FROM item_numbers WHERE id=? AND session_id=?",
                             (listing_id, session_id)).fetchone()
            if row is None:
                raise ValueError("Item belongs to another session.")
            return row[0]

    def session_version(self, session_id):
        with closing(self._connect()) as db:
            number, start = db.execute("SELECT number, started_at FROM capture_sessions WHERE session_id=?",
                                       (session_id,)).fetchone()
        timestamp = datetime.fromisoformat(start).astimezone(timezone.utc).strftime("%Y%m%dT%H%M%S.%fZ")
        return f"{timestamp}_{number}"

    def save_item(self, listing_id, session_id, category, colors, photos, brand="", size="", recording=None,
                  *, raw_photos=None, patterns=None, prints=None, suggestions=None):
        if set(photos) != set(POSITIONS):
            raise ValueError("Capture every position before confirming.")
        final = validate_metadata(category, colors, brand, size,
                                  [] if patterns is None else patterns, [] if prints is None else prints)
        if recording and raw_photos is None:
            raise ValueError("Replay captures require raw photos for ground-truth export.")
        for photo in photos.values():
            if photo.mode != "RGBA" or len(set(photo.getchannel("A").getextrema())) != 2:
                raise ValueError("A nonuniform RGBA garment cutout is required for every position.")
        if raw_photos is not None:
            if not recording or set(raw_photos) != set(POSITIONS):
                raise ValueError("Raw photos require a complete replay capture.")
            if any(raw_photos[key].mode != "RGB" or raw_photos[key].size != photos[key].size for key in POSITIONS):
                raise ValueError("Raw photos must match cutout dimensions.")
        listing_id = str(UUID(listing_id))
        self.reserve(listing_id, session_id)
        return self._save_images(listing_id, session_id, final["category"], final["colors"], photos,
                                 suggestions or {}, final["brand"], final["size"], recording, raw_photos,
                                 final["patterns"], final["prints"])

    def _save_images(self, listing_id, session_id, category, colors, photos, suggestions, brand="", size="", recording=None,
                     raw_photos=None, patterns=None, prints=None):
        db = self._connect()
        written = []
        try:
            db.execute("BEGIN IMMEDIATE")
            existing = db.execute("SELECT session_id FROM listings WHERE id = ?", (listing_id,)).fetchone()
            if existing:
                if existing[0] != session_id:
                    raise ValueError("This capture belongs to another session.")
                return listing_id
            # Exclusive creation prevents overwriting any existing asset.
            assets = [(position, photo, "item_photos", "") for position, photo in photos.items()]
            assets.extend((position, photo, "item_raw_photos", "-raw")
                          for position, photo in (raw_photos or {}).items())
            for position, photo, table, kind in assets:
                suffix = f"-{position}"
                path = self.images / f"{listing_id}{kind}{suffix}.png"
                with path.open("xb") as output:
                    written.append(path)
                    photo.save(output, format="PNG")
                    output.flush()
                    os.fsync(output.fileno())
                db.execute(f"INSERT INTO {table} VALUES (?,?,?)",
                           (listing_id, position, path.name))
            now = datetime.now(timezone.utc).isoformat()
            db.execute("""INSERT INTO listings (id, session_id, status, category, colors,
                       front_image_path, created_at, updated_at, suggestions, brand, size)
                       VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""", (
                listing_id, session_id, "confirmed", category,
                json.dumps(colors), f"{listing_id}-front.png", now, now,
                json.dumps(suggestions), brand, ", ".join(size) if isinstance(size, list) else size,
            ))
            final = dict(category=category, colors=list(colors), brand=brand, size=size_array(size),
                         patterns=patterns or [], prints=prints or [])
            correction = corrections(final, suggestions["fields"]) if "fields" in suggestions else None
            db.execute("UPDATE listings SET size_values=?, patterns=?, prints=?, corrections=? WHERE id=?",
                       (json.dumps(final["size"]), json.dumps(final["patterns"]), json.dumps(final["prints"]),
                        json.dumps(correction), listing_id))
            choices = [("brand", brand)] + [("size", value) for value in final["size"]] + [("color", color) for color in colors]
            db.executemany("INSERT OR IGNORE INTO choices VALUES (?, ?)",
                           [(field, value) for field, value in choices if value])
            if recording:
                folder, name, timestamps = recording
                db.execute("INSERT OR REPLACE INTO pending_ground_truth VALUES (?, ?, ?, ?, ?)",
                           (listing_id, session_id, folder, name, json.dumps(timestamps)))
            db.commit()
            return listing_id
        except Exception:
            # Keep the writer lock during cleanup so another save/recovery
            # cannot reuse this filename before we remove the failed asset.
            try:
                for path in written:
                    path.unlink(missing_ok=True)
            finally:
                db.rollback()
            raise
        finally:
            db.close()

    def pending_exports(self):
        with closing(self._connect()) as db:
            return list(db.execute("SELECT session_id, folder, name FROM pending_ground_truth"))

    def publish_ground_truth(self, session_id, folder, name):
        from sls.ground_truth import export_recording

        # Serialize publication with newer confirmations for the same recording.
        # Keep the job on disk until the manifest has been atomically replaced.
        with closing(self._connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("""SELECT id, timestamps, category, colors, brand, size, size_values, patterns, prints
                                FROM pending_ground_truth JOIN listings USING(id)
                                WHERE pending_ground_truth.session_id=? AND folder=? AND name=?""",
                             (session_id, folder, name)).fetchone()
            if row:
                listing_id, times, shape, colors, brand, size, size_values, patterns, prints = row
                photos = {pos: self.images / filename for pos, filename in db.execute(
                    "SELECT position, filename FROM item_photos WHERE id=?", (listing_id,))}
                raw = {pos: self.images / filename for pos, filename in db.execute(
                    "SELECT position, filename FROM item_raw_photos WHERE id=?", (listing_id,))}
                # Jobs saved before cutout persistence reference the original item photos.
                if raw:
                    photos = raw
                export_recording(self.root, folder, name, photos, json.loads(times),
                                 dict(shape=shape, colors=json.loads(colors), brand=brand,
                                      size=json.loads(size_values) or size_array(size),
                                      patterns=json.loads(patterns), prints=json.loads(prints)),
                                 self.session_version(session_id))
                db.execute("DELETE FROM pending_ground_truth WHERE id=?", (listing_id,))

    def choices(self):
        with closing(self._connect()) as db:
            return list(db.execute("SELECT field, value FROM choices ORDER BY value"))

    def list_session(self, session_id):
        with closing(self._connect()) as db:
            db.row_factory = sqlite3.Row
            rows = db.execute("SELECT l.*, n.number FROM listings l LEFT JOIN item_numbers n USING(id) WHERE l.session_id = ? ORDER BY created_at DESC, id DESC",
                              (session_id,)).fetchall()
            photos = {}
            for record in db.execute("""SELECT p.* FROM item_photos p JOIN listings l USING(id)
                                        WHERE l.session_id=?""", (session_id,)):
                photos.setdefault(record["id"], {})[record["position"]] = str(self.images / record["filename"])
        result = []
        for row in rows:
            item = dict(row)
            item["colors"] = json.loads(item["colors"])
            item["suggestions"] = json.loads(item["suggestions"])
            item["size"] = json.loads(item.pop("size_values")) or size_array(item["size"])
            for field in ("patterns", "prints", "corrections"):
                item[field] = json.loads(item[field])
            item["front_image_path"] = str(self.images / item["front_image_path"])
            item["photos"] = photos.get(item["id"], {"front": item["front_image_path"]})
            result.append(item)
        return result
