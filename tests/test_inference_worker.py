import json
from pathlib import Path
import subprocess
import tempfile
import time
import unittest
from unittest.mock import Mock, patch

from sls.inference.local.worker import InferenceWorker


class WorkerTests(unittest.TestCase):
    def test_unknown_request_kind_is_rejected_before_loading_torch(self):
        from sls.inference.local.runtime import main
        (self.root / "request.json").write_text(json.dumps({"kind": "other"}))
        with patch.dict("sys.modules", {"torch": None}), self.assertRaisesRegex(ValueError, "Unknown inference"):
            main(self.root)

    def test_segmentation_dispatch_writes_cutout_and_profile(self):
        from PIL import Image
        from sls.inference.local.runtime import main
        from sls.inference.segmentation import BIREFNET_SHA256, BiRefNetBackend
        frame = Image.new("RGB", (4, 4), "red")
        frame.save(self.root / "front.png")
        mask = Image.new("L", frame.size)
        mask.putpixel((1, 1), 128)
        model = Mock(return_value=mask, metadata={"sha256": BIREFNET_SHA256}, timings={"model_ms": 3})
        (self.root / "request.json").write_text(json.dumps({"kind": "segment", "positions": ["front"]}))
        backend = BiRefNetBackend()
        with patch.dict("sys.modules", {"torch": Mock()}), \
             patch("sls.inference.local.execution.birefnet", backend), \
             patch("sls.inference.local.benchmark_models.create_birefnet", return_value=model):
            for warm in (False, True):
                main(self.root)
                profile = json.loads((self.root / "profile.json").read_text())
                self.assertEqual(profile["warm"], warm)
                self.assertEqual(profile["model_ms"], 3)
                with Image.open(self.root / "cutout.png") as cutout:
                    self.assertEqual(cutout.getpixel((1, 1)), (255, 0, 0, 128))
        model.prepare.assert_called_once()

    def test_cached_metadata_model_refreshes_size_options(self):
        from PIL import Image
        from sls.inference.local.runtime import main
        with tempfile.TemporaryDirectory() as temporary:
            directory = Path(temporary)
            Image.new('RGBA', (4, 4), 'red').save(directory / 'front.png')
            model = Mock()
            model.timings = {}
            model.predict.return_value = (dict(category='top', colors=['red'], brand='unknown',
                                              size=['unknown'], patterns=[], prints=[]), '{}')
            torch = Mock()
            torch.cuda.max_memory_allocated.return_value = 1
            torch.cuda.max_memory_reserved.return_value = 2
            cache = {}
            with patch.dict('sys.modules', {'torch': torch}), \
                 patch('sls.inference.local.metadata_models.MetadataModel', return_value=model) as initialize:
                for sizes in (['92'], ['98/104']):
                    (directory / 'request.json').write_text(json.dumps(
                        dict(kind='metadata', positions=['front'], size_options=sizes)))
                    main(directory, cache)
                    self.assertEqual(model.size_options, sizes)
                    self.assertIn(json.dumps(sizes), model.prompt)
                self.assertEqual(initialize.call_count, 1)
                self.assertTrue(json.loads((directory / 'profile.json').read_text())['warm'])

    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.script = self.root / 'worker.py'
        self.script.write_text('''
import json, os, sys, time
from pathlib import Path
for line in sys.stdin:
    directory = Path(line.strip())
    mode = (directory / 'mode').read_text()
    if mode == 'exit': sys.exit(3)
    if mode == 'hang': time.sleep(60)
    result = {'error': 'inference failed'} if mode == 'error' else {'pid': os.getpid()}
    pending = directory / 'completed.tmp'
    pending.write_text(json.dumps(result))
    pending.replace(directory / 'completed.json')
''', encoding='utf-8')
        self.worker = InferenceWorker([str(self.script)], self.root, idle_seconds=.15)
        self.addCleanup(self.worker.close)
        self.number = 0

    def request(self, mode='ok'):
        self.number += 1
        directory = self.root / str(self.number)
        directory.mkdir()
        (directory / 'mode').write_text(mode)
        return directory

    def test_reuses_process_switches_and_releases_on_idle(self):
        first = self.worker.run('segment', self.request())
        second = self.worker.run('segment', self.request())
        self.assertEqual(first['pid'], second['pid'])
        third = self.worker.run('metadata', self.request())
        self.assertNotEqual(first['pid'], third['pid'])
        for _ in range(100):
            if self.worker.process is None:
                break
            time.sleep(.02)
        self.assertIsNone(self.worker.process)

    def test_crash_error_and_timeout_allow_retry(self):
        for mode in ('exit', 'error', 'hang'):
            with self.subTest(mode=mode):
                expected = subprocess.TimeoutExpired if mode == 'hang' else ValueError
                with self.assertRaises(expected):
                    self.worker.run('segment', self.request(mode), timeout=.3)
                self.assertIsNone(self.worker.process)
                self.assertIn('pid', self.worker.run('segment', self.request()))
