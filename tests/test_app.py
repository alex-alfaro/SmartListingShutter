import asyncio
import base64
from io import BytesIO
from types import SimpleNamespace

from PIL import Image
import os
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

from app import create_app
from inference import Prediction, predict, sample
from storage import ListingStorage
from workflow import snap


class ConfirmationUITests(unittest.TestCase):
    def test_confirmation_uses_current_fields_and_failure_keeps_review(self):
        with tempfile.TemporaryDirectory() as root:
            storage = ListingStorage(root)
            # Callback-only test: locks need no event loop or localhost sockets.
            with patch("gradio.queueing.safe_get_lock", side_effect=asyncio.Lock), \
                 patch("gradio.utils.safe_get_lock", side_effect=asyncio.Lock), \
                 patch("gradio.utils.safe_get_stop_event", side_effect=asyncio.Event):
                app = create_app(storage)
            try:
                # Only an explicit camera click can submit a frame.
                camera = next(block for block in app.blocks.values()
                              if getattr(block, "js_on_load", None)
                              and "getUserMedia" in block.js_on_load)
                camera_events = [target[1] for dep in app.config["dependencies"]
                                 for target in dep["targets"] if target[0] == camera._id]
                self.assertEqual(camera_events, ["click"])
                capture = next(f.fn for f in app.fns.values() if f.name == "capture_camera")
                retry = next(f.fn for f in app.fns.values() if f.name == "process")
                pixels = Image.new("RGB", (2, 1), "white")
                pixels.putpixel((0, 0), (255, 0, 0))
                encoded = BytesIO()
                pixels.save(encoded, format="PNG")
                event = SimpleNamespace(frame="data:image/png;base64," +
                                        base64.b64encode(encoded.getvalue()).decode())
                mask = Image.new("L", (2, 1))
                mask.putpixel((0, 0), 255)
                first = Prediction(mask, "top", ())
                with patch("app.predict", return_value=[first, Prediction(mask, "dress", ())]) as backend:
                    captured = capture(None, event)
                    self.assertEqual(captured[0].category, "top")
                    self.assertEqual(list(captured[0].image.getdata()), [(255, 0, 0, 255), (255, 255, 255, 0)])
                    capture(captured[-1], event)
                    backend.assert_called_once()
                with patch("app.predict", return_value=[]):
                    failed = retry(captured[-1])
                    self.assertFalse(failed[8]["interactive"])
                    self.assertTrue(failed[5]["interactive"])
                    self.assertIs(failed[-1], captured[-1])
                callback = next(f.fn for f in app.fns.values() if f.name == "confirm_review")
                initialize = next(f.fn for f in app.fns.values() if f.name == "open_session")
                with patch.dict(os.environ, {"SLS_SESSION_ID": ""}):
                    session_id, label, items = initialize(None)
                self.assertEqual(label, f"Session: {session_id}")
                self.assertEqual(initialize(session_id)[0], session_id)
                self.assertEqual(items, [])
                review = snap(sample()[0], predict)
                with patch.object(storage, "save", side_effect=sqlite3.OperationalError("disk full")):
                    with self.assertLogs("app", level="ERROR"):
                        failed = callback(review, "top", ["red"], "session")
                self.assertEqual(failed[0].id, review.id)
                self.assertEqual(failed[0].category, "top")
                self.assertIn("Could not save", failed[7])
                self.assertEqual(storage.list_session("session"), [])
                saved = callback(failed[0], "dress", [], "session")
                self.assertIsNone(saved[0])
                self.assertIn("Saved listing", saved[7])
                self.assertEqual(len(saved[-1]), 1)
                self.assertEqual(storage.list_session("session")[0]["category"], "dress")
                # A queued repeat with the same capture must still yield one row.
                callback(review, "top", ["blue"], "session")
                self.assertEqual(len(storage.list_session("session")), 1)
                callback(snap(sample()[0], predict), "top", ["blue"], session_id)
                self.assertEqual(len(initialize(session_id)[2]), 1)
                with patch.dict(os.environ, {"SLS_SESSION_ID": session_id}):
                    restored_id, restored_label, restored_items = initialize(None)
                self.assertEqual(restored_id, session_id)
                self.assertEqual(restored_label, label)
                self.assertEqual(len(restored_items), 1)
            finally:
                app.close()
