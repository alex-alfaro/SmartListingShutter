import asyncio
import base64
from io import BytesIO
import json
import os
import tempfile
import unittest
from unittest.mock import patch
from uuid import uuid4

from PIL import Image

from app import create_app
from storage import ListingStorage
from workflow import POSITIONS


class PilotTests(unittest.TestCase):
    def test_three_shot_confirmation_and_recovery(self):
        with tempfile.TemporaryDirectory() as root, patch.dict(os.environ, {"SLS_SESSION_ID": ""}):
            storage = ListingStorage(root)
            with patch("gradio.queueing.safe_get_lock", side_effect=asyncio.Lock), \
                 patch("gradio.utils.safe_get_lock", side_effect=asyncio.Lock), \
                 patch("gradio.utils.safe_get_stop_event", side_effect=asyncio.Event):
                app = create_app(storage)
            self.addCleanup(app.close)
            station = next(block for block in app.blocks.values() if hasattr(block, "open_item"))
            draft = dict(id=str(uuid4()), session="pilot", category="dress", colors=["red"], photos={})
            opened = station.open_item(draft)
            self.assertEqual(opened["gallery"], [])
            for key, color in zip(POSITIONS, ["red", "green", "blue"]):
                with self.assertRaises(ValueError):
                    station.confirm_item(draft)
                buffer = BytesIO()
                Image.new("RGB", (8, 8), color).save(buffer, format="PNG")
                draft["photos"][key] = "data:image/png;base64," + base64.b64encode(buffer.getvalue()).decode()
            draft.update(brand="Testmarke", size="98/104")
            station.confirm_item(draft)
            station.confirm_item(draft)
            rows = ListingStorage(root).list_session("pilot")
            self.assertEqual((rows[0]["brand"], rows[0]["size"]), ("Testmarke", "98/104"))
            self.assertIn(("brand", "Testmarke"), storage.choices())
            self.assertEqual(len(rows), 1)
            self.assertEqual(rows[0]["number"], opened["number"])
            for key, color in zip(POSITIONS, ["red", "green", "blue"]):
                with Image.open(rows[0]["photos"][key]) as image:
                    self.assertEqual(image.getpixel((0, 0)), Image.new("RGB", (1, 1), color).getpixel((0, 0)))
            draft["id"] = str(uuid4())
            self.assertEqual(station.open_item(draft)["number"], opened["number"] + 1)
            station.confirm_item(draft)
            self.assertEqual(storage.list_session("pilot")[0]["id"], draft["id"])

    def test_replay_confirm_retries_and_replaces_ground_truth(self):
        with tempfile.TemporaryDirectory() as root:
            storage = ListingStorage(root)
            folder = storage.root / "dataset1"
            folder.mkdir()
            (folder / "one.mov").touch()
            with patch("gradio.queueing.safe_get_lock", side_effect=asyncio.Lock), \
                 patch("gradio.utils.safe_get_lock", side_effect=asyncio.Lock), \
                 patch("gradio.utils.safe_get_stop_event", side_effect=asyncio.Event):
                app = create_app(storage, replay=True)
            self.addCleanup(app.close)
            station = next(block for block in app.blocks.values() if hasattr(block, "confirm_item"))
            frame = BytesIO()
            Image.new("RGB", (4, 4), "red").save(frame, format="PNG")
            draft = dict(id=str(uuid4()), session="pilot", category="dress", colors=["ochre", "blue"],
                         photos=dict.fromkeys(POSITIONS, "data:image/png;base64," +
                                              base64.b64encode(frame.getvalue()).decode()),
                         folder="dataset1", name="one.mov", timestamps=dict.fromkeys(POSITIONS, 1))
            version = station.open_item(draft)["version"]
            with patch("ground_truth.export_recording", side_effect=OSError("disk full")):
                self.assertTrue(station.confirm_item(draft)["ground_truth_pending"])
            self.assertEqual(ListingStorage(root).pending_exports(), [("pilot", "dataset1", "one.mov")])
            station.confirm_item(draft)
            manifest = folder / f"ground_truth_{version}.json"
            self.assertEqual(json.loads(manifest.read_text())["one.mov"]["metadata"]["colors"],
                             ["ochre", "blue"])
            self.assertIn(("color", "ochre"), storage.choices())
            self.assertEqual(storage.pending_exports(), [])
            self.assertEqual(len(storage.list_session("pilot")), 1)
            redo = dict(draft, id=str(uuid4()), colors=["teal"])
            station.confirm_item(redo)
            station.confirm_item(draft)
            self.assertEqual(json.loads(manifest.read_text())["one.mov"]["metadata"]["colors"], ["teal"])

            first_version = manifest.read_bytes()
            second = dict(draft, session="second", id=str(uuid4()), colors=["red"])
            second_version = station.open_item(second)["version"]
            self.assertNotEqual(second_version, version)
            station.confirm_item(second)
            self.assertEqual(manifest.read_bytes(), first_version)
            self.assertEqual(ListingStorage(root).session_version("pilot"), version)
            second_manifest = folder / f"ground_truth_{second_version}.json"
            self.assertEqual(json.loads(second_manifest.read_text())["one.mov"]["metadata"]["colors"], ["red"])
