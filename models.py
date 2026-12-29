"""The AI models behind Develop: fetching them, and running them on this PC. See subject.py and denoise.py for what they do.

A model is one ONNX file that is downloaded on first use, after asking, and checked against its known SHA-256. ONNX Runtime
runs it on the graphics card through DirectML, or on the processor when that fails. Photos never leave the computer.
"""
import hashlib
import os
import threading
import time
import urllib.request
from pathlib import Path

import core

IDLE_S = 300            # seconds without work until a model leaves the graphics card (each takes a gigabyte or so there)


class ModelError(Exception):
    """Something the user should read."""


class Model:
    def __init__(self, file, url, size, sha256):
        self.file, self.url, self.size, self.sha256 = file, url, size, sha256
        self._session = None
        self._used = 0.0
        self._timer = None                       # lets go of the session once nothing has used it for a while
        self._lock = threading.Lock()            # one run at a time

    @property
    def path(self):
        return Path(core.SETTINGS_DIR) / "models" / self.file

    @property
    def ready(self):
        try:
            return self.path.stat().st_size == self.size
        except OSError:
            return False

    def download(self, progress, cancelled):
        """Fetch the file. progress(done, total) is called along the way; cancelled() stops it. Returns False when stopped."""
        self.path.parent.mkdir(parents=True, exist_ok=True)
        partial = self.path.with_name(self.file + ".part")
        digest, done = hashlib.sha256(), 0
        try:
            request = urllib.request.Request(self.url, headers={"User-Agent": "Mozilla/5.0"})
            with urllib.request.urlopen(request, timeout=30) as source, open(partial, "wb") as out:
                while chunk := source.read(1 << 20):
                    if cancelled():
                        return False
                    out.write(chunk)
                    digest.update(chunk)
                    done += len(chunk)
                    progress(done, self.size)
            if done != self.size or digest.hexdigest() != self.sha256:
                raise ModelError("the download is incomplete or damaged")
            os.replace(partial, self.path)
            return True
        finally:
            partial.unlink(missing_ok=True)

    def warm_up(self):
        """Load the model (a second or more) so that the first result comes quickly."""
        with self._lock:
            if self._session is None and self.ready:
                self._session = self._open()
                self._keep()

    def run(self, data):
        """The model's last output for one input array."""
        with self._lock:
            if self._session is None:
                if not self.ready:
                    raise ModelError("its model isn't downloaded yet")
                self._session = self._open()
            name = self._session.get_inputs()[0].name
            try:
                result = self._session.run(None, {name: data})[-1]
            except Exception as error:           # a driver restart, or too little memory on the graphics card
                core.debug(f"{self.file}: falling back to the processor ({error})")
                self._session = self._open(gpu=False)
                result = self._session.run(None, {name: data})[-1]
            self._keep()
            return result

    def _open(self, gpu=True):
        try:
            import onnxruntime as ort
        except ImportError as error:
            raise ModelError("this needs onnxruntime: pip install onnxruntime-directml") from error
        options = ort.SessionOptions()
        options.log_severity_level = 3
        providers = ["CPUExecutionProvider"]
        if gpu and "DmlExecutionProvider" in ort.get_available_providers():
            options.enable_mem_pattern = False   # DirectML asks for both
            options.execution_mode = ort.ExecutionMode.ORT_SEQUENTIAL
            providers.insert(0, "DmlExecutionProvider")
        return ort.InferenceSession(str(self.path), options, providers=providers)

    def _keep(self):
        """Start the idle time over. Call it with the lock held."""
        self._used = time.monotonic()
        if self._timer is None:
            self._wait(IDLE_S)

    def _wait(self, seconds):
        self._timer = threading.Timer(seconds, self._let_go)
        self._timer.daemon = True
        self._timer.start()

    def _let_go(self):
        with self._lock:
            left = self._used + IDLE_S - time.monotonic()
            if left > 0:
                self._wait(left)
            else:
                self._session = self._timer = None
