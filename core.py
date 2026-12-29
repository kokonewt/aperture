"""Aperture core: image rendering, EXIF and file operations.

Everything here is UI-independent and safe to call from worker threads. The window
(app.py) only collects settings, calls these functions and shows the results.
"""
import ctypes as ct
import functools
import io
import math
import os
import re
import shutil
import sys
import threading
from collections import OrderedDict
from datetime import datetime
from fractions import Fraction
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont, ImageOps

import formats
import places
import raw as rawfile

try:
    import piexif
except ImportError:
    piexif = None

# Set APERTURE_DEBUG=1 to get verbose layout/EXIF logging on the console.
DEBUG = os.environ.get("APERTURE_DEBUG") == "1"


def debug(*args):
    if DEBUG:
        print(*args)


# Pillow defaults to quality 75, which visibly softens photos. Lower this if file size matters more.
JPEG_QUALITY = 95
IMAGE_EXTENSIONS = (".jpg", ".jpeg", ".png", ".bmp")
JPEG_EXTENSIONS = (".jpg", ".jpeg")
RAW_EXTENSIONS = (".nef",)

# --- Configurable project directories (derived from user-selected root) ---
CAPTURE_SUBDIR = "100NZ502"
EDITED_SUBDIR = "Edited"
BORDERED_SUBDIR = "Bordered"
POSTS_SUBDIR = "Posts"

SD_CARD_PATH = Path("F:/DCIM/100NZ502")

APP_ROOT_DIR = None
WORK_DIR = Path(".")
NEF_DIR = Path(".")
OUTPUT_DIR = Path(".")

RATIO_VALUES = {
    "4:5": 4 / 5,
    "1.91:1": 1.91,
    "16:9": 16 / 9,
    "1:1": 1.0,
}

# Output filename suffix per ratio, e.g. DSC_0101_45.JPG
RATIO_SUFFIXES = {
    "4:5": "_45",
    "1.91:1": "_1191",
    "16:9": "_169",
    "1:1": "_11",
}

# How the photo is presented; every one but "classic" is drawn by formats.py.
FORMAT_SUFFIXES = {"classic": "", **{name: spec[3] for name, spec in formats.FORMATS.items()}}

FONT_EXTENSIONS = (".ttf", ".otf")
DETAIL_FONTS = []
DEFAULT_DETAIL_FONT = "RobotoCondensed.ttf"


# ----------------------------------------------------------------------
# Files and folders
# ----------------------------------------------------------------------

def list_files_with_ext(directory, extensions):
    """List files in directory whose suffix matches (case-insensitively).

    Unlike combining Path.glob("*.jpg") + Path.glob("*.JPG"), this never yields the
    same file twice on case-insensitive filesystems such as Windows.
    """
    return [Path(e.path) for e in _scan_files(directory, extensions)]


def _scan_files(directory, extensions):
    """DirEntry objects for files with a matching suffix; on Windows their stat() comes from the listing."""
    exts = tuple(e.lower() for e in extensions)
    try:
        with os.scandir(directory) as entries:
            return [e for e in entries if os.path.splitext(e.name)[1].lower() in exts and e.is_file()]
    except OSError:
        return []


def is_raw(path):
    return os.path.splitext(str(path))[1].lower() in RAW_EXTENSIONS


def _draft_long_side(src, max_side):
    """Let libjpeg decode at 1/2, 1/4 or 1/8 scale while the long side stays >= max_side.

    Decoding a 20 MP JPEG at reduced scale is several times faster than decoding it fully
    and shrinking afterwards. No-op for other formats or when max_side is not smaller.
    """
    if not max_side or src.format != "JPEG":
        return
    w, h = src.size
    r = max_side / max(w, h)
    if r < 1:
        # draft() keeps BOTH sides >= the box, so give it the box of the target size, not a square.
        src.draft("RGB", (max(1, math.ceil(w * r)), max(1, math.ceil(h * r))))


def open_image_upright(path, max_side=None):
    """Open an image fully loaded, rotated per its EXIF Orientation, and in RGB mode.

    max_side allows decoding at reduced resolution (the result's long side is still >= max_side).
    """
    if is_raw(path):
        return rawfile.open_preview(path, max_side or 1 << 16)
    with Image.open(path) as src:
        _draft_long_side(src, max_side)
        img = ImageOps.exif_transpose(src)  # always returns a loaded copy
    if img.mode != "RGB":
        img = img.convert("RGB")
    return img


_SOURCE_CACHE = OrderedDict()
_SOURCE_CACHE_LOCK = threading.Lock()
_SOURCE_CACHE_SIZE = 12


def load_preview_source(path, max_side):
    """Upright RGB copy of a photo shrunk to max_side, cached by path, mtime and size.

    Previews re-render the same photo on every settings change; decoding a camera JPEG
    costs far more than the render itself, so the shrunken source is kept. Returns a copy
    the caller may modify.
    """
    path = Path(path)
    try:
        stat = path.stat()
        key = (os.path.normcase(str(path)), stat.st_mtime_ns, stat.st_size, max_side)
    except OSError:
        key = None
    if key is not None:
        with _SOURCE_CACHE_LOCK:
            cached = _SOURCE_CACHE.get(key)
            if cached is not None:
                _SOURCE_CACHE.move_to_end(key)
                return cached.copy()
    img = open_image_upright(path, max_side=max_side)
    img.thumbnail((max_side, max_side), Image.Resampling.LANCZOS)
    if key is not None:
        with _SOURCE_CACHE_LOCK:
            _SOURCE_CACHE[key] = img
            while len(_SOURCE_CACHE) > _SOURCE_CACHE_SIZE:
                _SOURCE_CACHE.popitem(last=False)
    return img.copy()


def expand_dropped_paths(paths):
    """Turn dropped/selected paths into image files; a folder contributes the images inside it."""
    files = []
    for raw in paths:
        path = Path(raw)
        if path.is_dir():
            files.extend(sorted(list_files_with_ext(path, IMAGE_EXTENSIONS), key=lambda p: p.name.lower()))
        elif path.is_file():
            files.append(path)
    return files


def send_to_recycle_bin(paths):
    """Move files to the Windows Recycle Bin. Returns True if the shell reported success."""
    paths = [str(Path(p).resolve()) for p in paths]
    if sys.platform != "win32" or not paths:
        return False
    from ctypes import wintypes

    class SHFILEOPSTRUCTW(ct.Structure):
        _pack_ = 8 if ct.sizeof(ct.c_void_p) == 8 else 1  # shellapi.h packs it to 1 byte on 32-bit
        _fields_ = [
            ("hwnd", wintypes.HWND),
            ("wFunc", wintypes.UINT),
            ("pFrom", ct.c_void_p),
            ("pTo", ct.c_void_p),
            ("fFlags", ct.c_ushort),
            ("fAnyOperationsAborted", wintypes.BOOL),
            ("hNameMappings", ct.c_void_p),
            ("lpszProgressTitle", wintypes.LPCWSTR),
        ]

    FO_DELETE = 3
    FOF_NOCONFIRMATION = 0x0010
    FOF_ALLOWUNDO = 0x0040
    FOF_NOERRORUI = 0x0400
    FOF_WANTNUKEWARNING = 0x4000  # warn instead of silently deleting if recycling isn't possible
    # pFrom is a list of NUL-separated paths terminated by a double NUL.
    joined = "\0".join(paths) + "\0\0"
    buffer = (ct.c_wchar * len(joined))(*joined)
    op = SHFILEOPSTRUCTW(
        hwnd=None, wFunc=FO_DELETE, pFrom=ct.cast(buffer, ct.c_void_p), pTo=None,
        fFlags=FOF_ALLOWUNDO | FOF_NOCONFIRMATION | FOF_NOERRORUI | FOF_WANTNUKEWARNING,
    )
    try:
        result = ct.windll.shell32.SHFileOperationW(ct.byref(op))
    except Exception as e:
        print(f"Recycle Bin error: {e}")
        return False
    return result == 0 and not op.fAnyOperationsAborted


def _candidate_drive_roots():
    """Root folders of local drives that could hold an SD card (skips network/CD drives and C:)."""
    if sys.platform != "win32":
        return []
    kernel32 = ct.windll.kernel32
    system_drive = os.environ.get("SystemDrive", "C:").upper()
    roots = []
    mask = kernel32.GetLogicalDrives()
    for i in range(26):
        if not mask & (1 << i):
            continue
        root_path = f"{chr(65 + i)}:\\"
        if root_path[:2] == system_drive:
            continue
        DRIVE_REMOVABLE, DRIVE_FIXED = 2, 3
        if kernel32.GetDriveTypeW(root_path) in (DRIVE_REMOVABLE, DRIVE_FIXED):
            roots.append(Path(root_path))
    return roots


def find_sd_card_folder():
    """Find the camera folder: SD_CARD_PATH if present, else DCIM/<same folder> on any drive.

    Card readers don't always get the same drive letter, so a hardcoded F: often fails.
    """
    if SD_CARD_PATH.is_dir():
        return SD_CARD_PATH
    old_mode = None
    if sys.platform == "win32":
        # Don't let an empty card-reader slot pop up a "No disk" system dialog.
        SEM_FAILCRITICALERRORS, SEM_NOOPENFILEERRORBOX = 0x0001, 0x8000
        old_mode = ct.windll.kernel32.SetErrorMode(SEM_FAILCRITICALERRORS | SEM_NOOPENFILEERRORBOX)
    try:
        for drive_root in _candidate_drive_roots():
            candidate = drive_root / "DCIM" / SD_CARD_PATH.name
            try:
                if candidate.is_dir():
                    return candidate
            except OSError:
                continue
    finally:
        if old_mode is not None:
            ct.windll.kernel32.SetErrorMode(old_mode)
    return None


