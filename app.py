"""Aperture - frame, stamp and import photos (pywebview front end).

The interface is plain HTML/CSS/JS in ./ui rendered by the system WebView2.
All image work lives in core.py; this file wires the window, a small local
media server (thumbnails, previews, fonts) and the API the page calls.
"""
import ctypes as ct
import hashlib
import json
import os
import secrets
import subprocess
import sys
import threading
import time
import traceback
import uuid
from collections import OrderedDict
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor
from concurrent.futures import wait as futures_wait
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, quote, unquote, urlparse

import webview
from webview.dom import DOMEventHandler

import core
import denoise
import instagram
import raw as rawfile
import subject
import updates
from models import ModelError

APP_NAME = "Aperture"
APP_VERSION = "6.7"

UI_DIR = Path(core.resource_path("ui"))
LOCALES_DIR = Path(core.resource_path("locales"))

PREVIEW_MAX = 1100      # px, long side of the photo in live previews while something moves; at rest the page asks for what its screen shows
PREVIEW_BEST = 2000
SHEET_MAX = 900         # px, long side of the finished exports shown by the print animation
RENDER_KEYS = ("ratio", "format", "backdrop", "postcard", "stamped", "selected_details", "detail_font", "font_size_bottom", "font_size_left",
               "add_border", "padding_percent", "compress")   # settings the page may preview before saving
VIEWER_MAX = 2600       # px, long side of the full-screen viewer image
EXPORT_WORKERS = 4      # parallel full-size renders (~250 MB each at 20 MP)
THUMB_CACHE_MAX = 8000  # files kept in the on-disk thumbnail cache (pruned to 3/4 at startup)
FOLDER_POLL_S = 1.5
SD_POLL_S = 2.5
MAX_UPLOAD = 400 << 20   # bytes, largest picture the page may send back (a full-size export is ~62 MB)


def font_display_name(font_file):
    """'RobotoCondensed.ttf' -> 'Roboto Condensed', 'Kanit-Black.ttf' -> 'Kanit Black'."""
    import re
    stem = Path(font_file).stem.replace("-", " ").replace("_", " ")
    return re.sub(r"(?<=[a-z])(?=[A-Z])", " ", stem).replace("  ", " ")


# ----------------------------------------------------------------------
# Local media server
# ----------------------------------------------------------------------

class LRUBytes:
    def __init__(self, limit):
        self.limit = limit
        self._data = OrderedDict()
        self._lock = threading.Lock()

    def get(self, key):
        with self._lock:
            value = self._data.get(key)
            if value is not None:
                self._data.move_to_end(key)
            return value

    def put(self, key, value):
        with self._lock:
            self._data[key] = value
            self._data.move_to_end(key)
            while len(self._data) > self.limit:
                self._data.popitem(last=False)


