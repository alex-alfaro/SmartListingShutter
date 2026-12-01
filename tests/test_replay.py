from pathlib import Path
import tempfile
import unittest

from fastapi.testclient import TestClient

from sls.replay import replay_routes


class ReplayTests(unittest.TestCase):
    def test_only_direct_recordings_are_listed_and_served(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary).resolve()
            client = TestClient(replay_routes(root))
            self.assertEqual(client.get("/replay").json(), [])
            for folder, name in [("dataset1", "take #1.MOV"), ("videos", "two.mp4")]:
                directory = root / folder
                directory.mkdir()
                (directory / name).write_bytes(b"abcdefghij")
            (root / "dataset1" / "notes.txt").touch()
            (root / "dataset1" / "ground_truth.json").write_text('{"take #1.MOV": {}}')
            listing = client.get("/replay").json()
            self.assertEqual([clip["name"] for clip in listing], ["take #1.MOV", "two.mp4"])
            self.assertEqual([clip["annotated"] for clip in listing], [True, False])
            version = "20261110T120000.123456Z_2"
            versioned = client.get("/replay", params={"version": version}).json()
            self.assertEqual([clip["annotated"] for clip in versioned], [False, False])
            (root / "videos" / f"ground_truth_{version}.json").write_text('{"two.mp4": {}}')
            versioned = client.get("/replay", params={"version": version}).json()
            self.assertEqual([clip["annotated"] for clip in versioned], [False, True])
            for clip in listing:
                response = client.get(clip["url"], headers={"Range": "bytes=2-4"})
                self.assertEqual(response.status_code, 206)
                self.assertEqual(response.content, b"cde")
            self.assertEqual(client.get("/replay/dataset1/notes.txt").status_code, 404)
            self.assertEqual(client.get("/replay/images/two.mp4").status_code, 404)