# ----------------------------------------------------------------------
# Bundled resources and stamp fonts
# ----------------------------------------------------------------------

def resource_path(relative_path):
    """ Get absolute path to resource, works for dev and PyInstaller """
    base_path = getattr(sys, '_MEIPASS', os.path.dirname(os.path.abspath(__file__)))
    return os.path.join(base_path, relative_path)


def user_fonts_dir():
    """Imported fonts live next to the settings, so they survive app updates."""
    return SETTINGS_DIR / "fonts"


def font_path(font_file):
    """Full path of a stamp font: bundled fonts first, then imported ones."""
    bundled = Path(resource_path("resources/fonts")) / font_file
    return bundled if bundled.is_file() else user_fonts_dir() / font_file


@functools.lru_cache(maxsize=256)
def load_detail_font(font_file, size):
    """Load (and cache) a stamp font at a given pixel size.

    The stamp layout shrinks the font one size at a time until the text fits; caching
    avoids re-reading the font file from disk on every step.
    """
    try:
        return ImageFont.truetype(str(font_path(font_file)), size)
    except Exception as e:
        debug(f"Failed to load font {font_file} at size {size}: {e}")
        return ImageFont.load_default()


def load_available_fonts():
    """List the bundled and imported stamp fonts."""
    global DETAIL_FONTS
    names = {}
    for folder in (Path(resource_path("resources/fonts")), user_fonts_dir()):
        for file in list_files_with_ext(folder, FONT_EXTENSIONS):
            names.setdefault(file.name.lower(), file.name)
    DETAIL_FONTS = sorted(names.values(), key=str.lower)
    return DETAIL_FONTS


def import_font(source):
    """Copy a font file into the user's font folder and return its file name there.

    Raises ValueError when it isn't a usable TTF/OTF font. An existing font is never
    overwritten: the same file is reused, a different one with that name gets a number.
    """
    source = Path(source)
    if source.suffix.lower() not in FONT_EXTENSIONS:
        raise ValueError("not a TTF or OTF font")
    data = source.read_bytes()
    try:
        ImageFont.truetype(io.BytesIO(data), 20).getbbox("Aperture 0123")
    except Exception as e:
        raise ValueError("not a readable font") from e

    known = {name.lower(): name for name in load_available_fonts()}
    name, number = source.name, 2
    while name.lower() in known:
        existing = known[name.lower()]
        if font_path(existing).read_bytes() == data:
            return existing
        name = f"{source.stem} {number}{source.suffix}"
        number += 1

    folder = user_fonts_dir()
    folder.mkdir(parents=True, exist_ok=True)
    part = folder / f"{name}.part"
    try:
        part.write_bytes(data)
        os.replace(part, folder / name)
    finally:
        part.unlink(missing_ok=True)
    load_detail_font.cache_clear()
    load_available_fonts()
    return name


# ----------------------------------------------------------------------
# Library folders (derived from the user-selected root)
# ----------------------------------------------------------------------

def apply_root_dir(root_dir_str):
    """Apply root directory and derive working paths.

    Returns False (instead of raising) when the folder can't be used, e.g. the
    saved root lives on an external drive that is not connected right now.
    """
    global APP_ROOT_DIR, WORK_DIR, NEF_DIR, OUTPUT_DIR
    root_text = (root_dir_str or "").strip()
    if not root_text:
        APP_ROOT_DIR = None
        return False

    root_path = Path(root_text)
    work_dir = root_path / CAPTURE_SUBDIR
    nef_dir = work_dir / "NEFs"
    output_dir = root_path / EDITED_SUBDIR / BORDERED_SUBDIR

    # Keep expected structure available for all features.
    try:
        work_dir.mkdir(parents=True, exist_ok=True)
        nef_dir.mkdir(parents=True, exist_ok=True)
        output_dir.mkdir(parents=True, exist_ok=True)
    except OSError as e:
        print(f"Root folder unavailable ({root_text}): {e}")
        APP_ROOT_DIR = None
        return False

    APP_ROOT_DIR = root_path
    WORK_DIR = work_dir
    NEF_DIR = nef_dir
    OUTPUT_DIR = output_dir
    return True


def get_edited_dir():
    return APP_ROOT_DIR / EDITED_SUBDIR if APP_ROOT_DIR else None


# ----------------------------------------------------------------------
# EXIF reading
# ----------------------------------------------------------------------

def decode_xp_text(value):
    """Decode Windows XP EXIF string fields such as XPKeywords."""
    if not value:
        return ""
    try:
        if isinstance(value, tuple):
            value = bytes(value)
        if isinstance(value, bytes):
            return value.decode("utf-16le", errors="ignore").strip("\x00").strip()
    except Exception:
        pass
    return str(value).strip("\x00").strip()


def encode_xp_text(value):
    text = str(value or "").strip()
    if not text:
        return b""
    return (text + "\x00").encode("utf-16le", errors="ignore")


def _rational_parts(value):
    """Return (numerator, denominator) for piexif tuples or Pillow IFDRational values."""
    if isinstance(value, tuple) and len(value) == 2:
        return value
    num = getattr(value, "numerator", None)
    den = getattr(value, "denominator", None)
    if num is not None and den is not None:
        return num, den
    return None


def _rational_to_float(value):
    parts = _rational_parts(value)
    if not parts or not parts[1]:
        return None
    return parts[0] / parts[1]


def gps_to_decimal(value, ref):
    """Convert EXIF GPS DMS rationals to signed decimal degrees."""
    if not value or len(value) != 3:
        return None
    try:
        parts = [_rational_to_float(v) for v in value]
        if any(p is None for p in parts):
            return None
        degrees, minutes, seconds = parts
        decimal = degrees + (minutes / 60.0) + (seconds / 3600.0)
        if isinstance(ref, bytes):
            ref = ref.decode("ascii", errors="ignore")
        if str(ref).strip("\x00").upper() in ("S", "W"):
            decimal *= -1
        return decimal
    except Exception:
        return None


def decimal_to_gps(value):
    """Convert decimal degrees to EXIF GPS DMS rationals."""
    decimal = abs(float(value))
    degrees = int(decimal)
    minutes_float = (decimal - degrees) * 60
    minutes = int(minutes_float)
    seconds = (minutes_float - minutes) * 60
    seconds_fraction = Fraction(seconds).limit_denominator(1000000)
    return (
        (degrees, 1),
        (minutes, 1),
        (seconds_fraction.numerator, seconds_fraction.denominator),
    )


def format_exposure(value):
    """Format an EXIF ExposureTime the way cameras show it: 1/250, 1/2.5, 1/1.6, 2s."""
    parts = _rational_parts(value)
    if not parts:
        return None
    num, den = parts
    if not num or not den:
        return None
    seconds = num / den
    if seconds >= 1:
        # Long exposures used to render as "1/0" (2s) or "1/1" (1.3s).
        return f"{round(seconds, 1):g}s"
    reciprocal = den / num
    if reciprocal >= 10:
        return f"1/{int(round(reciprocal))}"
    return f"1/{round(reciprocal, 1):g}"


def format_fnumber(value):
    number = _rational_to_float(value)
    return f"f/{number:.1f}" if number is not None else None


def format_focal_length(value):
    number = _rational_to_float(value)
    return f"{int(number)}mm" if number is not None else None


def _read_raw_exif_piexif(filepath):
    exif_dict = piexif.load(str(filepath))
    zeroth = exif_dict.get("0th") or {}
    exif_ifd = exif_dict.get("Exif") or {}
    gps = exif_dict.get("GPS") or {}
    return {
        "make": zeroth.get(piexif.ImageIFD.Make),
        "model": zeroth.get(piexif.ImageIFD.Model),
        "lens": exif_ifd.get(piexif.ExifIFD.LensModel),
        "keywords": zeroth.get(piexif.ImageIFD.XPKeywords),
        "iso": exif_ifd.get(piexif.ExifIFD.ISOSpeedRatings),
        "exposure": exif_ifd.get(piexif.ExifIFD.ExposureTime),
        "fnumber": exif_ifd.get(piexif.ExifIFD.FNumber),
        "focal": exif_ifd.get(piexif.ExifIFD.FocalLength),
        "datetime": exif_ifd.get(piexif.ExifIFD.DateTimeOriginal),
        "lat": gps.get(piexif.GPSIFD.GPSLatitude),
        "lat_ref": gps.get(piexif.GPSIFD.GPSLatitudeRef),
        "lon": gps.get(piexif.GPSIFD.GPSLongitude),
        "lon_ref": gps.get(piexif.GPSIFD.GPSLongitudeRef),
        "alt": gps.get(piexif.GPSIFD.GPSAltitude),
        "alt_ref": gps.get(piexif.GPSIFD.GPSAltitudeRef),
    }


