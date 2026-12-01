"""Disk-backed captures and reconnectable, deduplicated inference jobs."""

from contextlib import contextmanager
from contextvars import copy_context
import hashlib
import json
from pathlib import Path
import shutil
from threading import Thread
import time
from uuid import uuid4

from filelock import FileLock, Timeout
from PIL import Image

from sls.diagnostics import logger
from sls.provider_errors import ProviderError


class DraftStore:
    def __init__(self, root):
        self.root = Path(root) / "drafts"
        self.root.mkdir(parents=True, exist_ok=True)
        self.cleanup()

    @contextmanager
    def locked(self, token, session, item):
        if not isinstance(token, str) or len(token) != 32 or any(c not in '0123456789abcdef' for c in token):
            raise ValueError("Invalid draft reference.")
        directory = self.root / token
        with FileLock(str(self.root / f"{token}.lock")):
            path = directory / "draft.json"
            if not path.exists():
                raise ValueError("Draft expired. Capture a new item.")
            data = json.loads(path.read_text(encoding="utf-8"))
            if data["session"] != session or data["item"] != item:
                raise ValueError("Draft belongs to a different item or session.")
            yield directory, data
            data["touched"] = time.time()
            self.write(path, data)

    @staticmethod
    def write(path, data):
        temporary = path.with_suffix(".tmp")
        temporary.write_text(json.dumps(data), encoding="utf-8")
        temporary.replace(path)

    def create(self, session, item):
        token = uuid4().hex
        directory = self.root / token
        directory.mkdir()
        self.write(directory / "draft.json", dict(session=session, item=item,
                   touched=time.time(), captures={}, jobs={}))
        return token

    def submit(self, token, session, item, kind, key, prepare, execute):
        with self.locked(token, session, item) as (directory, data):
            job_id = hashlib.sha256(f"{kind}:{key}".encode()).hexdigest()
            previous = data["jobs"].get(job_id)
            if previous and previous["state"] == "running":
                try:
                    with FileLock(str(directory / f"{job_id}.lock"), timeout=0):
                        previous["state"] = "failed"
                except Timeout:
                    return dict(job=job_id)
            if previous and previous["state"] in ("running", "complete"):
                return dict(job=job_id)
            payload = prepare(directory, data)
            lock = FileLock(str(directory / f"{job_id}.lock"), thread_local=False)
            lock.acquire(timeout=0)
            data["jobs"][job_id] = dict(state="running", kind=kind)
        context = copy_context()
        def run():
            started = time.monotonic()
            logger.info("Draft job started kind=%s job=%s", kind, job_id)
            try:
                result = execute(directory, payload)
                outcome = dict(state="complete", kind=kind, result=result)
                logger.info("Draft job completed kind=%s job=%s elapsed=%.3fs",
                            kind, job_id, time.monotonic() - started)
            except Exception as error:
                logger.exception("Draft job failed kind=%s job=%s elapsed=%.3fs",
                                 kind, job_id, time.monotonic() - started)
                detail = str(error) if isinstance(error, ProviderError) else "Processing failed. Retry the job."
                outcome = dict(state="failed", kind=kind, error=detail)
            try:
                with self.locked(token, session, item) as (_, data):
                    data["jobs"][job_id] = outcome
            finally:
                lock.release()
        try:
            Thread(target=context.run, args=(run,), daemon=True).start()
        except Exception:
            lock.release()
            raise
        return dict(job=job_id)

    def poll(self, token, session, item, job):
        with self.locked(token, session, item) as (directory, data):
            if job not in data["jobs"]:
                raise ValueError("Unknown job.")
            result = data["jobs"][job]
            if result["state"] == "running":
                try:
                    with FileLock(str(directory / f"{job}.lock"), timeout=0):
                        result.update(state="failed", error="Server interrupted processing. Retry the job.")
                except Timeout:
                    pass
            return dict(result)

    def images(self, directory, data, captures):
        if set(captures) != {"front", "label", "back"} or captures != data["captures"]:
            raise ValueError("Capture references are stale. Use the current three cutouts.")
        raw, cutouts = {}, {}
        for position, reference in captures.items():
            for target, suffix in ((raw, "raw"), (cutouts, "cutout")):
                with Image.open(directory / f"{reference}-{suffix}.png") as image:
                    target[position] = image.copy()
        return raw, cutouts

    def cleanup(self, retention=86400):
        for path in self.root.glob("*/draft.json"):
            token = path.parent.name
            try:
                with FileLock(str(self.root / f"{token}.lock"), timeout=0):
                    data = json.loads(path.read_text(encoding="utf-8"))
                    if time.time() - data["touched"] < retention:
                        continue
                    locks = []
                    try:
                        for job in data["jobs"]:
                            lock = FileLock(str(path.parent / f"{job}.lock"), timeout=0)
                            lock.acquire()
                            locks.append(lock)
                        # Release handles before removing the directory on Windows.
                    finally:
                        for lock in locks:
                            lock.release()
                    for reference in data["captures"].values():
                        (self.root.parent / "draft-previews" / f"{token}-{reference}.png").unlink(missing_ok=True)
                    # Include replaced captures retained for in-flight workers and retries.
                    for raw in path.parent.glob("*-raw.png"):
                        (self.root.parent / "draft-previews" / (token + "-" + raw.name.removesuffix("-raw.png") + ".png")).unlink(missing_ok=True)
                    for raw in path.parent.glob("*-raw.png"):
                        (self.root.parent / "draft-previews" / (token + "-" + raw.name)).unlink(missing_ok=True)
                    shutil.rmtree(path.parent)
            except (Timeout, FileNotFoundError):
                continue
