"""New versions of Aperture: looking for one on GitHub, fetching it, and starting it in place of this one.

dist/latest.json in the repository names the newest version; tools/release.py writes it. Its SHA-256 catches damaged downloads.
What makes a download trustworthy is that it comes from the owner's repository over HTTPS, so nothing from elsewhere is accepted.

An exe with its version in its name (ApertureV6.5.exe) stays where it is and the new one is put beside it, so there is a way
back. Any other name (Aperture.exe) is kept, so shortcuts go on working: the running exe is renamed, which Windows allows, and
the new version deletes it once it runs. Only the built exe can do this. Source code is updated with git.
"""
import ctypes as ct
import json
import os
import re
import subprocess
import sys
import urllib.request
from pathlib import Path

import core
import fetch

LATEST = "https://raw.githubusercontent.com/kokonewt/aperture/main/dist/latest.json"
SOURCES = ("https://raw.githubusercontent.com/kokonewt/aperture/", "https://github.com/kokonewt/aperture/")
PAGE = "https://github.com/kokonewt/aperture/tree/main/dist"
AFTER = "--after-update"                         # tells the new version which process to wait for


def installable():
    return bool(getattr(sys, "frozen", False)) and sys.platform == "win32"


def _numbers(version):
    return tuple(int(n) for n in version.split("."))


def find(current):
    """The newest version as {version, url, size, sha256, notes}, or None when this is it. Raises when GitHub can't be read."""
    with urllib.request.urlopen(urllib.request.Request(LATEST, headers=fetch.AGENT), timeout=15) as source:
        found = json.loads(source.read(1 << 16))
    version, url, size, sha256 = (found.get(key) for key in ("version", "url", "size", "sha256"))
    if not (isinstance(version, str) and re.fullmatch(r"\d{1,4}(\.\d{1,4}){1,3}", version)      # becomes part of a file name
            and isinstance(url, str) and url.startswith(SOURCES) and ".." not in url
            and type(size) is int and 0 < size < 1 << 30
            and isinstance(sha256, str) and re.fullmatch(r"[0-9a-f]{64}", sha256)):
        raise fetch.DownloadError("the update information on GitHub can't be read")
    if _numbers(version) <= _numbers(current):
        return None
    notes = found.get("notes") if isinstance(found.get("notes"), dict) else {}
    notes = {lang: [str(line)[:300] for line in lines[:12]] for lang, lines in notes.items() if isinstance(lines, list)}
    return {"version": version, "url": url, "size": size, "sha256": sha256, "notes": notes}


def _target(current, new):
    """Where the new version belongs."""
    exe = Path(sys.executable)
    return exe.with_name(re.sub(rf"(?<![\d.]){re.escape(current)}(?!\.?\d)", new, exe.stem) + exe.suffix)


def _beside(path, ending):
    return path.with_name(path.name + ending)


def download(found, current, progress, cancelled):
    """Put the new version on the disk without touching this one. Returns False when stopped."""
    target = _target(current, found["version"])
    if target == Path(sys.executable):
        target = _beside(target, ".new")
    if fetch.matches(target, found["size"], found["sha256"]):
        return True
    try:
        return fetch.download(found["url"], target, found["size"], found["sha256"], progress, cancelled)
    except PermissionError as error:
        raise fetch.DownloadError(f"Aperture may not write to its folder, {target.parent}") from error


def switch(found, current):
    """Start the downloaded version, which waits for this one to end. The caller closes the window right afterwards."""
    exe = Path(sys.executable)
    target = _target(current, found["version"])
    new, old = _beside(exe, ".new"), _beside(exe, ".old")
    if target == exe:
        old.unlink(missing_ok=True)
        os.replace(exe, old)
        try:
            os.replace(new, exe)
        except OSError:
            os.replace(old, exe)
            raise
    # A one-file build runs as two processes: this one, and its parent, which holds the exe and clears the temporary folder.
    # The new one must not take this one's temporary folder for its own.
    env = {**os.environ, "PYINSTALLER_RESET_ENVIRONMENT": "1"}
    ct.windll.kernel32.SetDllDirectoryW(None)
    try:
        subprocess.Popen([str(target), AFTER, str(os.getppid())], env=env, cwd=str(target.parent), close_fds=True)
    except OSError:                              # blocked by an antivirus program, for example
        if target == exe:
            os.replace(exe, new)
            os.replace(old, exe)
        raise


def wait_for_previous():
    """Called first thing. Returns whether this start follows an update, once the version before has ended (its settings are
    saved last)."""
    try:
        pid = int(sys.argv[sys.argv.index(AFTER) + 1])
    except (ValueError, IndexError):
        return False
    kernel = ct.windll.kernel32
    kernel.OpenProcess.restype = ct.c_void_p
    handle = kernel.OpenProcess(0x00100000, False, pid)      # SYNCHRONIZE; fails when the process has ended already
    if handle:
        kernel.WaitForSingleObject(ct.c_void_p(handle), 15000)
        kernel.CloseHandle(ct.c_void_p(handle))
    return True


def tidy():
    """Delete what an update left behind. Called when the page runs, so a version that can't start leaves the one before."""
    if installable():
        for ending in (".old", ".new"):
            try:
                _beside(Path(sys.executable), ending).unlink(missing_ok=True)
            except OSError as error:
                core.debug(f"update leftovers: {error}")