def _read_raw_exif_pil(filepath):
    with Image.open(filepath) as img:
        exif = img.getexif()
        exif_ifd = exif.get_ifd(0x8769)
        gps = exif.get_ifd(0x8825)
    return {
        "make": exif.get(271),   # e.g. "NIKON CORPORATION"
        "model": exif.get(272),
        "lens": exif_ifd.get(42036),
        "keywords": exif.get(40094),
        "iso": exif_ifd.get(34855),
        "exposure": exif_ifd.get(33434),
        "fnumber": exif_ifd.get(33437),
        "focal": exif_ifd.get(37386),
        "datetime": exif_ifd.get(36867),
        "lat": gps.get(2),
        "lat_ref": gps.get(1),
        "lon": gps.get(4),
        "lon_ref": gps.get(3),
        "alt": gps.get(6),
        "alt_ref": gps.get(5),
    }


def _read_exif(filepath):
    """The EXIF fields Aperture uses, as stored in the file; None when it can't be read."""
    if is_raw(filepath):
        try:
            return rawfile.exif_fields(filepath)
        except (OSError, rawfile.RawError) as e:
            print(f"Error reading {filepath}: {e}")
            return None
    if piexif is not None:  # piexif is more reliable for Nikon files
        try:
            return _read_raw_exif_piexif(filepath)
        except Exception as e:
            debug(f"EXIF: piexif error for {filepath}: {e}, trying PIL")
    try:
        return _read_raw_exif_pil(filepath)
    except Exception as e:
        print(f"Error extracting EXIF from {filepath}: {e}")
        return None


def get_photo_details(filepath):
    """Extract all EXIF metadata: ISO, Shutter Speed, F-stop, Focal Length, Date, Time, Camera Model, GPS, Category."""
    details = {
        "ISO": "N/A",
        "Shutter Speed": "N/A",
        "F-stop": "N/A",
        "Focal Length": "N/A",
        "Date": "N/A",
        "Time": "N/A",
        "Camera Model": "N/A",
        "Latitude": "N/A",
        "Longitude": "N/A",
        "Altitude": "N/A",
        "Category": "N/A"
    }

    raw = _read_exif(filepath)
    if raw is None:
        return details

    model = raw["model"]
    if model is not None:
        if isinstance(model, bytes):
            model = model.decode("utf-8", errors="ignore")
        details["Camera Model"] = str(model).strip("\x00")

    iso = raw["iso"]
    if isinstance(iso, (tuple, list)):
        iso = iso[0] if iso else None
    if iso is not None:
        details["ISO"] = str(iso)

    for key, formatter, value in (
        ("Shutter Speed", format_exposure, raw["exposure"]),
        ("F-stop", format_fnumber, raw["fnumber"]),
        ("Focal Length", format_focal_length, raw["focal"]),
    ):
        try:
            formatted = formatter(value) if value is not None else None
        except Exception:
            formatted = None
        if formatted:
            details[key] = formatted

    datetime_str = raw["datetime"]
    if datetime_str:
        if isinstance(datetime_str, bytes):
            datetime_str = datetime_str.decode("utf-8", errors="ignore")
        try:
            dt_obj = datetime.strptime(datetime_str.strip("\x00").strip(), "%Y:%m:%d %H:%M:%S")
            details["Date"] = dt_obj.strftime("%Y-%m-%d")
            details["Time"] = dt_obj.strftime("%H:%M:%S")
        except Exception as e:
            debug(f"EXIF: Could not parse datetime {datetime_str!r}: {e}")

    lat = gps_to_decimal(raw["lat"], raw["lat_ref"])
    lon = gps_to_decimal(raw["lon"], raw["lon_ref"])
    if lat is not None:
        details["Latitude"] = f"{lat:.6f}"
    if lon is not None:
        details["Longitude"] = f"{lon:.6f}"
    altitude_value = _rational_to_float(raw["alt"]) if raw["alt"] is not None else None
    if altitude_value is not None:
        if raw["alt_ref"] in (1, b"\x01"):
            altitude_value *= -1
        details["Altitude"] = f"{altitude_value:.1f}"

    category_value = decode_xp_text(raw["keywords"])
    if category_value:
        details["Category"] = category_value

    debug(f"EXIF: {filepath}: {details}")
    return details


# ----------------------------------------------------------------------
# Camera and lens, for the description of a post
# ----------------------------------------------------------------------

_BRANDS = {"TTARTISAN": "TTArtisan"}      # not simply a capital letter first


def _exif_text(value):
    if isinstance(value, bytes):
        value = value.split(b"\0")[0].decode("utf-8", errors="ignore")
    return " ".join(str(value or "").replace("\0", " ").split())


def gear_label(name, make=""):
    """A camera or lens the way people write it: "NIKON Z50_2" -> "Nikon Z50II", "TTARTISAN 40mmF2.0Z" -> "TTArtisan 40mm f/2"."""
    brand = make.split(" ")[0]
    if brand and not name.upper().startswith(brand.upper()):
        name = f"{brand} {name}"
    first, _, rest = name.partition(" ")
    if first.isalpha() and first.isupper() and len(first) > 3:
        first = _BRANDS.get(first, first.capitalize())
    name = f"{first} {rest}".strip()
    name = re.sub(r"_([23])$", lambda m: "I" * int(m[1]), name)                      # Nikon's second and third versions
    return re.sub(r"(?<=mm)\s*[Ff]/?(\d+(?:\.\d+)?)(-\d+(?:\.\d+)?)?(?:Z\b)?",        # (the Z after it is only the mount)
                  lambda m: f" f/{float(m[1]):g}" + (f"-{float(m[2][1:]):g}" if m[2] else ""), name)


def _original_exif(path):
    """What the original of a finished photo says, for one that was saved without EXIF."""
    stem, saved = path.stem.lower(), path.stat().st_mtime
    for folder, extensions in ((get_edited_dir(), JPEG_EXTENSIONS), (NEF_DIR, RAW_EXTENSIONS)):
        found = [p for p in list_files_with_ext(folder, extensions) if re.match(re.escape(p.stem.lower()) + r"(?![a-z0-9])", stem)]
        raw = _read_exif(max(found, key=lambda p: len(p.stem))) if found else None
        if not raw or not _exif_text(raw["model"]):
            continue
        try:                       # the camera reuses numbers: a photo taken later is another one
            if datetime.strptime(_exif_text(raw["datetime"]), "%Y:%m:%d %H:%M:%S").timestamp() > saved + 86400:
                continue
        except (ValueError, OSError):
            pass
        return raw
    return None


def photo_gear(paths):
    """The cameras and lenses behind finished photos, in order: {"camera": [[as recorded, as people write it]], "lens": [...]}."""
    gear = {"camera": {}, "lens": {}}
    for path in map(Path, paths):
        if not path.is_file():
            continue
        raw = _read_exif(path)
        if not raw or not _exif_text(raw["model"]):
            raw = _original_exif(path) or raw or {}
        camera, lens = _exif_text(raw.get("model")), _exif_text(raw.get("lens"))
        if camera:
            gear["camera"].setdefault(camera, gear_label(camera, _exif_text(raw.get("make"))))
        if lens:
            gear["lens"].setdefault(lens, gear_label(lens))
    return {kind: [list(pair) for pair in names.items()] for kind, names in gear.items()}


# ----------------------------------------------------------------------
# Saving and metadata writing
# ----------------------------------------------------------------------

def compress_short_side(image, target_short_side=1080):
    """Resize image so the short side becomes target_short_side, preserving aspect ratio.

    Callers decide whether compression is enabled (this may run on a worker thread).
    """
    width, height = image.size
    short_side = min(width, height)
    if short_side <= target_short_side:
        return image

    if width < height:
        new_width = target_short_side
        new_height = max(1, int(round(height * (target_short_side / width))))
    else:
        new_height = target_short_side
        new_width = max(1, int(round(width * (target_short_side / height))))

    return image.resize((new_width, new_height), Image.Resampling.LANCZOS)


def sanitize_exif_dict(exif_dict):
    """Work around piexif.load() values that piexif.dump() rejects.

    Many cameras store SceneType/FileSource as plain ints, which makes dump() raise
    "Got as <class 'int'>" and silently skips the metadata update.
    """
    exif_ifd = exif_dict.get("Exif") or {}
    for tag in (piexif.ExifIFD.SceneType, piexif.ExifIFD.FileSource):
        value = exif_ifd.get(tag)
        if isinstance(value, int):
            exif_ifd[tag] = bytes([value & 0xFF])
    return exif_dict


def _coerce_exif_bytes(exif_data, output_size=None):
    """Preserve source EXIF for a newly rendered image.

    - Output pixels are already upright (see open_image_upright), so Orientation is reset
      to 1; keeping the camera's value would make viewers rotate the bordered image again.
    - The camera's embedded thumbnail shows the original un-bordered photo, so it is dropped.
    - Pixel dimensions are updated to the output size.
    """
    if not exif_data:
        return None

    if piexif is not None:
        try:
            exif_dict = sanitize_exif_dict(piexif.load(exif_data))
            exif_dict.setdefault("0th", {})
            exif_dict.setdefault("Exif", {})
            exif_dict["0th"][piexif.ImageIFD.Orientation] = 1
            exif_dict["thumbnail"] = None
            exif_dict["1st"] = {}
            if output_size:
                width, height = output_size
                exif_dict["0th"][piexif.ImageIFD.ImageWidth] = width
                exif_dict["0th"][piexif.ImageIFD.ImageLength] = height
                exif_dict["Exif"][piexif.ExifIFD.PixelXDimension] = width
                exif_dict["Exif"][piexif.ExifIFD.PixelYDimension] = height
            return piexif.dump(exif_dict)
        except Exception as e:
            print(f"Metadata EXIF copy fallback: {e}")

    # Fallback: Pillow can at least fix the orientation tag.
    try:
        exif = Image.Exif()
        exif.load(exif_data)
        exif[0x0112] = 1
        return exif.tobytes()
    except Exception as e:
        print(f"Metadata EXIF orientation fallback failed: {e}")
        return exif_data


