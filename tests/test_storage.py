import concurrent.futures
from contextlib import closing
from dataclasses import replace
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

from PIL import Image

from sls.inference import predict, sample
from sls.storage import ListingStorage
from sls.workflow import confirm, edit, snap
from sls.workflow import POSITIONS


class StorageTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.storage = ListingStorage(self.temp.name)
        self.review = snap(sample()[0], predict)

    def test_confirmation_survives_restart_and_filters_sessions(self):
        edited = edit(self.review, "top", ["red"])
        identifier = confirm(edited, "first", self.storage)
        confirm(snap(sample()[0], predict), "second", self.storage)
        restarted = ListingStorage(self.temp.name)
        rows = restarted.list_session("first")
        self.assertEqual(len(rows), 1)
        row = rows[0]
        self.assertEqual((row["id"], row["category"], row["colors"]), (identifier, "top", ["red"]))
        self.assertEqual(row["suggestions"], {"category": "t-shirt", "colors": ["blue", "white"]})
        self.assertEqual(row["status"], "confirmed")
        with Image.open(row["front_image_path"]) as image:
            self.assertEqual(image.mode, "RGBA")
            self.assertEqual(image.tobytes(), self.review.image.tobytes())
        self.assertEqual(restarted.list_session("missing"), [])

    def test_concurrent_confirmation_is_idempotent(self):
        with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
            ids = list(pool.map(lambda _: confirm(self.review, "session", self.storage), range(8)))
        self.assertEqual(set(ids), {self.review.id})
        self.assertEqual(len(self.storage.list_session("session")), 1)
        self.assertEqual(len(list(self.storage.images.glob("*.png"))), 1)
        with self.assertRaises(ValueError):
            confirm(self.review, "another", self.storage)

    def test_database_failure_cleans_image_and_allows_retry(self):
        with closing(sqlite3.connect(self.storage.database)) as db, db:
            db.execute("CREATE TRIGGER fail BEFORE INSERT ON listings BEGIN SELECT RAISE(FAIL, 'test failure'); END")
        with self.assertRaises(sqlite3.DatabaseError):
            confirm(self.review, "session", self.storage)
        self.assertEqual(self.storage.list_session("session"), [])
        self.assertEqual(list(self.storage.images.iterdir()), [])
        with closing(sqlite3.connect(self.storage.database)) as db, db:
            db.execute("DROP TRIGGER fail")
        confirm(self.review, "session", self.storage)

    def test_recovery_removes_interrupted_uncommitted_image(self):
        confirm(self.review, "session", self.storage)
        orphan = self.storage.images / "interrupted.png"
        orphan.write_bytes(b"partial PNG")
        restarted = ListingStorage(self.temp.name)
        self.assertFalse(orphan.exists())
        self.assertTrue(Path(restarted.list_session("session")[0]["front_image_path"]).exists())

    def test_image_write_failure_cleans_partial_file(self):
        def fail(output, **kwargs):
            output.write(b"partial")
            raise OSError("disk full")

        with patch.object(self.review.image, "save", side_effect=fail):
            with self.assertRaises(OSError):
                confirm(self.review, "session", self.storage)
        self.assertEqual(list(self.storage.images.iterdir()), [])
        self.assertEqual(self.storage.list_session("session"), [])

    def test_invalid_confirmation_writes_nothing(self):
        for review, session in [(None, "s"), (replace(self.review, category="unknown"), "s"),
                                (replace(self.review, colors=("a", "b", "c")), "s"),
                                (replace(self.review, image=self.review.image.convert("RGB")), "s"),
                                (self.review, "")]:
            with self.assertRaises(ValueError):
                confirm(review, session, self.storage)
        self.assertEqual(list(self.storage.images.iterdir()), [])

    def test_pre_versioning_pending_export_uses_original_session(self):
        identifier = confirm(self.review, "original", self.storage)
        with closing(sqlite3.connect(self.storage.database)) as db, db:
            db.execute("DROP TABLE capture_sessions")
            db.execute("DROP TABLE pending_ground_truth")
            db.execute("""CREATE TABLE pending_ground_truth (id TEXT PRIMARY KEY, folder TEXT,
                          name TEXT, timestamps TEXT, UNIQUE(folder, name))""")
            db.execute("INSERT INTO pending_ground_truth VALUES (?, 'videos', 'old.mp4', '{}')", (identifier,))
            db.execute("UPDATE listings SET created_at='2026-11-01T09:30:00+00:00'")
        upgraded = ListingStorage(self.temp.name)
        self.assertEqual(upgraded.pending_exports(), [("original", "videos", "old.mp4")])
        self.assertRegex(upgraded.session_version("original"), r"^20261101T093000\.000000Z_\d+$")

    def test_three_cutouts_and_raws_are_atomic_and_survive_restart(self):
        photos = {key: self.review.image.copy() for key in POSITIONS}
        raw = {key: image.convert("RGB") for key, image in photos.items()}
        recording = ("dataset1", "one.mov", dict.fromkeys(POSITIONS, 1))
        def save():
            return self.storage.save_item(self.review.id, "session", "top", ["blue"], photos,
                                          recording=recording, raw_photos=raw)
        with patch.object(raw["back"], "save", side_effect=OSError("disk full")):
            with self.assertRaises(OSError):
                save()
        self.assertEqual(list(self.storage.images.glob("*.png")), [])
        self.assertEqual(self.storage.list_session("session"), [])
        self.assertEqual(self.storage.pending_exports(), [])
        with concurrent.futures.ThreadPoolExecutor(max_workers=3) as pool:
            list(pool.map(lambda _: save(), range(3)))
        restarted = ListingStorage(self.temp.name)
        self.assertEqual(len(list(restarted.images.glob("*.png"))), 6)
        self.assertEqual({path.name for path in restarted.images.glob("*.png")},
                         {f"{self.review.id}{kind}-{position}.png"
                          for kind in ("", "-raw") for position in POSITIONS})
        row = restarted.list_session("session")[0]
        self.assertEqual(Path(row["front_image_path"]).name, f"{self.review.id}-front.png")
        for position, path in row["photos"].items():
            with Image.open(path) as image:
                self.assertEqual(image.mode, "RGBA")
                self.assertEqual(image.tobytes(), photos[position].tobytes())
        self.assertEqual(len(restarted.pending_exports()), 1)

    def test_legacy_front_only_without_position_records(self):
        confirm(self.review, "legacy", self.storage)
        # Reproduce historical filenames and metadata before the suffix change.
        (self.storage.images / f"{self.review.id}-front.png").rename(
            self.storage.images / f"{self.review.id}.png")
        with closing(self.storage._connect()) as db, db:
            db.execute("UPDATE listings SET size='98/104', size_values='null', colors='[]'")
            db.execute("DELETE FROM item_photos")
            db.execute("UPDATE listings SET front_image_path=? WHERE id=?",
                       (f"{self.review.id}.png", self.review.id))
        restarted = ListingStorage(self.temp.name)
        row = restarted.list_session("legacy")[0]
        self.assertEqual(row["size"], ["98/104"])
        self.assertEqual(row["colors"], [])
        self.assertEqual(row["patterns"], [])
        self.assertEqual(row["photos"], {"front": row["front_image_path"]})
        self.assertTrue(Path(row["photos"]["front"]).exists())
