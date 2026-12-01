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
from sls.storage import ListingStorage
from sls.workflow import POSITIONS


class PilotTests(unittest.TestCase):
    def test_metadata_bound_to_cutouts_and_atomic_corrected_save(self):
        for replay in (False, True):
            with self.subTest(replay=replay), tempfile.TemporaryDirectory() as root:
                storage = ListingStorage(root)
                if replay:
                    (storage.root / "dataset1").mkdir()
                    (storage.root / "dataset1" / "one.mov").touch()
                with patch("gradio.queueing.safe_get_lock", side_effect=asyncio.Lock), \
                     patch("gradio.utils.safe_get_lock", side_effect=asyncio.Lock), \
                     patch("gradio.utils.safe_get_stop_event", side_effect=asyncio.Event):
                    app = create_app(storage, replay=replay)
                self.addCleanup(app.close)
                station = next(block for block in app.blocks.values() if hasattr(block, "suggest_metadata"))
                frame = BytesIO()
                Image.new("RGB", (4, 4), "red").save(frame, format="PNG")
                draft = dict(id=str(uuid4()), session="metadata", category="top", colors=["red"],
                             brand="Test", size=["92", "98"], patterns=["zebra"], prints=["Paw Patrol", "Chase"],
                             photos=dict.fromkeys(POSITIONS, "data:image/png;base64," + base64.b64encode(frame.getvalue()).decode()),
                             folder="dataset1", name="one.mov", timestamps=dict.fromkeys(POSITIONS, 1))
                self.process(station, draft)
                original = {key: draft[key] for key in ("category", "colors", "brand", "size", "patterns", "prints")}
                suggestion = dict(fields=dict(original, colors=["blue"]), raw="model output", ocr_text="92 98", uncertainty=None)
                with patch("sls.studio.extract_metadata", side_effect=[ValueError("load failed"), suggestion]) as backend:
                    with self.assertRaisesRegex(ValueError, "load failed"):
                        station.suggest_metadata(draft)
                    result = station.suggest_metadata(draft)
                    self.assertEqual(backend.call_count, 2)
                draft.update(suggestion=result["suggestion"], metadata_receipt=result["receipt"])
                with self.assertRaisesRegex(ValueError, "different cutouts"):
                    station.confirm_item(dict(draft, suggestion=dict(suggestion, raw="edited")))
                retaken = dict(draft, id=str(uuid4()))
                self.process(station, retaken)
                with self.assertRaisesRegex(ValueError, "different cutouts"):
                    station.confirm_item(retaken)
                with patch("PIL.Image.Image.save", side_effect=OSError("full")):
                    with self.assertRaises(OSError):
                        station.confirm_item(draft)
                self.assertEqual(storage.list_session("metadata"), [])
                self.assertEqual(list(storage.images.iterdir()), [])
                station.confirm_item(draft)
                station.confirm_item(draft)
                rows = ListingStorage(root).list_session("metadata")
                self.assertEqual(len(rows), 1)
                for key, value in original.items():
                    self.assertEqual(rows[0][key], value)
                self.assertEqual(rows[0]["suggestions"], suggestion)
                self.assertEqual(rows[0]["corrections"], dict(count=1, fields=["colors"]))
                gallery = station.open_item(dict(draft, id=str(uuid4())))["gallery"][0]
                self.assertEqual(gallery["prints"], ["Paw Patrol", "Chase"])
                self.assertEqual(gallery["size"], ["92", "98"])

    def setUp(self):
        def fake_segment(frame, position):
            output = BytesIO()
            cutout = frame.convert("RGBA")
            cutout.putpixel((0, 0), (*frame.getpixel((0, 0)), 0))
            cutout.putpixel((1, 0), (*frame.getpixel((1, 0)), 127))
            cutout.save(output, format="PNG")
            return output.getvalue()
        mock = patch("sls.studio.segment_png", side_effect=fake_segment)
        self.backend = mock.start()
        self.addCleanup(mock.stop)

    def process(self, station, draft):
        results = {position: station.process_shot(dict(draft, position=position, photo=photo))
                   for position, photo in draft["photos"].items()}
        draft["receipts"] = {position: result["receipt"] for position, result in results.items()}
        draft["cutouts"] = {position: result["cutout"] for position, result in results.items()}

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
            self.process(station, draft)
            draft.update(brand="Testmarke", size="98/104")
            calls = self.backend.call_count
            invalid = dict(draft, receipts={})
            with self.assertRaisesRegex(ValueError, "Process all"):
                station.confirm_item(invalid)
            invalid = dict(draft, id=str(uuid4()))
            with self.assertRaisesRegex(ValueError, "Process all"):
                station.confirm_item(invalid)
            invalid = dict(draft, photos=dict(draft["photos"], front=draft["photos"]["back"]))
            with self.assertRaisesRegex(ValueError, "Process all"):
                station.confirm_item(invalid)
            successful_backend = self.backend.side_effect
            invalid = dict(draft, cutouts=dict(draft["cutouts"], front=draft["cutouts"]["back"]))
            with self.assertRaisesRegex(ValueError, "Process all"):
                station.confirm_item(invalid)
            self.backend.side_effect = ValueError("Retry processing")
            with self.assertRaisesRegex(ValueError, "Retry"):
                station.process_shot(dict(draft, position="front", photo=draft["photos"]["front"]))
            self.backend.side_effect = successful_backend
            calls = self.backend.call_count
            station.confirm_item(draft)
            station.confirm_item(draft)
            self.assertEqual(self.backend.call_count, calls)
            rows = ListingStorage(root).list_session("pilot")
            self.assertEqual((rows[0]["brand"], rows[0]["size"]), ("Testmarke", ["98/104"]))
            self.assertIn(("brand", "Testmarke"), storage.choices())
            self.assertEqual(len(rows), 1)
            self.assertEqual(rows[0]["number"], opened["number"])
            for key, color in zip(POSITIONS, ["red", "green", "blue"]):
                with Image.open(rows[0]["photos"][key]) as image:
                    self.assertEqual(image.mode, "RGBA")
                    self.assertEqual(image.getpixel((0, 0)), (*Image.new("RGB", (1, 1), color).getpixel((0, 0)), 0))
                    self.assertEqual(image.getpixel((1, 0))[3], 127)
                    expected = base64.b64decode(draft["cutouts"][key].split(",")[1])
                    with Image.open(BytesIO(expected)) as approved:
                        self.assertEqual(image.tobytes(), approved.tobytes())
            draft["id"] = str(uuid4())
            self.assertEqual(station.open_item(draft)["number"], opened["number"] + 1)
            self.process(station, draft)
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
            self.process(station, draft)
            with patch("sls.ground_truth.export_recording", side_effect=OSError("disk full")):
                self.assertTrue(station.confirm_item(draft)["ground_truth_pending"])
            self.assertEqual(ListingStorage(root).pending_exports(), [("pilot", "dataset1", "one.mov")])
            station.confirm_item(draft)
            manifest = folder / f"ground_truth_{version}.json"
            self.assertEqual(json.loads(manifest.read_text())["one.mov"]["metadata"]["colors"],
                             ["ochre", "blue"])
            for path in json.loads(manifest.read_text())["one.mov"]["images"].values():
                with Image.open(folder / path) as raw:
                    self.assertEqual(raw.mode, "RGB")
                    self.assertEqual(raw.getpixel((0, 0)), (255, 0, 0))
            self.assertIn(("color", "ochre"), storage.choices())
            self.assertEqual(storage.pending_exports(), [])
            self.assertEqual(len(storage.list_session("pilot")), 1)
            redo = dict(draft, id=str(uuid4()), colors=["teal"])
            self.process(station, redo)
            station.confirm_item(redo)
            station.confirm_item(draft)
            self.assertEqual(json.loads(manifest.read_text())["one.mov"]["metadata"]["colors"], ["teal"])

            first_version = manifest.read_bytes()
            second = dict(draft, session="second", id=str(uuid4()), colors=["red"])
            second_version = station.open_item(second)["version"]
            self.assertNotEqual(second_version, version)
            self.process(station, second)
            station.confirm_item(second)
            self.assertEqual(manifest.read_bytes(), first_version)
            self.assertEqual(ListingStorage(root).session_version("pilot"), version)
            second_manifest = folder / f"ground_truth_{second_version}.json"
            self.assertEqual(json.loads(second_manifest.read_text())["one.mov"]["metadata"]["colors"], ["red"])