def get_output_metadata(source_path, output_size=None):
    """Return save kwargs that copy metadata from a source image."""
    if not source_path:
        return {}

    metadata = {}
    try:
        with Image.open(source_path) as source:
            exif_data = source.info.get("exif")
            exif_data = _coerce_exif_bytes(exif_data, output_size=output_size)
            if exif_data:
                metadata["exif"] = exif_data

            for key in ("icc_profile", "dpi", "comment", "xmp"):
                value = source.info.get(key)
                if value:
                    metadata[key] = value
    except Exception as e:
        print(f"Metadata copy error for {source_path}: {e}")

    return metadata


def save_jpeg_with_metadata(image, output_path, source_path=None):
    """Save a JPEG output while carrying over metadata from the source image."""
    output_image = image.convert("RGB") if image.mode != "RGB" else image
    save_kwargs = get_output_metadata(source_path, output_size=output_image.size)
    output_image.save(output_path, "JPEG", quality=JPEG_QUALITY, **save_kwargs)


def parse_metadata_rational(value):
    """Parse user-friendly rational metadata values such as 1/250, 1/1.6, 2s, f/2.8, or 50mm.

    Returns None for an empty value and raises ValueError for text that can't be parsed.
    """
    text = str(value or "").strip()
    if not text or text.upper() == "N/A":
        return None

    cleaned = text.lower()
    for token in ("seconds", "second", "sec", "mm", "f/", '"'):
        cleaned = cleaned.replace(token, "")
    cleaned = cleaned.replace("f", "").replace("s", "").strip()

    try:
        if "/" in cleaned:
            num_text, den_text = cleaned.split("/", 1)
            number = Fraction(num_text.strip()) / Fraction(den_text.strip())
        else:
            number = Fraction(cleaned)
        number = number.limit_denominator(1000000)
    except (ValueError, ZeroDivisionError):
        raise ValueError(f"'{text}' is not a valid value") from None
    if number <= 0:
        raise ValueError(f"'{text}' must be greater than zero")
    return (number.numerator, number.denominator)


def normalize_metadata_datetime(date_text, time_text):
    """Return an EXIF "YYYY:MM:DD HH:MM:SS" string, None if the date is empty, or raise ValueError."""
    date_text = str(date_text or "").strip()
    time_text = str(time_text or "").strip()
    if not date_text or date_text.upper() == "N/A":
        return None
    if not time_text or time_text.upper() == "N/A":
        time_text = "00:00:00"

    date_match = (re.fullmatch(r"(\d{4})[-/:.](\d{1,2})[-/:.](\d{1,2})", date_text)
                  or re.fullmatch(r"(\d{4})(\d{2})(\d{2})", date_text))
    if not date_match:
        raise ValueError(f"Date '{date_text}' should look like 2024-03-14")
    time_match = re.fullmatch(r"(\d{1,2}):(\d{1,2})(?::(\d{1,2}))?", time_text)
    if not time_match:
        raise ValueError(f"Time '{time_text}' should look like 14:30 or 14:30:05")

    year, month, day = (int(part) for part in date_match.groups())
    hour, minute, second = (int(part or 0) for part in time_match.groups())
    try:
        datetime(year, month, day, hour, minute, second)
    except ValueError as e:
        raise ValueError(f"Invalid date/time '{date_text} {time_text}': {e}") from None
    return f"{year:04d}:{month:02d}:{day:02d} {hour:02d}:{minute:02d}:{second:02d}"


def _parse_coordinate(text, limit, name):
    try:
        number = float(text)
    except ValueError:
        raise ValueError(f"{name} '{text}' is not a number") from None
    if not -limit <= number <= limit:
        raise ValueError(f"{name} must be between -{limit} and {limit}")
    return number


def write_image_metadata(image_path, values, original_values=None):
    """Edit common JPEG EXIF fields in-place while preserving untouched metadata.

    If original_values (what the form showed when the image was loaded) is given, only
    fields the user changed are written. The form shows rounded values (e.g. an 18.5mm
    focal length appears as "18mm"), so rewriting untouched fields would lose precision.

    Empty fields remove their tag. Invalid values raise ValueError before the file is
    modified. Returns the number of fields written.
    """
    path = Path(image_path)
    if path.suffix.lower() not in JPEG_EXTENSIONS:
        raise ValueError("Metadata editing currently supports JPG/JPEG files.")
    if piexif is None:
        raise RuntimeError("The 'piexif' package is required for metadata editing.")

    def text_of(mapping, key):
        text = str((mapping or {}).get(key, "") or "").strip()
        return "" if text.upper() == "N/A" else text

    def changed(*keys):
        if original_values is None:
            return True
        return any(text_of(values, key) != text_of(original_values, key) for key in keys)

    try:
        exif_dict = piexif.load(str(path))
    except Exception:
        exif_dict = {"0th": {}, "Exif": {}, "GPS": {}, "1st": {}, "thumbnail": None}
    sanitize_exif_dict(exif_dict)
    zeroth = exif_dict.setdefault("0th", {})
    exif = exif_dict.setdefault("Exif", {})
    gps = exif_dict.setdefault("GPS", {})

    pending = []  # (ifd, tag, value) - value None removes the tag
    errors = []
    fields_written = 0

    if changed("Camera Model"):
        text = text_of(values, "Camera Model")
        pending.append((zeroth, piexif.ImageIFD.Model, text.encode("utf-8") if text else None))
        fields_written += 1

    if changed("Category"):
        text = text_of(values, "Category")
        pending.append((zeroth, piexif.ImageIFD.XPKeywords, encode_xp_text(text) if text else None))
        fields_written += 1

    if changed("ISO"):
        text = text_of(values, "ISO")
        if text:
            try:
                pending.append((exif, piexif.ExifIFD.ISOSpeedRatings, int(float(text))))
            except ValueError:
                errors.append(f"ISO: '{text}' is not a number")
        else:
            pending.append((exif, piexif.ExifIFD.ISOSpeedRatings, None))
        fields_written += 1

    for field_name, tag in (
        ("Shutter Speed", piexif.ExifIFD.ExposureTime),
        ("F-stop", piexif.ExifIFD.FNumber),
        ("Focal Length", piexif.ExifIFD.FocalLength),
    ):
        if changed(field_name):
            try:
                pending.append((exif, tag, parse_metadata_rational(text_of(values, field_name))))
            except ValueError as e:
                errors.append(f"{field_name}: {e}")
            fields_written += 1

    if changed("Date", "Time"):
        try:
            dt_value = normalize_metadata_datetime(text_of(values, "Date"), text_of(values, "Time"))
            dt_bytes = dt_value.encode("ascii") if dt_value else None
            pending.append((zeroth, piexif.ImageIFD.DateTime, dt_bytes))
            pending.append((exif, piexif.ExifIFD.DateTimeOriginal, dt_bytes))
            pending.append((exif, piexif.ExifIFD.DateTimeDigitized, dt_bytes))
        except ValueError as e:
            errors.append(str(e))
        fields_written += 1

    if changed("Latitude", "Longitude"):
        lat_text, lon_text = text_of(values, "Latitude"), text_of(values, "Longitude")
        gps_tags = (
            piexif.GPSIFD.GPSLatitudeRef,
            piexif.GPSIFD.GPSLatitude,
            piexif.GPSIFD.GPSLongitudeRef,
            piexif.GPSIFD.GPSLongitude,
        )
        if lat_text and lon_text:
            try:
                lat_value = _parse_coordinate(lat_text, 90, "Latitude")
                lon_value = _parse_coordinate(lon_text, 180, "Longitude")
                pending.extend(zip(
                    (gps,) * 4,
                    gps_tags,
                    (b"N" if lat_value >= 0 else b"S", decimal_to_gps(lat_value),
                     b"E" if lon_value >= 0 else b"W", decimal_to_gps(lon_value)),
                ))
            except ValueError as e:
                errors.append(str(e))
        elif lat_text or lon_text:
            errors.append("Latitude and Longitude must both be filled in (or both left empty)")
        else:
            pending.extend((gps, tag, None) for tag in gps_tags)
        fields_written += 1

    if changed("Altitude"):
        text = text_of(values, "Altitude")
        if text:
            try:
                altitude_value = float(text)
                altitude_fraction = Fraction(abs(altitude_value)).limit_denominator(1000000)
                pending.append((gps, piexif.GPSIFD.GPSAltitudeRef, 1 if altitude_value < 0 else 0))
                pending.append((gps, piexif.GPSIFD.GPSAltitude,
                                (altitude_fraction.numerator, altitude_fraction.denominator)))
            except ValueError:
                errors.append(f"Altitude: '{text}' is not a number")
        else:
            pending.append((gps, piexif.GPSIFD.GPSAltitudeRef, None))
            pending.append((gps, piexif.GPSIFD.GPSAltitude, None))
        fields_written += 1

    if errors:
        raise ValueError("\n".join(errors))
    if not pending:
        return 0

    for ifd, tag, value in pending:
        if value is None:
            ifd.pop(tag, None)
        else:
            ifd[tag] = value
    piexif.insert(piexif.dump(exif_dict), str(path))
    return fields_written


# ----------------------------------------------------------------------
# Rendering (pure functions: safe to run on a worker thread)
# ----------------------------------------------------------------------

