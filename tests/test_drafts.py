import asyncio
import base64
from io import BytesIO
import json
from pathlib import Path
import tempfile
from threading import Event
import time
import unittest
from unittest.mock import patch
from uuid import uuid4

from PIL import Image

from app import create_app
from sls.drafts import DraftStore
from sls.diagnostics import request_id
from sls.provider_errors import ProviderError
from sls.storage import ListingStorage


class DraftTests(unittest.TestCase):
    def test_interrupted_job_is_retryable_after_restart(self):
        with tempfile.TemporaryDirectory() as root:
            store = DraftStore(root)
            token = store.create('session', 'item')
            with store.locked(token, 'session', 'item') as (_, manifest):
                manifest['jobs']['interrupted'] = dict(state='running', kind='metadata')
            recovered = DraftStore(root).poll(token, 'session', 'item', 'interrupted')
            self.assertEqual(recovered['state'], 'failed')
            self.assertIn('Retry', recovered['error'])

    def wait(self, station, data, job):
        for _ in range(200):
            result = station.poll_job(dict(data, **job))
            if result['state'] != 'running':
                return result
            time.sleep(.01)
        self.fail('Job did not finish')

    def test_reference_workflow_retry_retake_confirmation_and_restart(self):
        with tempfile.TemporaryDirectory() as root:
            storage = ListingStorage(root)
            with patch('gradio.queueing.safe_get_lock', side_effect=asyncio.Lock), \
                 patch('gradio.utils.safe_get_lock', side_effect=asyncio.Lock), \
                 patch('gradio.utils.safe_get_stop_event', side_effect=asyncio.Event):
                app = create_app(storage)
            self.addCleanup(app.close)
            station = next(block for block in app.blocks.values() if hasattr(block, 'create_draft'))
            data = dict(session='session', id=str(uuid4()))
            data.update(station.create_draft(data))
            image = Image.new('RGB', (4, 4), 'red')
            output = BytesIO()
            image.save(output, format='PNG')
            photo = 'data:image/png;base64,' + base64.b64encode(output.getvalue()).decode()
            cutout = image.convert('RGBA')
            cutout.putpixel((0, 0), (255, 0, 0, 0))
            output = BytesIO()
            cutout.save(output, format='PNG')
            captures = {}
            with patch('sls.studio.segment_png', return_value=output.getvalue()) as segment:
                for position in ('front', 'label', 'back'):
                    request = dict(data, position=position, capture=uuid4().hex, previous=None, photo=photo)
                    job = station.start_capture(request)
                    result = self.wait(station, data, {'job': job['job']})
                    self.assertEqual(result['state'], 'complete')
                    captures[position] = result['result']['capture']
                    self.assertEqual(station.start_capture(request)['job'], job['job'])
                self.assertEqual(segment.call_count, 3)
                with self.assertRaises(ValueError):
                    station.start_capture(dict(data, position='front', capture=uuid4().hex, photo=photo))
                replacement = dict(data, position='front', previous=captures['front'], capture=uuid4().hex, photo=photo)
                job = station.start_capture(replacement)
                self.wait(station, data, {'job': job['job']})
                with self.assertRaises(ValueError):
                    station.start_metadata(dict(data, captures=captures))
                captures['front'] = replacement['capture']
            suggestion = dict(fields=dict(category='top', colors=['red'], brand='unknown', size=['unknown'], patterns=[], prints=[]))
            with patch('sls.studio.extract_metadata', side_effect=[ValueError('GPU failed'), ProviderError('OpenAI returned HTTP 429.'), suggestion]) as extract:
                request = dict(data, captures=captures)
                job = station.start_metadata(request)
                self.assertEqual(self.wait(station, data, job)['error'], 'Processing failed. Retry the job.')
                job = station.start_metadata(request)
                self.assertEqual(self.wait(station, data, job)['error'], 'OpenAI returned HTTP 429.')
                job = station.start_metadata(request)
                self.assertEqual(self.wait(station, data, job)['state'], 'complete')
                self.assertEqual(station.start_metadata(request), job)
                self.assertEqual(extract.call_count, 3)
            restarted = DraftStore(root)
            self.assertEqual(restarted.poll(data['draft'], data['session'], data['id'], job['job'])['state'], 'complete')
            with self.assertRaises(ValueError):
                restarted.poll(data['draft'], 'other', data['id'], job['job'])
            final = dict(request, metadata_job=job['job'], **suggestion['fields'])
            station.confirm_item(final)
            station.confirm_item(final)
            self.assertEqual(len(storage.list_session('session')), 1)
            restarted.cleanup(retention=-1)
            self.assertEqual(list((Path(root) / 'draft-previews').iterdir()), [])
            self.assertEqual(len(storage.list_session('session')), 1)

    def test_active_job_survives_cleanup_and_duplicates(self):
        with tempfile.TemporaryDirectory() as root:
            store = DraftStore(root)
            token = store.create('session', 'item')
            gate = Event()
            def execute(directory, payload):
                gate.wait(2)
                return request_id.get()
            context_token = request_id.set('submission-request')
            try:
                job = store.submit(token, 'session', 'item', 'test', 'key', lambda *args: None, execute)
            finally:
                request_id.reset(context_token)
            duplicate = store.submit(token, 'session', 'item', 'test', 'key', lambda *args: self.fail('duplicate'), execute)
            self.assertEqual(job, duplicate)
            store.cleanup(retention=-1)
            self.assertEqual(store.poll(token, 'session', 'item', job['job'])['state'], 'running')
            gate.set()
            for _ in range(200):
                if store.poll(token, 'session', 'item', job['job'])['state'] == 'complete':
                    break
                time.sleep(.01)
            self.assertEqual(store.poll(token, 'session', 'item', job['job'])['state'], 'complete')
            self.assertEqual(store.poll(token, 'session', 'item', job['job'])['result'], 'submission-request')
