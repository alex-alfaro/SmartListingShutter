"""Serialize requests to one warm subprocess, retiring it on model switches."""

import atexit
import json
import os
import subprocess
import sys
import tempfile
from threading import RLock, Timer
import time


class InferenceWorker:
    def __init__(self, command, cwd, idle_seconds=30):
        self.command = command
        self.cwd = cwd
        self.idle_seconds = idle_seconds
        self.lock = RLock()
        self.process = None
        self.output = None
        self.key = None
        self.timer = None
        self.generation = 0
        atexit.register(self.close)

    def close(self):
        with self.lock:
            if self.timer:
                self.timer.cancel()
                self.timer = None
            if self.process:
                try:
                    self.process.stdin.close()
                except OSError:
                    pass
                try:
                    self.process.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    self.process.kill()
                    self.process.wait()
                self.process = None
            if self.output:
                self.output.close()
                self.output = None
            self.key = None

    def retire(self, generation):
        with self.lock:
            if generation == self.generation:
                self.close()

    def run(self, kind, directory, timeout=600):
        with self.lock:
            self.generation += 1
            if self.timer:
                self.timer.cancel()
            executable = os.environ.get("SLS_INFERENCE_PYTHON", sys.executable)
            key = (kind, executable)
            if self.key != key or self.process is None or self.process.poll() is not None:
                self.close()
                self.output = tempfile.TemporaryFile()
                try:
                    self.process = subprocess.Popen(
                        [executable, *self.command, "--serve", kind], cwd=self.cwd,
                        stdin=subprocess.PIPE, stdout=self.output, stderr=self.output,
                        text=True, encoding="utf-8",
                        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
                    self.key = key
                except Exception:
                    self.close()
                    raise
            started = time.monotonic()
            try:
                self.process.stdin.write(str(directory) + "\n")
                self.process.stdin.flush()
                completed = directory / "completed.json"
                while not completed.exists():
                    if self.process.poll() is not None:
                        raise RuntimeError("Inference worker exited unexpectedly.")
                    if time.monotonic() - started >= timeout:
                        raise subprocess.TimeoutExpired(self.command, timeout)
                    time.sleep(.02)
                result = json.loads(completed.read_text(encoding="utf-8"))
                if result.get("error"):
                    raise ValueError(result["error"])
            except Exception as error:
                if self.process.poll() is None:
                    self.process.kill()
                self.process.wait()
                self.output.seek(0, 2)
                self.output.seek(max(0, self.output.tell() - 16000))
                details = self.output.read().decode("utf-8", errors="replace")
                self.close()
                if isinstance(error, subprocess.TimeoutExpired):
                    error.stderr = details
                    raise
                raise ValueError("Local model initialization or inference failed. Retry extraction. "
                                 + str(error) + "\n" + details) from error
            self.timer = Timer(self.idle_seconds, self.retire, args=(self.generation,))
            self.timer.daemon = True
            self.timer.start()
            return result