def _measure_text(draw, text_value, font):
    if not text_value:
        return 0, 0
    text_bbox = draw.textbbox((0, 0), text_value, font=font)
    return text_bbox[2] - text_bbox[0], text_bbox[3] - text_bbox[1]


def add_white_border(image, padding_pct):
    """Add a white border of padding_pct% of each dimension. Returns (image, border_x, border_y)."""
    border_x = max(1, int(round(image.width * (padding_pct / 100.0))))
    border_y = max(1, int(round(image.height * (padding_pct / 100.0))))
    bordered = Image.new("RGB", (image.width + border_x * 2, image.height + border_y * 2), (255, 255, 255))
    bordered.paste(image, (border_x, border_y))
    return bordered, border_x, border_y


def _fit_image(img, scaled_w, scaled_h):
    if (scaled_w, scaled_h) == img.size:
        return img
    return img.resize((scaled_w, scaled_h), Image.Resampling.LANCZOS)


def places_file():
    return resource_path("resources/places.tsv.gz")


@functools.lru_cache(maxsize=256)
def _font_covers(font_file, text):
    """Whether a font has every character of the text (a missing one draws the same box as an unassigned code)."""
    font = load_detail_font(font_file, 24)
    box = bytes(font.getmask("\U0010fffe"))
    return all(ch.isascii() or bytes(font.getmask(ch)) != box for ch in text)


def photo_place(details, font_files=()):
    """(place, lat, lon) of a photo from its details. place is None far from any town; all None without GPS.

    The accents in a name are dropped when one of the fonts can't print them.
    """
    try:
        lat, lon = float(details["Latitude"]), float(details["Longitude"])
    except (KeyError, ValueError):
        return None, None, None
    if not (abs(lat) <= 90 and abs(lon) <= 180) or (lat == 0 and lon == 0):   # 0, 0: a camera without a fix
        return None, None, None
    try:
        place = places.find(places_file(), lat, lon)
    except Exception as e:
        debug(f"place lookup failed: {e}")
        place = None
    if place and not all(_font_covers(f, place.name + place.name.upper()) for f in font_files):
        place = place._replace(name=place.ascii)
    return place, lat, lon


def _locate(details, fonts, layout=None):
    """(place, lat, lon, label) for a stamp; the label is the place's name, or coordinates far from any town.

    layout, if given, is told what was found so the page can show it.
    """
    place, lat, lon = photo_place(details, fonts)
    position = "" if lat is None else places.coordinates(lat, lon)
    name = ", ".join(dict.fromkeys((place.name, place.area))) if place else ""
    if layout is not None:
        layout.update(place=name, position=position)
    return place, lat, lon, name or position


def _render_format(file, img, size, settings, layout=None):
    """Lay the photo out as a postcard, instant print... Returns (image, printed text)."""
    text = formats.Text()
    if settings["include_details"]:
        selected, details = settings["selected_details"], get_photo_details(file)
        known = {key: value for key, value in details.items() if value and value != "N/A"}
        date, extra = (), {}
        name = settings["format"]
        lettering = (formats.BLOCK, formats.SCRIPT, formats.MARK) if name in formats.LOCATED else ()
        place, lat, lon, spot = _locate(details, (settings["detail_font"], *lettering), layout)
        if name in formats.LOCATED:
            if selected["Location"] and lat is not None:
                if place:
                    extra.update(town=place.name, area=place.area, country=place.country)
                if name == "postage" and place and selected["ISO"]:
                    extra["value"] = known.pop("ISO", "")
                if name == "postcard" and settings["postcard"] == "map":
                    near = places.dots(places_file(), lat, lon, 6)
                    extra["dots"] = near if len(near) > 150 else places.dots(places_file(), lat, lon, 14)
                    altitude = f"  {round(float(known['Altitude']))} m" if "Altitude" in known else ""
                    extra["position"] = places.coordinates(lat, lon) + altitude
            extra["design"] = settings["postcard"]
            extra["covered"] = [f for f in (formats.BLOCK, formats.SCRIPT) if _font_covers(f, settings["custom_title"])]
        if name == "postcard" or extra.get("town"):
            match = re.match(r"(\d{4})\D(\d{1,2})\D(\d{1,2})", known.get("Date", ""))
            if match and 1 <= int(match[2]) <= 12:
                date = tuple(int(v) for v in match.groups())
        parts = [f"ISO {known[key]}" if key == "ISO" else known[key]
                 for key in ("ISO", "Shutter Speed", "F-stop", "Focal Length", "Date", "Time", "Camera Model")
                 if selected[key] and key in known]
        if date and selected["Date"] and not (name == "postcard" and formats.postcard_design(formats.Text(settings["custom_title"], **extra)) != "caption"):
            parts.remove(known["Date"])                # already in the postmark or the handwriting
        if selected["Location"] and spot and not extra.get("town") and not extra.get("position"):
            parts.append(spot)                         # these have no design of their own for it
        number = re.findall(r"\d+", Path(file).stem)
        text = formats.Text(settings["custom_title"], parts, "  |  " if selected["Show Divider"] else "   ",
                            date, number[-1] if number else "", **extra)
    image, shrunk = formats.compose(img, size, settings["format"], settings["backdrop"], text,
                                    settings["font_size_bottom"], lambda px, font=None: load_detail_font(font or settings["detail_font"], px))
    if layout is not None and text:
        layout.update(slot="bottom", shrunk=shrunk)
    return image, text.title or text.details


