"""Downloads that are checked before they are used: the AI models (models.py) and new versions of Aperture (updates.py)."""
import hashlib
import os
import urllib.request

AGENT = {"User-Agent": "Mozilla/5.0"}


class DownloadError(Exception):
    """Something the user should read."""


def matches(path, size, sha256):
    """Whether this very file is on the disk already."""
    try:
        if path.stat().st_size != size:
            return False
        with open(path, "rb") as f:
            return hashlib.file_digest(f, "sha256").hexdigest() == sha256
    except OSError:
        return False


def download(url, path, size, sha256, progress, cancelled):
    """Fetch a file whose size and SHA-256 are known. progress(done, total) is called along the way; cancelled() stops it.
    The file appears at path only when it is complete. Returns False when stopped."""
    path.parent.mkdir(parents=True, exist_ok=True)
    partial = path.with_name(path.name + ".part")
    digest, done = hashlib.sha256(), 0
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers=AGENT), timeout=30) as source, open(partial, "wb") as out:
            while chunk := source.read(1 << 20):
                if cancelled():
                    return False
                out.write(chunk)
                digest.update(chunk)
                done += len(chunk)
                if done > size:
                    break
                progress(done, size)
        if done != size or digest.hexdigest() != sha256:
            raise DownloadError("the download is incomplete or damaged")
        os.replace(partial, path)
        return True
    finally:
        partial.unlink(missing_ok=True)