class MediaServer:
    """Serves the UI plus thumbnails/previews of local files on 127.0.0.1.

    File access requires a random per-run token, so other pages open in a browser
    can't use the server to read the user's pictures.
    """

    def __init__(self):
        self.token = secrets.token_urlsafe(24)
        self.thumbs = LRUBytes(1500)
        self.views = LRUBytes(16)
        self.previews = LRUBytes(16)
        self.sheets = LRUBytes(8)     # separate, so a big batch can't push out the canvas preview
        self.on_screen = None         # the photo AI Denoise is wanted for on screen
        self.notify = lambda name, payload: None      # sends the page an event; set by Api
        server = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_GET(self):
                self._answer(server.handle)

            def do_POST(self):
                self._answer(server.receive)

            def _answer(self, handle):
                try:
                    handle(self)
                except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
                    pass
                except Exception as e:
                    core.debug(f"media server error: {e}")
                    try:
                        self.send_error(500)
                    except Exception:
                        pass

        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.httpd.daemon_threads = True
        self.port = self.httpd.server_address[1]
        threading.Thread(target=self.httpd.serve_forever, daemon=True, name="media-server").start()

    @property
    def base_url(self):
        return f"http://127.0.0.1:{self.port}"

    # URLs handed to the page
    def thumb_url(self, path, mtime, size, px=360, edited_at=0):
        version = f"{int(mtime)}-{size}" + (f"-{int(edited_at * 1000)}" if edited_at else "")
        return f"/thumb?t={self.token}&s={px}&v={version}&p={quote(str(path))}"

    def view_url(self, path, mtime, size):
        # The page appends &s=<px> to ask for the size it will actually show.
        return f"/view?t={self.token}&v={int(mtime)}-{size}&p={quote(str(path))}"

    # On-disk thumbnail cache: decoding a camera JPEG costs ~70 ms even at 1/8 scale,
    # so each thumbnail is made once and reused across views and launches.
    @staticmethod
    def thumb_cache_dir():
        return Path(core.SETTINGS_DIR) / "thumbs"

    # Edited RAWs show their edits in the list: the page draws a small copy after each change.
    @staticmethod
    def developed_thumb(path):
        digest = hashlib.sha1(os.path.normcase(str(path)).encode("utf-8")).hexdigest()
        return Path(core.SETTINGS_DIR) / "developed" / f"{digest}.jpg"

    def raw_thumb_url(self, path, mtime, size, edited_at):
        """Thumbnail of a NEF: with its edits when a drawing of them exists, else as the camera saw it."""
        try:
            drawn = self.developed_thumb(path).stat().st_mtime if edited_at else 0
        except OSError:
            drawn = 0
        return self.thumb_url(path, mtime, size, edited_at=drawn)

    def _thumb_bytes(self, path, version, px):
        if version.count("-") == 2:              # mtime-size-drawn: see raw_thumb_url
            try:
                return self.developed_thumb(path).read_bytes()
            except OSError:
                pass
        digest = hashlib.sha1(f"{os.path.normcase(str(path))}|{version}|{px}".encode("utf-8")).hexdigest()
        cached = self.thumb_cache_dir() / digest[:2] / f"{digest}.jpg"
        try:
            return cached.read_bytes()
        except OSError:
            pass
        body = core.encode_jpeg(core.make_thumbnail(path, px), quality=82)
        try:
            cached.parent.mkdir(parents=True, exist_ok=True)
            tmp = cached.with_name(f"{digest}.{threading.get_ident()}.tmp")
            tmp.write_bytes(body)
            os.replace(tmp, cached)
        except OSError:
            pass
        return body

    def prune_thumb_cache(self, limit=THUMB_CACHE_MAX):
        """Drop the oldest cached thumbnails once the cache holds more than limit files."""
        files = []
        try:
            with os.scandir(self.thumb_cache_dir()) as buckets:
                for bucket in buckets:
                    if bucket.is_dir():
                        with os.scandir(bucket.path) as entries:
                            files.extend((e.stat().st_mtime, e.path) for e in entries if e.is_file())
        except OSError:
            return 0
        if len(files) <= limit:
            return 0
        files.sort()
        doomed = files[:len(files) - limit * 3 // 4]
        for _, file in doomed:
            try:
                os.remove(file)
            except OSError:
                pass
        return len(doomed)

    def preview_url(self, key):
        return f"/preview?t={self.token}&k={key}"

    # Request handling
    @staticmethod
    def _send(handler, body, content_type, cache=False):
        handler.send_response(200)
        handler.send_header("X-Content-Type-Options", "nosniff")
        handler.send_header("Content-Type", content_type)
        handler.send_header("Content-Length", str(len(body)))
        handler.send_header("Cache-Control", "max-age=31536000, immutable" if cache else "no-store")
        handler.end_headers()
        handler.wfile.write(body)

    def _static(self, handler, base_dir, rel_path, content_type=None):
        base = base_dir.resolve()
        target = (base / rel_path).resolve()
        if base not in target.parents or not target.is_file():
            handler.send_error(404)
            return
        types = {".html": "text/html; charset=utf-8", ".css": "text/css; charset=utf-8",
                 ".js": "text/javascript; charset=utf-8", ".json": "application/json; charset=utf-8",
                 ".svg": "image/svg+xml", ".png": "image/png", ".ttf": "font/ttf", ".otf": "font/otf"}
        body = target.read_bytes()
        if target.name == "index.html":
            body = body.replace(b"__APERTURE_TOKEN__", self.token.encode())
        self._send(handler, body, content_type or types.get(target.suffix.lower(), "application/octet-stream"),
                          cache=target.suffix.lower() in core.FONT_EXTENSIONS)

    def handle(self, handler):
        url = urlparse(handler.path)
        query = parse_qs(url.query)
        route = url.path
        if route in ("/", "/index.html"):
            return self._static(handler, UI_DIR, "index.html")
        if route.startswith("/ui/"):
            return self._static(handler, UI_DIR, route[len("/ui/"):])
        if route.startswith("/locales/"):
            return self._static(handler, LOCALES_DIR, route[len("/locales/"):])
        if route.startswith("/fonts/"):
            name = unquote(route[len("/fonts/"):])
            if name not in core.DETAIL_FONTS:
                handler.send_error(404)
                return
            return self._static(handler, core.font_path(name).parent, name)

        if query.get("t", [""])[0] != self.token:
            handler.send_error(403)
            return
        if route == "/preview":
            key = query.get("k", [""])[0]
            body = self.previews.get(key) or self.sheets.get(key)
            if body is None:
                handler.send_error(404)
                return
            return self._send(handler, body, "image/jpeg")

        path = Path(query.get("p", [""])[0])
        if path.suffix.lower() not in core.IMAGE_EXTENSIONS + core.RAW_EXTENSIONS or not path.is_file():
            handler.send_error(404)
            return
        if route == "/raw":                      # sensor pixels for Develop: 16-bit RGB, see raw.describe()
            full, ai = query.get("s", [""])[0] == "full", query.get("ai", [""])[0]
            if ai:
                return self._send_clean(handler, path, full, on_screen=ai == "screen")
            body = rawfile.load_full(path) if full else rawfile.load_half(path)[1]
            return self._send(handler, body, "application/octet-stream")
        if route == "/subject":                  # where the subject is, when that is already known: see subject.py
            return self._send(handler, subject.kept(path) or b"", "application/octet-stream")
        version = query.get("v", [""])[0]
        if route == "/thumb":
            px = max(64, min(1024, int(query.get("s", ["360"])[0] or 360)))
            key = (str(path), version, px)
            body = self.thumbs.get(key)
            if body is None:
                body = self._thumb_bytes(path, version, px)
                self.thumbs.put(key, body)
            return self._send(handler, body, "image/jpeg", cache=True)
        if route == "/view":
            px = max(400, min(VIEWER_MAX, int(query.get("s", [str(VIEWER_MAX)])[0] or VIEWER_MAX)))
            key = (str(path), version, px)
            body = self.views.get(key)
            if body is None:
                image = core.open_image_upright(path, max_side=px)
                image.thumbnail((px, px), core.Image.Resampling.LANCZOS)
                body = core.encode_jpeg(image, quality=90)
                self.views.put(key, body)
            return self._send(handler, body, "image/jpeg", cache=True)
        handler.send_error(404)

    def _send_clean(self, handler, path, full, on_screen):
        """A photo's pixels without their noise (denoise.py), or JSON: {"error"}, or {"stopped"} when another photo is on
        screen by now."""
        told = [time.monotonic()]

        def progress(percent):
            if on_screen and time.monotonic() - told[0] > 0.2:
                told[0] = time.monotonic()
                self.notify("denoise", {"path": str(path), "percent": percent})
        if on_screen:
            self.on_screen = str(path)
        try:
            pixels = denoise.clean(path, progress, lambda: on_screen and self.on_screen != str(path))
            if pixels is None:
                result = {"stopped": True}
            else:
                return self._send(handler, (pixels if full else denoise.halved(pixels)).data.cast("B"), "application/octet-stream")
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
            raise
        except Exception as e:                   # onnxruntime has error types of its own
            traceback.print_exc()
            result = {"error": str(e)}
        self._send(handler, json.dumps(result).encode("utf-8"), "application/json; charset=utf-8")

    def receive(self, handler):
        """Pictures developed by the page: /developed (an export, raw RGB), /drawn (a list thumbnail, JPEG) and /subject (a small
        upright copy, raw RGB, to find the subject in)."""
        url = urlparse(handler.path)
        query = parse_qs(url.query)
        if query.get("t", [""])[0] != self.token:
            handler.send_error(403)
            return
        length = int(handler.headers.get("Content-Length") or 0)
        path = Path(query.get("p", [""])[0])
        if not 0 < length <= MAX_UPLOAD or not core.is_raw(path) or not path.is_file():
            handler.send_error(400)
            return
        body = handler.rfile.read(length)
        if len(body) != length:
            return
        result = {}
        try:
            if url.path == "/developed":
                if core.APP_ROOT_DIR is None:
                    raise rawfile.RawError("the photo folder is not available")
                width, height = int(query["w"][0]), int(query["h"][0])
                result["path"] = str(rawfile.save_export(path, body, width, height, core.get_edited_dir()))
            elif url.path == "/subject":
                width, height, turns = (int(query[k][0]) for k in ("w", "h", "turns"))
                if len(body) != width * height * 3:
                    raise ValueError("incomplete picture data")
                return self._send(handler, subject.look(path, body, width, height, turns), "application/octet-stream")
            elif url.path == "/drawn" and body[:2] == b"\xff\xd8":
                target = self.developed_thumb(path)
                target.parent.mkdir(parents=True, exist_ok=True)
                partial = target.with_name(f"{target.name}.{threading.get_ident()}.part")
                partial.write_bytes(body)
                os.replace(partial, target)
                stat = path.stat()
                result["thumb"] = self.raw_thumb_url(path, stat.st_mtime, stat.st_size, 1)
            else:
                handler.send_error(404)
                return
        except (rawfile.RawError, ModelError, OSError, KeyError, ValueError) as e:
            traceback.print_exc()
            result = {"error": str(e)}
        except Exception as e:                   # onnxruntime has error types of its own
            if url.path != "/subject":
                raise
            traceback.print_exc()
            result = {"error": str(e)}
        self._send(handler, json.dumps(result).encode("utf-8"), "application/json; charset=utf-8")


# ----------------------------------------------------------------------
# Window helpers (Windows)
# ----------------------------------------------------------------------

def set_title_bar_colors(hwnd, dark, caption_hex=None):
    """Match the native title bar to the page (dark mode + caption colour on Windows 11)."""
    if sys.platform != "win32" or not hwnd:
        return
    try:
        dwm = ct.windll.dwmapi
        value = ct.c_int(1 if dark else 0)
        dwm.DwmSetWindowAttribute(ct.c_void_p(hwnd), 20, ct.byref(value), ct.sizeof(value))  # immersive dark mode
        if caption_hex:
            r, g, b = (int(caption_hex.lstrip("#")[i:i + 2], 16) for i in (0, 2, 4))
            color = ct.c_int(r | (g << 8) | (b << 16))  # COLORREF 0x00BBGGRR
            dwm.DwmSetWindowAttribute(ct.c_void_p(hwnd), 35, ct.byref(color), ct.sizeof(color))  # caption colour
    except Exception as e:
        core.debug(f"title bar colour failed: {e}")


def ask_yes_no(hwnd, title, text):
    if sys.platform != "win32":
        return True
    MB_YESNO, MB_ICONWARNING, MB_DEFBUTTON2, IDYES = 0x4, 0x30, 0x100, 6
    return ct.windll.user32.MessageBoxW(hwnd or None, text, title, MB_YESNO | MB_ICONWARNING | MB_DEFBUTTON2) == IDYES


def open_in_shell(path):
    os.startfile(str(path))  # nosec - opens a local file/folder chosen in the app


def reveal_in_explorer(path):
    path = Path(path)
    if sys.platform == "win32" and path.exists():
        subprocess.Popen(f'explorer /select,"{path}"')  # nosec - fixed command, quoted local path
    else:
        open_in_shell(path.parent if path.is_file() else path)


# ----------------------------------------------------------------------
# API exposed to the page as window.pywebview.api
# ----------------------------------------------------------------------

class Api:
    """Every public method is callable from JavaScript and returns JSON-friendly data.

    pywebview calls each method on its own thread, so shared state is guarded by locks.
    (Attributes are private: pywebview would otherwise try to expose them to the page.)
    """

    def __init__(self, server, settings):
        self._server = server
        server.notify = self._emit
        self._settings = settings
        self._settings_lock = threading.RLock()
        self._window = None
        self._hwnd = None
        self._task = None
        self._task_lock = threading.Lock()
        self._cancel = threading.Event()
        self._dropped = []
        self._update = None                      # the new version found on GitHub
        self._update_cancel = None               # Event, while it is being downloaded
        self._updated = False                    # this start follows an update
        self._model_cancel = {}                  # name -> Event, for the AI models being downloaded
        self._preview_lock = threading.Lock()   # one preview render at a time...
        self._preview_gen = 0                   # ...and only the newest request is rendered
        self._preview_gen_lock = threading.Lock()
        self._prefetch_queue = []                # (photo to decode ahead, whether to take its noise out as well)
        self._prefetch_gen = 0                   # counts the requests, so that slow work for an older one can stop
        self._preview_px = PREVIEW_MAX           # size of the last preview at rest, for decoding ahead
        self._prefetch_cv = threading.Condition()
        threading.Thread(target=self._prefetch_worker, daemon=True, name="prefetch").start()
        self._normal_geometry = None
        self._maximized = False

    # --- plumbing -------------------------------------------------------
    def _emit(self, name, payload=None):
        window = self._window
        if window is None:
            return
        script = f"window.Aperture && window.Aperture.onEvent({json.dumps(name)}, {json.dumps(payload, default=str)})"
        try:
            window.evaluate_js(script)
        except Exception as e:
            core.debug(f"emit {name} failed: {e}")

    def _save(self):
        with self._settings_lock:
            try:
                core.save_settings(self._settings)
            except Exception as e:
                print(f"Error saving settings: {e}")

    def _paths(self):
        ok = core.APP_ROOT_DIR is not None
        edited = core.get_edited_dir()
        return {
            "root": str(core.APP_ROOT_DIR) if ok else "",
            "root_ok": ok,
            "edited": str(edited) if ok else "",
            "exports": str(core.OUTPUT_DIR) if ok else "",
            "develop": str(core.NEF_DIR) if ok else "",
        }

    def _items(self, entries, exported=None):
        items = []
        for e in entries:
            item = {
                "path": e["path"], "name": e["name"], "stem": e["stem"], "size": e["size"], "mtime": e["mtime"],
                "thumb": self._server.thumb_url(e["path"], e["mtime"], e["size"]),
                "view": self._server.view_url(e["path"], e["mtime"], e["size"]),
            }
            if exported is not None:
                item["exported"] = exported.get(e["stem"], [])
            if "edited_at" in e:                 # a RAW file
                item.update(edited=bool(e["edited_at"]), done=e["done"], flagged=e["flagged"], todo=e["todo"],
                            thumb=self._server.raw_thumb_url(e["path"], e["mtime"], e["size"], e["edited_at"]))
            items.append(item)
        return items

    def _fonts(self):
        return [{"file": f, "name": font_display_name(f)} for f in core.DETAIL_FONTS]

    def _busy(self):
        return self._task is not None

    def _run_task(self, kind, work):
        """Run work(report) on a thread; stream progress and the result to the page."""
        with self._task_lock:
            if self._task is not None:
                return {"busy": True, "task": self._task}
            self._task = kind
            self._cancel.clear()

        def report(done, total, name="", fraction=None, **extra):
            if fraction is None:
                fraction = done / total if total else 0
            self._emit("task", {"kind": kind, "phase": "progress", "done": done, "total": total,
                                "name": name, "fraction": max(0.0, min(1.0, fraction)), **extra})

        def runner():
            result, error = None, None
            try:
                result = work(report)
            except Exception as e:
                traceback.print_exc()
                error = str(e)
            finally:
                with self._task_lock:
                    self._task = None
            self._emit("task", {"kind": kind, "phase": "done", "result": result, "error": error})

        threading.Thread(target=runner, daemon=True, name=f"task-{kind}").start()
        return {"started": True}

    # --- startup / settings ---------------------------------------------
    def bootstrap(self):
        with self._settings_lock:
            settings = json.loads(json.dumps(self._settings))
        settings.pop("window", None)
        threading.Thread(target=updates.tidy, daemon=True, name="tidy-update").start()
        updated, self._updated = self._updated, False
        return {
            "version": APP_VERSION,
            "updated": updated,
            "settings": settings,
            "paths": self._paths(),
            "fonts": self._fonts(),
            "ratios": list(core.RATIO_VALUES),
            "formats": list(core.FORMAT_SUFFIXES),
            "postcards": list(core.formats.POSTCARDS),
            "detail_keys": core.DETAIL_KEYS,
            "presets": rawfile.load_presets(core.SETTINGS_DIR / "presets.json"),
            "token": self._server.token,
            "busy": self._task,
            "dropped": self._dropped,
            "instagram": instagram.account(),
        }

    def update_settings(self, patch):
        if not isinstance(patch, dict):
            return None
        with self._settings_lock:
            merged = dict(self._settings)
            for key, value in patch.items():
                if key == "selected_details" and isinstance(value, dict):
                    merged["selected_details"] = {**merged["selected_details"], **value}
                elif key not in ("root_dir", "window", "lineup", "posted"):
                    merged[key] = value
            window = merged.get("window")
            self._settings = core.normalize_settings(merged)
            self._settings["window"] = window
            self._save()
            settings = dict(self._settings)
        settings.pop("window", None)
        return settings

    def choose_root_folder(self):
        if self._window is None:
            return None
        start = core.APP_ROOT_DIR or Path.home() / "Pictures"
        result = self._window.create_file_dialog(webview.FileDialog.FOLDER, directory=str(start))
        if not result:
            return None
        return self.set_root_folder(result[0] if isinstance(result, (list, tuple)) else result)

    def set_root_folder(self, folder):
        ok = core.apply_root_dir(str(folder))
        if ok:
            with self._settings_lock:
                self._settings["root_dir"] = str(folder)
                self._save()
        return {"ok": ok, "paths": self._paths()}

    def import_fonts(self, filter_label="Fonts"):
        """Pick TTF/OTF files and add them to the stamp fonts. Returns None when cancelled."""
        if self._window is None:
            return None
        pattern = ";".join(f"*{ext}" for ext in core.FONT_EXTENSIONS)
        files = self._window.create_file_dialog(webview.FileDialog.OPEN, allow_multiple=True,
                                                file_types=(f"{filter_label} ({pattern})",))
        if not files:
            return None
        imported, failures = [], []
        for file in files:
            try:
                name = core.import_font(file)
                if name not in imported:
                    imported.append(name)
            except (OSError, ValueError) as e:
                core.debug(f"font import failed for {file}: {e}")
                failures.append(Path(file).name)
        return {"fonts": self._fonts(), "imported": imported, "failures": failures}

    def set_appearance(self, dark, caption_hex=None):
        set_title_bar_colors(self._hwnd, bool(dark), caption_hex)
        return True

    # --- library ----------------------------------------------------------
    def list_view(self, view):
        """Photos for a sidebar section: develop | edited | exports | dropped."""
        if view == "dropped":
            entries = []
            for p in self._dropped:
                path = Path(p)
                try:
                    stat = path.stat()
                except OSError:
                    continue
                entries.append({"path": str(path), "name": path.name, "stem": path.stem,
                                "size": stat.st_size, "mtime": stat.st_mtime})
            stems = [e["stem"] for e in entries]
            exported = core.exported_ratios(stems) if core.APP_ROOT_DIR else {}
            return {"items": self._items(entries, exported=exported), "folder": "", "exists": True}
        if core.APP_ROOT_DIR is None:
            return {"items": [], "folder": "", "exists": False}
        if view == "edited":
            folder = core.get_edited_dir()
            entries = core.list_photos(folder)
            exported = core.exported_ratios([e["stem"] for e in entries])
            return {"items": self._items(entries, exported=exported), "folder": str(folder), "exists": folder.is_dir()}
        if view == "exports":
            folder = core.OUTPUT_DIR
            entries = core.list_photos(folder, newest_first_by="mtime")
            return {"items": self._items(entries), "folder": str(folder), "exists": folder.is_dir()}
        if view == "develop":
            folder = core.NEF_DIR
            return {"items": self._items(core.list_raws()), "folder": str(folder), "exists": folder.is_dir()}
        return {"items": [], "folder": "", "exists": False}

    def set_lineup(self, names):
        """Remember which exports are picked for posting, in order."""
        with self._settings_lock:
            self._settings["lineup"] = core.normalize_settings({"lineup": names})["lineup"]
            self._save()
        return True

    def save_lineup(self, names):
        folder, count, failures = core.save_lineup([str(n) for n in names or []])
        return {"folder": str(folder), "count": count, "failures": failures}

    def photo_gear(self, names):
        """The cameras and lenses behind these finished photos, for the description of a post."""
        return core.photo_gear([core.OUTPUT_DIR / name for name in names or [] if Path(name).name == name] if core.APP_ROOT_DIR else [])

    def instagram(self, action="state", values=None):
        """The account posts go to. action: "state", "connect" (values: token, cloud, key, secret), "disconnect" or "open" (values:
        a name from instagram.PAGES, or the address of a post)."""
        if action == "connect":
            try:
                return {"account": instagram.connect(**{name: (values or {}).get(name) for name in ("token", "cloud", "key", "secret")})}
            except (instagram.PostError, OSError) as e:
                return {"error": str(e)}
        if action == "disconnect":
            instagram.disconnect()
        elif action == "open":
            page = instagram.PAGES.get(values) or (values if str(values).startswith("https://www.instagram.com/") else None)
            if page:
                open_in_shell(page)
        return {"account": instagram.account()}

    def publish(self, names, caption=""):
        """Post finished photos to Instagram, in this order. Progress and result follow as "task" events."""
        files = [core.OUTPUT_DIR / name for name in names or [] if Path(name).name == name] if core.APP_ROOT_DIR else []
        if not files or len(files) != len(names):
            return {"error": "no_files"}

        def work(report):
            try:
                result = instagram.publish(files, str(caption), report, self._cancel.is_set)
            except instagram.Stopped:
                return {"stopped": True}
            except instagram.PostError as e:
                if e.reconnect:
                    instagram.expire()
                return {"failed": str(e), "reconnect": e.reconnect}
            with self._settings_lock:
                self._settings["posted"] = [{"names": list(names), "at": time.time(), "link": result["link"]}, *self._settings["posted"]][:core.MAX_POSTED]
                self._save()
                posted = self._settings["posted"]
            return {**result, "names": list(names), "caption": caption, "posted": posted}
        return self._run_task("publish", work)

    def counts(self):
        if core.APP_ROOT_DIR is None:
            return {"edited": 0, "exports": 0, "develop": 0, "dropped": len(self._dropped)}
        return {
            "edited": len(core.list_files_with_ext(core.get_edited_dir(), core.IMAGE_EXTENSIONS)),
            "exports": len(core.list_files_with_ext(core.OUTPUT_DIR, core.IMAGE_EXTENSIONS)),
            "develop": len(core.list_files_with_ext(core.NEF_DIR, core.RAW_EXTENSIONS)),
            "dropped": len(self._dropped),
        }

    def clear_dropped(self):
        self._dropped = []
        return True

    def remove_dropped(self, paths):
        gone = set(paths or [])
        self._dropped = [p for p in self._dropped if p not in gone]
        return len(self._dropped)

    def add_dropped(self, paths):
        files = [str(p) for p in core.expand_dropped_paths(paths or [])]
        # Dedupe within the drop too (a file plus its folder); Windows paths ignore case.
        known = {os.path.normcase(p) for p in self._dropped}
        for path in files:
            key = os.path.normcase(path)
            if key not in known:
                known.add(key)
                self._dropped.append(path)
        return len(files)

    def photo_details(self, path):
        details = core.get_photo_details(Path(path))
        return {k: ("" if v == "N/A" else v) for k, v in details.items()}

    def open_folder(self, kind):
        paths = self._paths()
        folder = paths.get(kind)
        if not folder:
            return False
        Path(folder).mkdir(parents=True, exist_ok=True)
        open_in_shell(folder)
        return True

    def open_file(self, path):
        if Path(path).exists():
            open_in_shell(path)
            return True
        return False

    def reveal(self, path):
        reveal_in_explorer(path)
        return True

    def delete_photos(self, view, paths, permanent=False):
        """Recycle photos; a RAW file takes its edits and the camera's JPG of the same shot along."""
        targets = [Path(p) for p in paths]
        if view == "develop":
            targets += core.raw_companions(targets)
        if view == "dropped":
            return {"ok": False, "removed": 0, "failures": ["Dropped files are not deleted from here"]}
        ok, removed, failures = core.remove_files(targets, permanent=bool(permanent))
        if view == "develop":                    # count photos, not the files that went along
            gone = [p for p in paths if not Path(p).exists()]
            removed = len(gone)
            for p in gone:
                self._server.developed_thumb(p).unlink(missing_ok=True)
            for kind in rawfile.MARK_FILES:      # the camera reuses numbers: a new photo mustn't inherit an old flag
                self.set_marks(kind, gone, False)
        return {"ok": ok, "removed": removed, "failures": failures}

    # --- develop (RAW) ----------------------------------------------------
    def open_raw(self, path):
        """What the page needs to develop a photo; the pixels follow from /raw."""
        try:
            return rawfile.describe(path)
        except (rawfile.RawError, OSError) as e:
            return {"error": str(e)}

    def prefetch_raws(self, paths):
        """Decode the photos the user is likely to open next."""
        with self._prefetch_cv:
            paths = [p for p in (paths or [])[:3] if isinstance(p, str)]
            self._prefetch_queue = [(p, False) for p in paths] + [(p, True) for p in paths[:1]]      # (slow: only the likeliest one)
            self._prefetch_gen += 1
            self._prefetch_cv.notify()

    def save_edits(self, path, edits):
        try:
            if not Path(path).is_file():         # deleted meanwhile: don't leave edits behind for nothing
                return {"edits": {}}
            kept = rawfile.save_edits(path, edits)
            if not kept:
                self._server.developed_thumb(path).unlink(missing_ok=True)
            return {"edits": kept}
        except OSError as e:
            return {"error": str(e)}

    def set_marks(self, kind, paths, on):
        """kind: "flagged" or "todo"."""
        try:
            rawfile.set_marks([p for p in paths or [] if core.is_raw(p)], kind, bool(on))
            return {"ok": True}
        except (rawfile.RawError, OSError) as e:
            return {"error": str(e)}

    def save_presets(self, presets):
        try:
            return {"presets": rawfile.save_presets(core.SETTINGS_DIR / "presets.json", presets)}
        except OSError as e:
            return {"error": str(e)}

    def paste_edits(self, paths, edits, merge=False):
        """Give several photos the same edits (each keeps its own crop). merge: only change what the edits mention (presets)."""
        failures = []
        for path in paths or []:
            try:
                rawfile.paste_edits(path, edits, bool(merge))
            except (rawfile.RawError, OSError) as e:
                failures.append(f"{Path(path).name}: {e}")
        return {"failures": failures}

    def ai_model(self, name, action="state"):
        """The models behind subject masks and AI Denoise. name: "subject" or "denoise". action: "state", "download" (progress
        follows as "model" events), "cancel" or "warm" (load it, so that the first result comes quickly)."""
        model = {"subject": subject, "denoise": denoise}[name].MODEL
        if action == "download" and name not in self._model_cancel and not model.ready:
            cancel = self._model_cancel[name] = threading.Event()

            def progress(done, total):
                if done * 100 // total != progress.last:
                    progress.last = done * 100 // total
                    self._emit("model", {"name": name, "percent": progress.last})
            progress.last = -1

            def work():
                result = {"name": name, "done": True}
                try:
                    result["ok"] = model.download(progress, cancel.is_set)
                except Exception as e:           # no connection, a full disk, a damaged download
                    traceback.print_exc()
                    result["error"] = str(e)
                del self._model_cancel[name]
                self._emit("model", result)
            threading.Thread(target=work, daemon=True, name=f"{name}-download").start()
        elif action == "cancel" and name in self._model_cancel:
            self._model_cancel[name].set()
        elif action == "warm" and model.ready:
            def warm():
                try:
                    model.warm_up()
                except Exception as e:           # reported when a result is asked for
                    core.debug(f"{model.file}: {e}")
            threading.Thread(target=warm, daemon=True, name=f"{name}-warm").start()
        return {"ready": model.ready, "downloading": name in self._model_cancel, "mb": round(model.size / 1e6)}

    def update(self, action="check"):
        """New versions of Aperture. action: "check" (ask GitHub), "download" (progress follows as "update" events), "cancel",
        "restart" (into the downloaded version) or "page" (open the downloads on GitHub)."""
        if action == "check":
            try:
                found = self._update = updates.find(APP_VERSION)
            except Exception as e:               # no connection, or an answer that makes no sense
                core.debug(f"update check: {e}")
                return {"error": str(e)}
            return {"found": found and {"version": found["version"], "notes": found["notes"], "mb": round(found["size"] / 1e6)},
                    "installable": updates.installable()}
        if action == "download" and self._update and self._update_cancel is None:
            found, cancel = self._update, threading.Event()
            self._update_cancel = cancel

            def progress(done, total):
                if done * 100 // total != progress.last:
                    progress.last = done * 100 // total
                    self._emit("update", {"percent": progress.last})
            progress.last = -1

            def work():
                result = {"done": True}
                try:
                    result["ok"] = updates.download(found, APP_VERSION, progress, cancel.is_set)
                except Exception as e:           # no connection, a full disk, a damaged download
                    traceback.print_exc()
                    result["error"] = str(e)
                self._update_cancel = None
                self._emit("update", result)
            threading.Thread(target=work, daemon=True, name="update-download").start()
        elif action == "cancel" and self._update_cancel:
            self._update_cancel.set()
        elif action == "restart" and self._update:
            if self._task is not None:
                return {"busy": True}
            try:
                updates.switch(self._update, APP_VERSION)
            except OSError as e:
                return {"error": str(e)}
            threading.Timer(0.2, self._window.destroy).start()       # after this call has returned to the page
        elif action == "page":
            open_in_shell(updates.PAGE)
        return {}

    def begin_develop_export(self):
        """Exports are drawn by the page; claiming the task slot keeps imports out and the window open meanwhile."""
        if core.APP_ROOT_DIR is None:
            return {"error": "no_root"}
        with self._task_lock:
            if self._task is not None:
                return {"busy": True}
            self._task = "develop"
        return {"started": True}

    def end_develop_export(self):
        with self._task_lock:
            if self._task == "develop":
                self._task = None
        return True

    # --- rendering --------------------------------------------------------
    def _render_settings(self, title, overrides=None):
        """Render settings from the saved ones, with values the page hasn't saved yet on top."""
        with self._settings_lock:
            settings = self._settings
            if isinstance(overrides, dict):
                settings = core.normalize_settings({**settings, **{k: overrides[k] for k in RENDER_KEYS if k in overrides}})
            return core.build_render_settings(settings, title=title)

    def render_preview(self, kind, paths, title="", overrides=None, px=0):
        """Render a live preview, px long (0: the quick size). Requests superseded while waiting return {"stale": True}.

        pywebview runs each call on its own thread, so holding an arrow key would otherwise
        render every photo passed over, all at once, fighting for the CPU.
        """
        with self._preview_gen_lock:
            self._preview_gen += 1
            gen = self._preview_gen
        with self._preview_lock:
            if gen != self._preview_gen:
                return {"stale": True}
            if px:
                px = self._preview_px = max(PREVIEW_MAX, min(PREVIEW_BEST, int(px)))
            return self._render_preview(kind, paths, title, overrides, px or PREVIEW_MAX)

    def render_sample(self, path, title="", overrides=None):
        """Preview for the Settings page; unlike render_preview it never supersedes other requests."""
        with self._preview_lock:
            result = self._render_preview("frame", [path], title, overrides)
        return None if not result or "error" in result else result

    def prefetch_previews(self, paths):
        """Decode photos the user is likely to look at next into the preview source cache."""
        with self._prefetch_cv:
            self._prefetch_queue = [(p, False) for p in (paths or [])[:4] if isinstance(p, str)]
            self._prefetch_gen += 1
            self._prefetch_cv.notify()

    def _prefetch_worker(self):
        while True:
            with self._prefetch_cv:
                while not self._prefetch_queue:
                    self._prefetch_cv.wait()
                (path, clean), gen = self._prefetch_queue.pop(0), self._prefetch_gen
            if self._preview_lock.locked():      # a live preview is rendering: let it have the CPU
                threading.Event().wait(0.05)
            try:
                if clean:
                    if denoise.MODEL.ready and rawfile.load_edits(path).get("ai_denoise"):
                        denoise.clean(path, cancelled=lambda: gen != self._prefetch_gen and self._server.on_screen != path)
                elif core.is_raw(path):
                    rawfile.load_half(path)
                elif Path(path).is_file():
                    core.load_preview_source(path, self._preview_px)
            except Exception as e:
                core.debug(f"prefetch failed for {path}: {e}")

    def _render_preview(self, kind, paths, title, overrides=None, px=PREVIEW_MAX):
        paths = [Path(p) for p in paths or [] if Path(p).is_file()]
        if not paths or (kind == "stitch" and len(paths) < 2):
            return None
        settings = self._render_settings(title, overrides)
        layout = {}
        try:
            if kind == "stitch":
                image, out_path = core.render_stitch(paths, settings, max_size=PREVIEW_MAX // 2 + 200 if px == PREVIEW_MAX else min(px, 1400))
            else:
                image, out_path = core.render_ratio_image(paths[0], settings, max_size=px, layout=layout)
        except Exception as e:
            return {"error": str(e)}
        key = uuid.uuid4().hex
        self._server.previews.put(key, core.encode_jpeg(image, quality=88 if px == PREVIEW_MAX else 93))
        return {"url": self._server.preview_url(key), "width": image.width, "height": image.height,
                "name": out_path.name, "layout": layout}

    def _sheet_url(self, image):
        """A small copy of a finished export for the print animation (decoration: never fails the export)."""
        try:
            scale = min(1, SHEET_MAX / max(image.size))
            size = (max(1, round(image.width * scale)), max(1, round(image.height * scale)))
            key = uuid.uuid4().hex
            small = image.resize(size, core.Image.Resampling.BILINEAR, reducing_gap=1.5)
            self._server.sheets.put(key, core.encode_jpeg(small, quality=82))
            return self._server.preview_url(key)
        except Exception as e:
            core.debug(f"print sheet failed: {e}")
            return None

    def export(self, kind, paths, title=""):
        if core.APP_ROOT_DIR is None:
            return {"error": "no_root"}
        files = [Path(p) for p in paths or [] if Path(p).is_file()]
        if not files:
            return {"error": "no_files"}
        if kind == "stitch" and len(files) < 2:
            return {"error": "need_two"}
        settings = self._render_settings(title)
        if settings["include_details"] and title.strip():
            with self._settings_lock:
                core.remember_title(self._settings, title)
                self._save()
        settings["output_dir"].mkdir(parents=True, exist_ok=True)

        def work(report):
            outputs, failures = [], []
            if kind == "stitch":
                report(0, 1, files[0].name)
                image, out_path = core.render_stitch(files, settings)
                core.save_jpeg_with_metadata(image, out_path, files[0])
                outputs.append(str(out_path))
                report(1, 1)
            else:
                outputs = self._export_frames(files, settings, report, failures)
            return {"outputs": outputs, "failures": failures, "cancelled": self._cancel.is_set()}

        started = self._run_task("export", work)
        with self._settings_lock:
            started["recent_titles"] = list(self._settings["recent_titles"])
        return started

    def _export_frames(self, files, settings, report, failures):
        """Render and save framed copies on a few worker threads (Pillow releases the GIL while
        decoding, resizing and encoding). Outputs keep the input order; cancelling stops new work."""
        def export_one(file):
            image, out_path = core.render_ratio_image(file, settings)
            core.save_jpeg_with_metadata(image, out_path, file)
            return str(out_path), self._sheet_url(image) if show_sheets else None

        show_sheets = self._settings["print_effects"]
        total = len(files)
        workers = max(1, min(EXPORT_WORKERS, (os.cpu_count() or 2) // 2, total))
        results = [None] * total
        queue = iter(enumerate(files))
        pending = {}
        done = 0
        report(0, total, files[0].name)
        with ThreadPoolExecutor(max_workers=workers) as pool:
            def submit_next():
                if self._cancel.is_set():
                    return
                item = next(queue, None)
                if item is not None:
                    pending[pool.submit(export_one, item[1])] = item
            for _ in range(workers + 1):         # a little lookahead, never the whole batch in memory
                submit_next()
            while pending:
                finished, _ = futures_wait(pending, return_when=FIRST_COMPLETED)
                for future in finished:
                    index, file = pending.pop(future)
                    sheet = None
                    try:
                        results[index], sheet = future.result()
                    except Exception as e:
                        traceback.print_exc()
                        failures.append(f"{file.name}: {e}")
                    done += 1
                    report(done, total, file.name, sheet=sheet)
                    submit_next()
        report(total, total)
        return [r for r in results if r]

    def cancel_task(self):
        self._cancel.set()
        return True

    # --- metadata ---------------------------------------------------------
    def read_metadata(self, paths):
        return {p: self.photo_details(p) for p in paths or []}

    def write_metadata(self, edits):
        """edits: [{path, values, original}] - only fields that differ from original are written."""
        files_written = fields_written = 0
        errors = []
        for edit in edits or []:
            path = Path(edit.get("path", ""))
            try:
                count = core.write_image_metadata(path, edit.get("values") or {}, original_values=edit.get("original") or {})
                if count:
                    files_written += 1
                    fields_written += count
            except Exception as e:
                errors.append({"name": path.name, "message": str(e)})
        return {"files": files_written, "fields": fields_written, "errors": errors}

    def geocode(self, address):
        try:
            result = core.geocode(address)
        except Exception as e:
            core.debug(f"geocode failed: {e}")
            result = None
        return list(result) if result else None

    # --- import from SD card ------------------------------------------------
    def sd_status(self):
        card = core.find_sd_card_folder()
        status = {"connected": card is not None, "path": str(card) if card else "",
                  "expected": f"DCIM\\{core.SD_CARD_PATH.name}", "root_ok": core.APP_ROOT_DIR is not None}
        if card is not None and core.APP_ROOT_DIR is not None:
            try:
                plan = core.plan_transfer(card)
                status.update(photos=len(plan["nefs"]), jpg_only=plan["jpg_only"], bytes=plan["total_bytes"],
                              first=plan["first"], last=plan["last"], newest_local=plan["newest_local"])
            except OSError as e:
                status["error"] = str(e)
        return status

    def start_import(self):
        if core.APP_ROOT_DIR is None:
            return {"error": "no_root"}
        card = core.find_sd_card_folder()
        if card is None:
            return {"error": "no_card"}
        plan = core.plan_transfer(card)
        if not plan["nefs"]:
            return {"error": "nothing_new"}

        def work(report):
            previous = None

            def progress(index, total, copied, total_bytes, name):
                # Called as each file starts, so the one before it has just been copied.
                nonlocal previous
                extra = {}
                if previous:
                    copy = core.NEF_DIR / previous
                    try:
                        stat = copy.stat()
                        extra["photo"] = self._server.thumb_url(copy, stat.st_mtime, stat.st_size)
                    except OSError:
                        pass
                previous = name
                report(index, total, name, fraction=copied / total_bytes if total_bytes else 1, **extra)
            result = core.execute_transfer(plan, progress=progress, should_cancel=self._cancel.is_set)
            result.update(first=plan["first"], last=plan["last"], bytes=plan["total_bytes"])
            return result

        return self._run_task("import", work)

    # --- window events (called from Python, not the page) -------------------
    def _on_drop(self, event):
        try:
            files = event.get("dataTransfer", {}).get("files", [])
            paths = [f.get("pywebviewFullPath") for f in files if f.get("pywebviewFullPath")]
        except Exception:
            paths = []
        if not paths:
            return  # e.g. reordering rows inside the page, not files from Explorer
        added = self.add_dropped(paths)
        self._emit("dropped", {"added": added, "count": len(self._dropped)})

    def _track_geometry(self):
        window = self._window
        if window is None or self._maximized:
            return
        try:
            self._normal_geometry = {"x": int(window.x), "y": int(window.y),
                                     "width": int(window.width), "height": int(window.height)}
        except Exception:
            pass

    def _on_closing(self):
        if self._task is not None and not ask_yes_no(
                self._hwnd, "Quit Aperture?",
                "Photos are still being saved, imported or posted.\n"
                "Quitting now may leave it unfinished.\n\nQuit anyway?"):
            return False
        with self._settings_lock:
            if self._normal_geometry:
                self._settings["window"] = dict(self._normal_geometry, maximized=self._maximized)
            self._save()
        return True


# ----------------------------------------------------------------------
# Background watchers
# ----------------------------------------------------------------------

def watch_folders(api, stop):
    """Tell the page when photo folders change (debounced: the folder must be stable for one poll)."""
    seen, applied = {}, {}
    while not stop.wait(FOLDER_POLL_S):
        if core.APP_ROOT_DIR is None:
            continue
        folders = {
            "edited": (core.get_edited_dir(), core.IMAGE_EXTENSIONS),
            "exports": (core.OUTPUT_DIR, core.IMAGE_EXTENSIONS),
            "develop": (core.NEF_DIR, core.RAW_EXTENSIONS),
        }
        changed = []
        for name, (folder, exts) in folders.items():
            signature = (str(folder), core.folder_signature(folder, exts))
            if name not in applied:
                applied[name] = seen[name] = signature
                continue
            if signature == seen.get(name) and signature != applied[name]:
                applied[name] = signature
                changed.append(name)
            seen[name] = signature
        if changed:
            api._emit("folders", {"changed": changed})


def renew_instagram():
    """Keeps the account connected: its access token runs out 60 days after it was last renewed."""
    try:
        instagram.renew()
    except Exception as e:                       # offline: there are weeks left to try again
        core.debug(f"Instagram token: {e}")


def watch_sd_card(api, stop):
    last = None
    while not stop.wait(SD_POLL_S):
        try:
            card = core.find_sd_card_folder()
        except Exception:
            card = None
        current = str(card) if card else ""
        if current != last:
            last = current
            api._emit("sd", {"connected": bool(card), "path": current})


# ----------------------------------------------------------------------
# Entry point
# ----------------------------------------------------------------------

def initial_geometry(settings):
    window = settings.get("window") or {}
    width, height = window.get("width", 1360), window.get("height", 860)
    x, y = window.get("x"), window.get("y")
    if sys.platform == "win32" and x is not None:
        metrics = ct.windll.user32.GetSystemMetrics
        left, top, span_w, span_h = metrics(76), metrics(77), metrics(78), metrics(79)
        fits = (980 <= width <= span_w and 660 <= height <= span_h
                and left - 50 <= x <= left + span_w - 200 and top - 10 <= y <= top + span_h - 100)
        if not fits:
            x = y = None
            width, height = 1360, 860
    return {"width": width, "height": height, "x": x, "y": y, "maximized": bool(window.get("maximized"))}


def main():
    updated = updates.wait_for_previous()
    core.load_available_fonts()
    settings = core.load_settings()
    if settings["root_dir"] and not core.apply_root_dir(settings["root_dir"]):
        print(f"Saved root folder unavailable: {settings['root_dir']}")

    server = MediaServer()
    api = Api(server, settings)
    api._updated = updated
    geometry = initial_geometry(settings)
    window = webview.create_window(
        APP_NAME, url=f"{server.base_url}/", js_api=api,
        width=geometry["width"], height=geometry["height"], x=geometry["x"], y=geometry["y"],
        min_size=(980, 660), maximized=geometry["maximized"], background_color="#000000",
    )
    api._window = window
    stop = threading.Event()

    def on_shown():
        try:
            api._hwnd = int(window.native.Handle.ToInt64())
        except Exception:
            api._hwnd = None
        set_title_bar_colors(api._hwnd, True, "#1c1c1e")
        api._track_geometry()

    def on_loaded():
        try:
            window.dom.document.events.drop += DOMEventHandler(api._on_drop, True, True)
        except Exception as e:
            print(f"Drag and drop unavailable: {e}")

    def on_maximized():
        api._maximized = True

    def on_restored():
        api._maximized = False
        api._track_geometry()

    window.events.shown += on_shown
    window.events.loaded += on_loaded
    window.events.maximized += on_maximized
    window.events.restored += on_restored
    window.events.resized += lambda *a: api._track_geometry()
    window.events.moved += lambda *a: api._track_geometry()
    window.events.closing += api._on_closing
    window.events.closed += lambda: stop.set()

    def start_watchers():
        threading.Thread(target=server.prune_thumb_cache, daemon=True, name="prune-thumbs").start()
        threading.Thread(target=watch_folders, args=(api, stop), daemon=True, name="watch-folders").start()
        threading.Thread(target=watch_sd_card, args=(api, stop), daemon=True, name="watch-sd").start()
        threading.Thread(target=renew_instagram, daemon=True, name="renew-instagram").start()

    icon_path = Path(core.resource_path("icon.ico"))
    webview.start(start_watchers, debug=os.environ.get("APERTURE_DEVTOOLS") == "1",
                  icon=str(icon_path) if icon_path.exists() else None)


if __name__ == "__main__":
    main()