def render_ratio_image(file, settings, max_size=None, layout=None):
    """Pad one photo to the selected ratio, optionally stamped, bordered and compressed.

    max_size downsizes the source first (for fast previews; stamp sizes are relative,
    so the preview matches the full-size result). Returns (image, output_path).
    layout: optional dict filled with which text size applies ("bottom" or "side") and
    whether the text had to shrink to fit.
    """
    file = Path(file)
    img = load_preview_source(file, max_size) if max_size else open_image_upright(file)
    w, h = img.size
    selected_ratio = settings["ratio"]
    target_ratio = settings["target_ratio"]
    selected = settings["selected_details"]

    if w / h > target_ratio:
        new_h = int(w / target_ratio)
        new_w = w
    else:
        new_w = int(h * target_ratio)
        new_h = h

    include_details = settings["include_details"]
    draw_commands = []  # (text, (x, y), font) drawn after the optional border is added
    details_text = ""

    if settings["format"] != "classic":
        new_img, details_text = _render_format(file, img, (new_w, new_h), settings, layout)
    elif not include_details:
        new_img = Image.new("RGB", (new_w, new_h), (255, 255, 255))
        new_img.paste(img, ((new_w - w) // 2, (new_h - h) // 2))
    else:
        detail_font_file = settings["detail_font"]
        custom_title = settings["custom_title"]
        has_bottom_padding = (new_h - h) > (new_w - w)

        all_details = get_photo_details(file)
        details_parts = []
        for detail_name in ["ISO", "Shutter Speed", "F-stop", "Focal Length", "Date", "Time", "Camera Model"]:
            if selected[detail_name]:
                value = all_details[detail_name]
                details_parts.append(f"ISO: {value}" if detail_name == "ISO" else value)

        spot = _locate(all_details, (detail_font_file,), layout)[3]
        if not selected["Location"]:
            spot = ""
        elif spot:
            details_parts.append(spot)

        divider = "  |  " if selected["Show Divider"] else "   "
        details_text = divider.join(details_parts) if details_parts else ""

        # Font size is a percentage of the FINAL image dimension (including white bars).
        if selected_ratio in ("1:1", "16:9") or has_bottom_padding:
            font_size = max(10, int(new_h * (settings["font_size_bottom"] / 100.0)))
        else:
            font_size = max(10, int(new_w * (settings["font_size_left"] / 100.0)))
        requested_size = font_size
        font = load_detail_font(detail_font_file, font_size)
        debug(f"{file.name}: {selected_ratio} {w}x{h} -> {new_w}x{new_h}, font {font_size}px")

        # Text measurement doesn't depend on the canvas, so measure on a tiny scratch image.
        draw = ImageDraw.Draw(Image.new("RGB", (1, 1)))
        text_height = _measure_text(draw, details_text, font)[1]

        if selected_ratio in ("1:1", "16:9"):
            # Left = ISO / Shutter / F-stop / Focal Length, center = title, right = Time / Model / Date / Location.
            top_gap = max(6, int(font_size * 0.18))
            bottom_gap = max(4, int(font_size * 0.10))
            available_image_height = max(1, new_h - (text_height + top_gap + bottom_gap))

            # Shrink the photo so the text strip below it has dedicated space.
            scale = min(new_w / w, available_image_height / h)
            scaled_w = max(1, int(round(w * scale)))
            scaled_h = max(1, int(round(h * scale)))
            new_img = Image.new("RGB", (new_w, new_h), (255, 255, 255))
            img_x = (new_w - scaled_w) // 2
            img_y = max(0, (available_image_height - scaled_h) // 2)
            new_img.paste(_fit_image(img, scaled_w, scaled_h), (img_x, img_y))

            intra_sep = " | " if selected["Show Divider"] else "   "
            left_items = []
            for field in ["ISO", "Shutter Speed", "F-stop", "Focal Length"]:
                if selected[field]:
                    value = all_details.get(field, "")
                    left_items.append(f"ISO: {value}" if field == "ISO" else value)
            right_items = [all_details.get(field, "") for field in ["Time", "Camera Model", "Date"] if selected[field]] + [spot]
            left_text = intra_sep.join(v for v in left_items if v)
            right_text = intra_sep.join(v for v in right_items if v)
            center_text = custom_title

            # Reduce font size until left/center/right can coexist under the photo.
            edge_inset = max(8, int(font_size * 0.25))
            min_gap_px = max(12, int(font_size * 0.50))
            max_text_area = max(10, scaled_w - edge_inset * 2)
            active_count = sum(1 for t in (left_text, center_text, right_text) if t)
            while font_size > 10:
                left_w = _measure_text(draw, left_text, font)[0]
                center_w = _measure_text(draw, center_text, font)[0]
                right_w = _measure_text(draw, right_text, font)[0]
                needed = left_w + center_w + right_w + (max(0, active_count - 1) * min_gap_px)

                center_x = img_x + ((scaled_w - center_w) // 2) if center_text else 0
                left_x = img_x + edge_inset
                right_x = img_x + scaled_w - edge_inset - right_w

                no_overlap = True
                if left_text and center_text:
                    no_overlap = no_overlap and (left_x + left_w + min_gap_px <= center_x)
                if center_text and right_text:
                    no_overlap = no_overlap and (center_x + center_w + min_gap_px <= right_x)
                if left_text and right_text and not center_text:
                    no_overlap = no_overlap and (left_x + left_w + min_gap_px <= right_x)

                if needed <= max_text_area and no_overlap:
                    break

                font_size -= 1
                font = load_detail_font(detail_font_file, font_size)
                edge_inset = max(8, int(font_size * 0.25))
                min_gap_px = max(12, int(font_size * 0.50))
                max_text_area = max(10, scaled_w - edge_inset * 2)

            left_w, left_h = _measure_text(draw, left_text, font)
            center_w, center_h = _measure_text(draw, center_text, font)
            right_w, right_h = _measure_text(draw, right_text, font)
            row_h = max(left_h, center_h, right_h, text_height)
            y = min(new_h - row_h - bottom_gap, img_y + scaled_h + top_gap)

            if left_text:
                draw_commands.append((left_text, (img_x + edge_inset, y), font))
            if center_text:
                draw_commands.append((center_text, (img_x + ((scaled_w - center_w) // 2), y), font))
            if right_text:
                draw_commands.append((right_text, (img_x + scaled_w - edge_inset - right_w, y), font))
        else:
            # 4:5 and 1.91:1: title on the left, stamps on the right, in a strip below the photo.
            edge_inset = max(8, int(font_size * 0.25))
            top_gap = max(6, int(font_size * 0.16))
            bottom_gap = max(4, int(font_size * 0.10))
            title_text = custom_title
            stamp_items = [item for item in details_parts if item]
            right_text = divider.join(stamp_items) if stamp_items else ""

            def strip_geometry(font, top_gap, bottom_gap):
                title_w, title_h = _measure_text(draw, title_text, font)
                right_w, right_h = _measure_text(draw, right_text, font)
                row_h = max(text_height, title_h, right_h)
                avail_h = max(1, new_h - (row_h + top_gap + bottom_gap))
                scale = min(new_w / w, avail_h / h)
                return title_w, right_w, row_h, avail_h, scale

            while font_size > 10:
                title_w, right_w, _row_h, _avail_h, scale = strip_geometry(font, top_gap, bottom_gap)
                scaled_w = max(1, int(round(w * scale)))
                title_gap = max(14, int(font_size * 0.55))
                needed = title_w + right_w + (title_gap if title_text and right_text else 0)
                if needed <= max(0, scaled_w - 2 * edge_inset):
                    break

                font_size -= 1
                font = load_detail_font(detail_font_file, font_size)
                edge_inset = max(8, int(font_size * 0.25))
                top_gap = max(6, int(font_size * 0.16))
                bottom_gap = max(4, int(font_size * 0.10))

            # Final geometry using the settled font size.
            title_w, right_w, row_h, avail_h, scale = strip_geometry(font, top_gap, bottom_gap)
            scaled_w = max(1, int(round(w * scale)))
            scaled_h = max(1, int(round(h * scale)))
            new_img = Image.new("RGB", (new_w, new_h), (255, 255, 255))
            img_x = (new_w - scaled_w) // 2
            img_y = max(0, (avail_h - scaled_h) // 2)
            new_img.paste(_fit_image(img, scaled_w, scaled_h), (img_x, img_y))

            line_left = img_x + edge_inset
            line_right = img_x + scaled_w - edge_inset
            y = min(new_h - row_h - bottom_gap, img_y + scaled_h + top_gap)
            if title_text:
                draw_commands.append((title_text, (line_left, y), font))
            if right_text:
                draw_commands.append((right_text, (line_right - right_w, y), font))

        if layout is not None and draw_commands:
            uses_bottom = selected_ratio in ("1:1", "16:9") or has_bottom_padding
            layout.update(slot="bottom" if uses_bottom else "side", shrunk=font_size < requested_size)

    offset_x = offset_y = 0
    if settings["add_border"]:
        new_img, offset_x, offset_y = add_white_border(new_img, settings["padding_percent"])

    if draw_commands:
        draw = ImageDraw.Draw(new_img)
        for text, (x, y), font_obj in draw_commands:
            draw.text((x + offset_x, y + offset_y), text, fill="black", font=font_obj)

    output_stem = f"{file.stem}{settings['ratio_suffix']}{FORMAT_SUFFIXES[settings['format']]}"
    if include_details and details_text:
        output_stem = f"{output_stem}_Stamped"
    if settings["compress"]:
        new_img = compress_short_side(new_img)
        output_stem = f"{output_stem}_cmp"

    # Output is always JPEG data, so a .png/.bmp source must not keep its extension.
    suffix = file.suffix if file.suffix.lower() in JPEG_EXTENSIONS else ".jpg"
    return new_img, settings["output_dir"] / f"{output_stem}{suffix}"


def render_stitch(filepaths, settings, max_size=None):
    """Stack images vertically with equal white gaps to reach the selected ratio.

    max_size downsizes each source first (for previews). Returns (image, output_path).
    """
    # Decode the sources in parallel: Pillow releases the GIL while decoding JPEGs.
    load = (lambda f: load_preview_source(f, max_size)) if max_size else open_image_upright
    if len(filepaths) > 1:
        from concurrent.futures import ThreadPoolExecutor
        with ThreadPoolExecutor(max_workers=min(4, len(filepaths))) as pool:
            images = list(pool.map(load, filepaths))
    else:
        images = [load(f) for f in filepaths]

    # Resize all images to the widest width.
    max_width = max(img.width for img in images)
    resized_images = [
        img if img.width == max_width
        else img.resize((max_width, int(img.height * (max_width / img.width))), Image.Resampling.LANCZOS)
        for img in images
    ]

    num_gaps = len(resized_images) + 1  # before first, between, and after last image
    images_only_height = sum(img.height for img in resized_images)
    target_ratio = settings["target_ratio"]

    if max_width / images_only_height > target_ratio:
        final_w = max_width  # too wide: vertical padding
        final_h = int(max_width / target_ratio)
    else:
        final_w = int(images_only_height * target_ratio)  # too tall: horizontal padding
        final_h = images_only_height

    padding_per_gap = (final_h - images_only_height) // num_gaps
    final_img = Image.new("RGB", (final_w, final_h), (255, 255, 255))
    h_offset = (final_w - max_width) // 2
    y_offset = padding_per_gap
    for img in resized_images:
        final_img.paste(img, (h_offset, y_offset))
        y_offset += img.height + padding_per_gap

    if settings["add_border"]:
        final_img = add_white_border(final_img, settings["padding_percent"])[0]
    if settings["compress"]:
        final_img = compress_short_side(final_img)

    # Name after the highest frame number, e.g. DSC_1234_Stacked.jpg
    numbers = []
    for fp in filepaths:
        match = re.search(r"(\d+)", Path(fp).stem)
        if match:
            numbers.append(int(match.group(1)))
    output_name = f"DSC_{max(numbers) if numbers else 0}_Stacked"
    if settings["compress"]:
        output_name = f"{output_name}_cmp"
    return final_img, settings["output_dir"] / f"{output_name}.jpg"


def _format_failures(failures, limit=15):
    text = "\n".join(failures[:limit])
    if len(failures) > limit:
        text += f"\n... and {len(failures) - limit} more"
    return text



# ----------------------------------------------------------------------
# Settings
# ----------------------------------------------------------------------

SETTINGS_DIR = (Path.home() / "AppData" / "Local" / "Aperture" if sys.platform == "win32"
                else Path.home() / ".config" / "Aperture")
SETTINGS_FILE = SETTINGS_DIR / "settings.json"

DETAIL_KEYS = ["ISO", "Shutter Speed", "F-stop", "Focal Length", "Date", "Time", "Camera Model", "Location", "Show Divider"]
MAX_RECENT_TITLES = 12
MAX_POSTED = 30
MAX_CAPTION_FORMATS = 20
LANGUAGES = ("EN", "JP")
THEMES = ("system", "light", "dark")
ACCENTS = ("sun", "coral", "mint", "sky", "violet", "graphite")


def default_settings():
    return {
        "root_dir": "",
        "app_language": "EN",
        "theme": "system",
        "ratio": "4:5",
        "format": "classic",     # see FORMAT_SUFFIXES
        "backdrop": "white",     # behind every format but classic
        "postcard": "caption",   # postcard design, see formats.POSTCARDS
        "stamped": False,
        "selected_details": {key: key in ("ISO", "Shutter Speed", "F-stop", "Focal Length", "Location") for key in DETAIL_KEYS},
        "detail_font": DEFAULT_DETAIL_FONT,
        "font_size_bottom": 3.0,
        "font_size_left": 3.0,
        "add_border": False,
        "padding_percent": 3.0,
        "compress": False,
        "recent_titles": [],
        "lineup": [],            # exports picked for posting: file names, in order
        "ig_name": "",           # name shown on the post preview in Exports
        "accent": "sun",
        "tile_size": 112,        # thumbnail size in the library panel (px)
        "panel_width": 296,      # library panel width (px)
        "panel_open": True,
        "tour_done": False,      # first-run tips seen
        "print_effects": True,   # printer, scanner and developing animations
        "dev_on_white": True,    # Develop shows photos on white
        "post_title": "",        # what is written under the next post
        "post_text": "",
        "post_auto": "",         # the part of post_text that came from a caption format
        "caption_formats": [{"name": "", "text": "Shot on {camera}\n{lens}\n\n#{camera}"}],     # see ui/js/caption.js
        "caption_format": 0,     # the one that fills itself in, -1 for none
        "gear_names": {"NIKON Z50_2": "NikonZ50II", "TTARTISAN 40mmF2.0Z": "TTartisan 40mm f/2"},   # EXIF -> the owner's spelling
        "posted": [],            # the latest posts, newest first: {names, at, link}
        "check_updates": True,   # ask GitHub for a new version at every start
        "update_told": "",       # the new version already pointed out once
        "window": None,
    }


def _clamp_number(value, low, high, fallback):
    try:
        number = float(value)
    except (TypeError, ValueError):
        return fallback
    if number != number:  # NaN
        return fallback
    return round(min(high, max(low, number)), 2)


def normalize_settings(raw):
    """Merge user/stored values over the defaults, dropping anything invalid."""
    settings = default_settings()
    if not isinstance(raw, dict):
        return settings
    if isinstance(raw.get("root_dir"), str):
        settings["root_dir"] = raw["root_dir"].strip()
    if raw.get("app_language") in LANGUAGES:
        settings["app_language"] = raw["app_language"]
    if raw.get("theme") in THEMES:
        settings["theme"] = raw["theme"]
    if raw.get("accent") in ACCENTS:
        settings["accent"] = raw["accent"]
    if raw.get("ratio") in RATIO_VALUES:
        settings["ratio"] = raw["ratio"]
    elif "wide_ratio" in raw:  # settings from very old versions
        settings["ratio"] = "1.91:1" if raw["wide_ratio"] else "4:5"
    if raw.get("format") in FORMAT_SUFFIXES:
        settings["format"] = raw["format"]
    if raw.get("backdrop") in formats.BACKDROPS:
        settings["backdrop"] = raw["backdrop"]
    if raw.get("postcard") in formats.POSTCARDS:
        settings["postcard"] = raw["postcard"]
    for key in ("stamped", "add_border", "compress", "panel_open", "tour_done", "print_effects", "dev_on_white", "check_updates"):
        if isinstance(raw.get(key), bool):
            settings[key] = raw[key]
    details = raw.get("selected_details")
    if isinstance(details, dict):
        for key in DETAIL_KEYS:
            if isinstance(details.get(key), bool):
                settings["selected_details"][key] = details[key]
    font = raw.get("detail_font")
    if isinstance(font, str) and (font in DETAIL_FONTS or (not DETAIL_FONTS and font.lower().endswith(FONT_EXTENSIONS))):
        settings["detail_font"] = font
    settings["font_size_bottom"] = _clamp_number(raw.get("font_size_bottom"), 1, 5, settings["font_size_bottom"])
    settings["font_size_left"] = _clamp_number(raw.get("font_size_left"), 1, 5, settings["font_size_left"])
    settings["padding_percent"] = _clamp_number(raw.get("padding_percent"), 1, 10, settings["padding_percent"])
    settings["tile_size"] = int(_clamp_number(raw.get("tile_size"), 72, 220, settings["tile_size"]))
    settings["panel_width"] = int(_clamp_number(raw.get("panel_width"), 220, 520, settings["panel_width"]))
    titles = raw.get("recent_titles")
    if isinstance(titles, list):
        cleaned = []
        for title in titles:
            title = str(title).strip()
            if title and title not in cleaned:
                cleaned.append(title)
        settings["recent_titles"] = cleaned[:MAX_RECENT_TITLES]
    for key, most in (("post_title", 200), ("post_text", 2200), ("post_auto", 2200)):
        if isinstance(raw.get(key), str):
            settings[key] = raw[key][:most]
    if isinstance(raw.get("caption_formats"), list):
        settings["caption_formats"] = [{"name": str(f.get("name") or "").strip()[:60], "text": f["text"][:2200]} for f in raw["caption_formats"]
                                       if isinstance(f, dict) and isinstance(f.get("text"), str) and f["text"].strip()][:MAX_CAPTION_FORMATS]
    if isinstance(raw.get("caption_format"), int):
        settings["caption_format"] = raw["caption_format"]
    if not 0 <= settings["caption_format"] < len(settings["caption_formats"]):
        settings["caption_format"] = -1
    if isinstance(raw.get("gear_names"), dict):
        settings["gear_names"] = {str(k): " ".join(v.split())[:80] for k, v in raw["gear_names"].items() if isinstance(v, str) and v.strip()}
    if isinstance(raw.get("posted"), list):
        settings["posted"] = [{"names": [str(n) for n in p["names"]], "at": p["at"], "link": p.get("link")} for p in raw["posted"]
                              if isinstance(p, dict) and isinstance(p.get("names"), list) and isinstance(p.get("at"), (int, float))][:MAX_POSTED]
    if isinstance(raw.get("update_told"), str):
        settings["update_told"] = raw["update_told"][:20]
    if isinstance(raw.get("ig_name"), str):
        settings["ig_name"] = re.sub(r"[^A-Za-z0-9._]", "", raw["ig_name"])[:30]
    lineup = raw.get("lineup")
    if isinstance(lineup, list):
        settings["lineup"] = list(dict.fromkeys(n for n in lineup if isinstance(n, str) and n))
    window = raw.get("window")
    if isinstance(window, dict) and all(isinstance(window.get(k), int) for k in ("x", "y", "width", "height")):
        settings["window"] = {k: window[k] for k in ("x", "y", "width", "height")}
        settings["window"]["maximized"] = bool(window.get("maximized"))
    return settings


def load_settings(path=None):
    import json
    path = Path(path or SETTINGS_FILE)
    try:
        with open(path, encoding="utf-8") as f:
            return normalize_settings(json.load(f))
    except FileNotFoundError:
        return default_settings()
    except Exception as e:
        print(f"Error loading settings: {e}")
        return default_settings()


def save_settings(settings, path=None):
    """Write settings atomically so a crash mid-save can't corrupt the file."""
    import json
    path = Path(path or SETTINGS_FILE)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = path.with_suffix(".json.tmp")
    with open(tmp_path, "w", encoding="utf-8") as f:
        json.dump(settings, f, indent=2, ensure_ascii=False)
    os.replace(tmp_path, path)


def remember_title(settings, title):
    title = (title or "").strip()
    if not title:
        return settings["recent_titles"]
    titles = [t for t in settings["recent_titles"] if t != title]
    settings["recent_titles"] = ([title] + titles)[:MAX_RECENT_TITLES]
    return settings["recent_titles"]


def build_render_settings(settings, title="", output_dir=None):
    """Turn app settings into the dict render_ratio_image / render_stitch expect."""
    ratio = settings.get("ratio") if settings.get("ratio") in RATIO_VALUES else "4:5"
    details = settings.get("selected_details") or {}
    return {
        "ratio": ratio,
        "target_ratio": RATIO_VALUES[ratio],
        "ratio_suffix": RATIO_SUFFIXES[ratio],
        "format": settings.get("format") if settings.get("format") in FORMAT_SUFFIXES else "classic",
        "backdrop": settings.get("backdrop") if settings.get("backdrop") in formats.BACKDROPS else "white",
        "postcard": settings.get("postcard") if settings.get("postcard") in formats.POSTCARDS else "caption",
        "include_details": bool(settings.get("stamped")),
        "custom_title": (title or "").strip(),
        "selected_details": {key: bool(details.get(key, False)) for key in DETAIL_KEYS},
        "detail_font": settings.get("detail_font") or DEFAULT_DETAIL_FONT,
        "font_size_bottom": float(settings.get("font_size_bottom", 3.0)),
        "font_size_left": float(settings.get("font_size_left", 3.0)),
        "add_border": bool(settings.get("add_border")),
        "padding_percent": float(settings.get("padding_percent", 3.0)),
        "compress": bool(settings.get("compress")),
        "output_dir": Path(output_dir) if output_dir else OUTPUT_DIR,
    }


# ----------------------------------------------------------------------
# Library listing, thumbnails, "already exported" lookup
# ----------------------------------------------------------------------

def extract_number(path):
    """Numeric part of names like DSC_1234.jpg (0 if none), used to sort newest first."""
    match = re.search(r"(\d+)", Path(path).stem)
    return int(match.group(1)) if match else 0


def list_photos(directory, extensions=IMAGE_EXTENSIONS, newest_first_by="number"):
    """Photos in a folder as plain dicts, newest first (by frame number or modification time)."""
    entries = []
    for entry in _scan_files(directory, extensions):
        try:
            stat = entry.stat()   # served from the directory listing on Windows: no extra disk access
        except OSError:
            continue
        entries.append({"path": entry.path, "name": entry.name, "stem": os.path.splitext(entry.name)[0],
                        "size": stat.st_size, "mtime": stat.st_mtime})
    if newest_first_by == "mtime":
        entries.sort(key=lambda e: e["mtime"], reverse=True)
    else:
        entries.sort(key=lambda e: (extract_number(e["name"]), e["name"]), reverse=True)
    return entries


def save_lineup(names, output_dir=None, posts_dir=None, label=None):
    """Copy exports into a new Edited/Posts/<date> folder as 01_name, 02_name... in the given order.

    Returns (folder, copied_count, failures). Never touches the exports or an earlier folder.
    """
    output_dir = Path(output_dir or OUTPUT_DIR)
    posts_dir = Path(posts_dir or get_edited_dir() / POSTS_SUBDIR)
    label = label or datetime.now().strftime("%Y-%m-%d")
    posts_dir.mkdir(parents=True, exist_ok=True)
    folder, number = posts_dir / label, 2
    while True:
        try:
            folder.mkdir()
            break
        except FileExistsError:
            folder = posts_dir / f"{label} ({number})"
            number += 1
    copied, failures = 0, []
    digits = max(2, len(str(len(names))))
    for index, name in enumerate(names, 1):
        try:
            if Path(name).name != name:
                raise ValueError("not a file in Staging")
            shutil.copy2(output_dir / name, folder / f"{index:0{digits}d}_{name}")
            copied += 1
        except (OSError, ValueError) as e:
            failures.append(f"{name}: {e}")
    if not copied and not any(folder.iterdir()):
        folder.rmdir()
    return folder, copied, failures


OUTPUT_VARIANTS = tuple(f"{suffix.lower()}{variant}" for suffix in FORMAT_SUFFIXES.values()
                        for variant in ("", "_stamped", "_cmp", "_stamped_cmp"))


def exported_ratios(stems, output_dir=None):
    """{stem: [ratio labels]} for photos that already have an output at that ratio."""
    output_dir = Path(output_dir or OUTPUT_DIR)
    output_stems = {p.stem.lower() for p in list_files_with_ext(output_dir, JPEG_EXTENSIONS)}
    result = {}
    for stem in stems:
        base = stem.lower()
        result[stem] = [
            label for label, suffix in RATIO_SUFFIXES.items()
            if any(f"{base}{suffix}{variant}" in output_stems for variant in OUTPUT_VARIANTS)
        ]
    return result


def folder_signature(directory, extensions=IMAGE_EXTENSIONS):
    """Cheap fingerprint of the files in a folder (names, sizes, mtimes); None if unreadable."""
    if not directory:
        return None
    items = []
    try:
        with os.scandir(directory) as entries:
            for entry in entries:
                if entry.is_file() and os.path.splitext(entry.name)[1].lower() in extensions:
                    info = entry.stat()  # served from the directory listing on Windows
                    items.append((entry.name, info.st_mtime_ns, info.st_size))
    except OSError:
        return None
    return frozenset(items)


def make_thumbnail(path, size):
    """Small upright RGB copy of an image, decoded at reduced resolution where possible."""
    img = open_image_upright(path, max_side=size)
    img.thumbnail((size, size), Image.Resampling.LANCZOS)
    return img


def encode_jpeg(image, quality=85):
    import io
    buffer = io.BytesIO()
    image.save(buffer, "JPEG", quality=quality)
    return buffer.getvalue()


# ----------------------------------------------------------------------
# Import from SD card
# ----------------------------------------------------------------------

def plan_transfer(sd_path, work_dir=None, nef_dir=None):
    """Work out which RAW files are new, i.e. numbered after the newest photo on this PC.

    JPGs count as "on this PC" too: earlier versions imported them, and a photo that was deleted
    from Develop must not come back because only its JPG was newer.
    """
    sd_path = Path(sd_path)
    local = (list_files_with_ext(Path(nef_dir or NEF_DIR), RAW_EXTENSIONS)
             + list_files_with_ext(Path(work_dir or WORK_DIR), JPEG_EXTENSIONS))
    newest_local = max((p.stem for p in local), default=None)

    def new_files(extensions):
        found = list_files_with_ext(sd_path, extensions)
        return sorted((p for p in found if newest_local is None or p.stem > newest_local), key=lambda p: p.name)

    def size_of(p):
        try:
            return p.stat().st_size
        except OSError:
            return 0

    nefs = new_files(RAW_EXTENSIONS)
    stems = {p.stem for p in nefs}
    return {
        "sd_path": sd_path,
        "newest_local": newest_local,
        "nefs": nefs,
        "jpg_only": sum(1 for p in new_files(JPEG_EXTENSIONS) if p.stem not in stems),   # shot without RAW: not imported
        "total_bytes": sum(size_of(p) for p in nefs),
        "first": nefs[0].name if nefs else None,
        "last": nefs[-1].name if nefs else None,
    }


def execute_transfer(plan, nef_dir=None, progress=None, should_cancel=None):
    """Copy a planned transfer. Returns counts, failures and whether it was cancelled.

    Files are copied in order and written as <name>.part first, so an interrupted import leaves no
    half-copied photo behind and the next one carries on where it stopped.
    """
    nef_dir = Path(nef_dir or NEF_DIR)
    nef_dir.mkdir(parents=True, exist_ok=True)
    sizes = []
    for source in plan["nefs"]:
        try:
            sizes.append(source.stat().st_size)
        except OSError:
            sizes.append(0)
    total, total_bytes = len(plan["nefs"]), max(1, sum(sizes))
    copied = copied_bytes = 0
    failures = []
    cancelled = False
    for index, (source, size) in enumerate(zip(plan["nefs"], sizes)):
        if should_cancel and should_cancel():
            cancelled = True
            break
        if progress:
            progress(index, total, copied_bytes, total_bytes, source.name)
        target = nef_dir / source.name
        partial = target.with_name(target.name + ".part")
        try:
            shutil.copy2(str(source), str(partial))
            os.replace(partial, target)
            copied += 1
        except Exception as e:
            failures.append(f"{source.name}: {e}")
            try:
                partial.unlink()
            except OSError:
                pass
        copied_bytes += size
    if progress and not cancelled:
        progress(total, total, total_bytes, total_bytes, "")
    return {"nefs": copied, "failures": failures, "cancelled": cancelled}


# ----------------------------------------------------------------------
# RAW files in Develop
# ----------------------------------------------------------------------

def list_raws(nef_dir=None, edited_dir=None):
    """RAW photos, newest first: when each was last edited (0 = never), whether Edited has an export of it, whether it is flagged or on the To Do list."""
    nef_dir = Path(nef_dir or NEF_DIR)
    edited_dir = Path(edited_dir or get_edited_dir())
    edited_at = {}
    for entry in _scan_files(nef_dir, (".json",)):
        if entry.name.lower().endswith(rawfile.SIDECAR_SUFFIX):
            edited_at[entry.name.lower()[:-len(rawfile.SIDECAR_SUFFIX)]] = entry.stat().st_mtime
    # DSC_0101.JPG, DSC_0101-2.JPG...: Lightroom and Aperture number further exports the same way.
    done = {re.sub(r"-\d+$", "", p.stem.lower()) for p in list_files_with_ext(edited_dir, IMAGE_EXTENSIONS)}
    entries = list_photos(nef_dir, extensions=RAW_EXTENSIONS)
    marks = {}
    for kind in rawfile.MARK_FILES:
        try:
            marks[kind] = rawfile.load_marks(nef_dir, kind)
        except rawfile.RawError as e:            # the photos still list; marking one reports the problem
            print(e)
            marks[kind] = set()
    for e in entries:
        stem = e["stem"].lower()
        e["edited_at"] = edited_at.get(stem, 0)
        for kind, names in marks.items():
            e[kind] = stem in names
        e["done"] = stem in done
    return entries


def raw_companions(nef_paths, work_dir=None):
    """Files that go with the given NEFs when they are deleted: Aperture's edits and the camera's JPG of the same shot."""
    wanted = {Path(p).stem.lower() for p in nef_paths}
    sidecars = [rawfile.sidecar_path(p) for p in nef_paths]
    jpgs = [p for p in list_files_with_ext(Path(work_dir or WORK_DIR), JPEG_EXTENSIONS) if p.stem.lower() in wanted]
    return [p for p in sidecars if p.exists()] + jpgs


def remove_files(paths, permanent=False):
    """Recycle (default) or permanently delete files. Returns (ok, removed_count, failures)."""
    paths = [Path(p) for p in paths if Path(p).exists()]
    if not paths:
        return True, 0, []
    failures = []
    if permanent:
        for path in paths:
            try:
                path.unlink()
            except OSError as e:
                failures.append(f"{path.name}: {e}")
        ok = not failures
    else:
        ok = send_to_recycle_bin(paths)
    removed = sum(1 for p in paths if not p.exists())
    return ok, removed, failures


# ----------------------------------------------------------------------
# Places
# ----------------------------------------------------------------------

def geocode(address):
    """Look up an address with OpenStreetMap (Nominatim). Returns (lat, lon) or None."""
    try:
        import geocoder
    except ImportError:
        return None
    result = geocoder.osm(address)
    if result.ok and result.latlng:
        return float(result.latlng[0]), float(result.latlng[1])
    return None
