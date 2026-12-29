"""RAW (NEF) support: what Develop needs from a file, apart from the picture maths itself.

- Reads a NEF's container directly: embedded JPEG previews, EXIF and Nikon's lens correction data.
- Decodes the sensor data. Nikon's High Efficiency files go through ticoraw; other NEFs through rawpy.
- Keeps edits in small "<name>.aperture.json" files next to each NEF, and two short lists per folder: the flagged
  photos in "aperture-flags.json" and the To Do list in "aperture-todo.json". The NEF itself is never written.

The look (tone, colour, detail, crop) is computed on the graphics card by ui/js/gl.js, for the live
view and for exports alike, so both always match. numpy, rawpy and ticoraw are imported on first use:
they are only needed once a photo is opened in Develop.
"""
import io
import json
import mmap
import os
import struct
import threading
from collections import OrderedDict
from pathlib import Path

from PIL import Image, ImageCms

SIDECAR_SUFFIX = ".aperture.json"
MARK_FILES = {"flagged": "aperture-flags.json", "todo": "aperture-todo.json"}
EXPORT_QUALITY = 95
HALF_CACHE = 6          # decoded photos kept in memory (~31 MB each)

# Adobe's XYZ (D65) -> camera matrix for the Z50 II, for files ticoraw doesn't handle.
Z50_2_MATRIX = [[1.164, -0.4829, -0.1079], [-0.5107, 1.3006, 0.2325], [-0.0972, 0.1711, 0.738]]


class RawError(Exception):
    """A photo that can't be developed, with a message worth showing."""


# ----------------------------------------------------------------------
# The NEF container (TIFF)
# ----------------------------------------------------------------------

_TYPE_SIZE = {1: 1, 2: 1, 3: 2, 4: 4, 5: 8, 6: 1, 7: 1, 8: 2, 9: 4, 10: 8, 11: 4, 12: 8, 13: 4}
_TYPE_CODE = {1: "B", 3: "H", 4: "I", 6: "b", 8: "h", 9: "i", 13: "I"}
_NEF_INFO, _DISTORTION, _VIGNETTE = 0xC7D5, 0x05, 0x06

# EXIF worth carrying into an exported JPG. MakerNote and anything describing the NEF's own layout stay behind.
_KEEP_0TH = (0x010F, 0x0110, 0x0132, 0x013B, 0x8298)
_KEEP_EXIF = (0x829A, 0x829D, 0x8822, 0x8827, 0x8830, 0x8832, 0x9000, 0x9003, 0x9004, 0x9010, 0x9011, 0x9012, 0x9204, 0x9205,
              0x9207, 0x9208, 0x9209, 0x920A, 0x9290, 0x9291, 0x9292, 0xA402, 0xA403, 0xA404, 0xA405, 0xA406, 0xA432, 0xA433, 0xA434)


def _ifd(buf, base, offset, e):
    """{tag: (type, count, data offset, byte length)} for the directory at base + offset."""
    start = base + offset
    count = struct.unpack_from(e + "H", buf, start)[0]
    entries = {}
    for i in range(count):
        at = start + 2 + 12 * i
        tag, kind, n = struct.unpack_from(e + "HHI", buf, at)
        size = _TYPE_SIZE.get(kind, 1) * n
        entries[tag] = (kind, n, at + 8 if size <= 4 else base + struct.unpack_from(e + "I", buf, at + 8)[0], size)
    return entries


def _value(buf, entry, e):
    """A tag's value the way piexif writes it: int, tuple, (num, den) or bytes."""
    kind, n, at, size = entry
    if kind in (2, 7):
        data = bytes(buf[at:at + size])
        return data.rstrip(b"\0") if kind == 2 else data
    if kind in (5, 10):
        flat = struct.unpack_from(e + ("I" if kind == 5 else "i") * 2 * n, buf, at)
        pairs = tuple(zip(flat[::2], flat[1::2]))
        return pairs[0] if n == 1 else pairs
    values = struct.unpack_from(e + _TYPE_CODE[kind] * n, buf, at)
    return values[0] if n == 1 else values


def _ints(value):
    return value if isinstance(value, tuple) else (value,)


def _lens(buf, entry):
    """Nikon's own correction for this shot, or None: d (distortion), v (vignetting), vs (vignetting strength).

    With r = 1 at the corner, a corrected point at radius r comes from r * (1 + d0 r^4 + d1 r^3 + d2 r^2 + d3 r)
    on the sensor; vignetting is the gain 1 + v0 r^8 + ... + v7 r, applied at strength vs. The layout isn't
    documented: it was worked out by matching the camera's own JPEGs.
    """
    try:
        block = bytes(buf[entry[2]:entry[2] + entry[3]])
        at = next(i for i in (block.find(b"II*\0"), block.find(b"MM\0*")) if i >= 0)
        e = "<" if block[at:at + 2] == b"II" else ">"
        tags = _ifd(block, at, struct.unpack_from(e + "I", block, at + 4)[0], e)

        def coefficients(tag, wanted):
            start = tags[tag][2]
            n = struct.unpack_from(e + "I", block, start + 16)[0]
            if n != wanted:
                raise ValueError(f"unexpected lens data ({n} terms)")
            pairs = struct.unpack_from(e + "ii" * n, block, start + 20)
            return [a / b if b else 0.0 for a, b in zip(pairs[::2], pairs[1::2])]

        distortion, vignette = coefficients(_DISTORTION, 4), coefficients(_VIGNETTE, 8)
        num, den = struct.unpack_from(e + "II", block, tags[_VIGNETTE][2] + tags[_VIGNETTE][3] - 20)
        strength = num / den if den else 0.0
        if max(map(abs, distortion)) > 0.5 or not 0 <= strength <= 1:
            return None
        return {"d": distortion, "v": vignette, "vs": strength}
    except (KeyError, StopIteration, ValueError, struct.error):
        return None


class Nef:
    """What a NEF says about itself, read without touching the sensor data."""

    def __init__(self, path):
        self.path = Path(path)
        with open(path, "rb") as f, mmap.mmap(f.fileno(), 0, access=mmap.ACCESS_READ) as buf:
            order = {b"II": "<", b"MM": ">"}.get(bytes(buf[:2]))
            if order is None:
                raise RawError("not a NEF file")
            try:
                self._read(buf, order)
            except (KeyError, struct.error, IndexError) as error:
                raise RawError(f"damaged NEF file ({error})") from error

    def _read(self, buf, e):
        root = _ifd(buf, 0, struct.unpack_from(e + "I", buf, 4)[0], e)
        exif = _ifd(buf, 0, _value(buf, root[0x8769], e), e)
        gps = _ifd(buf, 0, _value(buf, root[0x8825], e), e) if 0x8825 in root else {}
        self.orientation = _value(buf, root[0x0112], e) if 0x0112 in root else 1
        self.exif = {
            "0th": {t: _value(buf, root[t], e) for t in _KEEP_0TH if t in root},
            "Exif": {t: _value(buf, exif[t], e) for t in _KEEP_EXIF if t in exif},
            "GPS": {t: _value(buf, entry, e) for t, entry in gps.items() if t <= 0x1F},
        }
        self.lens = None
        self.previews = []                       # (offset, length), smallest first
        for offset in _ints(_value(buf, root[0x014A], e)):
            sub = _ifd(buf, 0, offset, e)
            if 0x0201 in sub and 0x0202 in sub:
                self.previews.append((_value(buf, sub[0x0201], e), _value(buf, sub[0x0202], e)))
            if _NEF_INFO in sub:
                self.lens = _lens(buf, sub[_NEF_INFO])
        self.previews = sorted((p for p in self.previews if p[1]), key=lambda p: p[1])

    @property
    def iso(self):
        iso = _ints(self.exif["Exif"].get(0x8827, 100))[0]
        return self.exif["Exif"].get(0x8832, iso) if iso >= 65535 else iso    # 16 bits: the real value is elsewhere

    def preview(self, max_side):
        """The smallest embedded camera JPEG that still covers max_side, as JPEG bytes."""
        data = None
        with open(self.path, "rb") as f:
            for offset, length in self.previews:
                f.seek(offset)
                data = f.read(length)
                with Image.open(io.BytesIO(data)) as image:
                    if max(image.size) >= max_side:
                        break
        if data is None:
            raise RawError("no preview inside this file")
        return data


def open_preview(path, max_side):
    """The camera's own rendering of a NEF, upright and in RGB, at least max_side long where possible."""
    nef = Nef(path)
    image = Image.open(io.BytesIO(nef.preview(max_side)))
    if max_side < max(image.size):
        image.draft("RGB", (max_side, max_side * min(image.size) // max(image.size)))
    turn = {3: Image.Transpose.ROTATE_180, 6: Image.Transpose.ROTATE_270, 8: Image.Transpose.ROTATE_90}.get(nef.orientation)
    image = image.convert("RGB")
    return image.transpose(turn) if turn else image


def exif_fields(path):
    """EXIF in the shape core.get_photo_details() works with."""
    nef = Nef(path)
    root, exif, gps = nef.exif["0th"], nef.exif["Exif"], nef.exif["GPS"]
    return {
        "make": root.get(0x010F), "model": root.get(0x0110), "lens": exif.get(0xA434), "keywords": None, "iso": nef.iso, "exposure": exif.get(0x829A), "fnumber": exif.get(0x829D),
        "focal": exif.get(0x920A), "datetime": exif.get(0x9003), "lat": gps.get(2), "lat_ref": gps.get(1),
        "lon": gps.get(4), "lon_ref": gps.get(3), "alt": gps.get(6), "alt_ref": gps.get(5),
    }


# ----------------------------------------------------------------------
# Sensor data
# ----------------------------------------------------------------------

class Sensor:
    """An undeveloped photo: the colour mosaic, cropped to the picture, with its levels and colour data."""

    def __init__(self, path):
        import numpy as np
        try:
            import rawpy
            import ticoraw
        except ImportError as error:
            raise RawError(f"RAW support is not installed ({error.name}); see tools/install_raw.bat") from error
        self._np, self._rawpy = np, rawpy
        self.path = str(path)
        try:
            raw = ticoraw.read(self.path)
            self.high_efficiency = True
            mosaic, crop = raw.raw_image, raw.crop
            self.black, self.white = raw.black_level_per_channel[0], raw.white_level
            wb, self.matrix = raw.camera_whitebalance, raw.color_matrix
        except ticoraw.Unsupported:              # lossless and uncompressed NEFs
            self.high_efficiency = False
            with rawpy.imread(self.path) as raw:
                mosaic, crop = raw.raw_image_visible.copy(), (16, 8, 5568, 3712) if raw.sizes.width == 5600 else None
                self.black, self.white, wb = raw.black_level_per_channel[0], raw.white_level, raw.camera_whitebalance
                matrix = raw.rgb_xyz_matrix[:3]
                self.matrix = matrix if np.any(matrix) else None
        except ticoraw.TicoError as error:
            raise RawError(str(error)) from error
        x, y, w, h = crop or (0, 0, mosaic.shape[1], mosaic.shape[0])
        self.crop = (x, y, w & ~1, h & ~1)       # x and y are even, so the pattern still starts on red
        self.mosaic = mosaic[y:y + self.crop[3], x:x + self.crop[2]]
        self.wb = [wb[0] / wb[1], 1.0, wb[2] / wb[1]] if wb and wb[1] else [2.0, 1.0, 1.5]
        self.matrix = np.asarray(self.matrix if self.matrix is not None else Z50_2_MATRIX, dtype=float)

    def half(self):
        """Half-size RGB, one pixel per 2x2 cell: untouched sensor values, ready in milliseconds."""
        np, m = self._np, self.mosaic
        out = np.empty((m.shape[0] // 2, m.shape[1] // 2, 3), np.uint16)
        out[..., 0] = m[0::2, 0::2]
        out[..., 1] = (m[0::2, 1::2] + m[1::2, 0::2] + 1) >> 1      # 14-bit values: the sum fits
        out[..., 2] = m[1::2, 1::2]
        return out

    def full(self):
        """Full-size RGB from the AHD demosaic, still in camera colours, scaled so nothing is clipped.

        The black level stays in (user_black=0) and is taken off later: removing it here would cut off the
        lower half of the noise, which turns dark areas of high-ISO photos magenta.
        """
        import ticoraw
        rawpy = self._rawpy
        source = io.BytesIO(ticoraw.to_dng(self.path, preview=False, compression="uncompressed")) if self.high_efficiency else self.path
        with rawpy.imread(source) as raw:
            rgb = raw.postprocess(
                demosaic_algorithm=rawpy.DemosaicAlgorithm.AHD, output_color=rawpy.ColorSpace.raw, output_bps=16, gamma=(1, 1),
                user_wb=[self.wb[0], 1.0, self.wb[2], 1.0], highlight_mode=rawpy.HighlightMode.Ignore, no_auto_bright=True,
                user_black=0, adjust_maximum_thr=0.0,          # otherwise the white level follows each photo's brightest pixel
                user_flip=0)
        x, y, w, h = self.crop
        return rgb[y:y + h, x:x + w]


_half_cache = OrderedDict()                      # (path, mtime) -> (info, pixels)
_half_lock = threading.Lock()


def stamp(path):
    return os.path.normcase(str(path)), os.stat(path).st_mtime_ns


def load_half(path):
    """(info, pixels) of a photo for the live view, cached. info describes both sizes; see describe()."""
    key = stamp(path)
    with _half_lock:
        hit = _half_cache.get(key)
        if hit is None:
            sensor = Sensor(path)
            pixels = sensor.half()
            scale = 1.0 / (sensor.white - sensor.black)
            most, white = max(sensor.wb), sensor.white
            info = {
                "width": sensor.crop[2], "height": sensor.crop[3], "wb": sensor.wb, "matrix": sensor.matrix.tolist(),
                # (value - offset) * gain = linear camera colours, white-balanced as shot, 1.0 = where green clips
                "half": {"w": pixels.shape[1], "h": pixels.shape[0], "offset": [sensor.black] * 3, "gain": [scale * m for m in sensor.wb]},
                "full": {"w": sensor.crop[2], "h": sensor.crop[3], 
                         "offset": [sensor.black * m / most * 65535 / white for m in sensor.wb], "gain": [scale * most * white / 65535] * 3},
            }
            hit = _half_cache[key] = (info, pixels.tobytes())
            while len(_half_cache) > HALF_CACHE:
                _half_cache.popitem(last=False)
        _half_cache.move_to_end(key)
        return hit


def load_full(path):
    return Sensor(path).full().tobytes()


def describe(path):
    """Everything the page needs to develop a photo, apart from its pixels."""
    info = dict(load_half(path)[0])
    nef = Nef(path)
    info.update(orientation=nef.orientation, lens=nef.lens, iso=nef.iso, edits=load_edits(path), defaults=default_edits(nef.iso))
    return info


# ----------------------------------------------------------------------
# Edits
# ----------------------------------------------------------------------

EDIT_RANGES = {
    "exposure": (-5, 5), "contrast": (-100, 100), "highlights": (-100, 100), "shadows": (-100, 100), "whites": (-100, 100),
    "blacks": (-100, 100), "temp": (2000, 15000), "tint": (-150, 150), "vibrance": (-100, 100), "saturation": (-100, 100),
    "texture": (-100, 100), "clarity": (-100, 100), "dehaze": (-100, 100), "vignette": (-100, 100),
    "sharpen": (0, 150), "nr_luma": (0, 100), "nr_color": (0, 100), "angle": (-45, 45),
    "ai_denoise": (1, 100),                              # AI Denoise (denoise.py) at this strength, in place of nr_luma and nr_color; missing = off
    # The colour mixer: hue, saturation and luminance of eight colours (same list in ui/js/gl.js)
    **{f"mix_{color}_{part}": (-100, 100) for color in ("red", "orange", "yellow", "green", "aqua", "blue", "purple", "magenta") for part in "hsl"},
    # Colour grading: hue, saturation and luminance for shadows, midtones, highlights and the whole picture
    **{f"grade_{zone}_{part}": limits for zone in "smhg" for part, limits in (("h", (0, 360)), ("s", (0, 100)), ("l", (-100, 100)))},
    "grade_blend": (0, 100), "grade_balance": (-100, 100), "grain": (0, 100), "grain_size": (0, 100),
}
# Masks: where each one is, and what it changes there. Places are measured on the sensor from its centre, in units of its long side.
_SPOT, _REACH = (-3, 3), (0.002, 3)
MASK_SHAPES = {
    "subject": {}, "brush": {},
    "linear": {"x0": _SPOT, "y0": _SPOT, "x1": _SPOT, "y1": _SPOT},                                  # full effect at 0, none from 1 on
    "radial": {"x": _SPOT, "y": _SPOT, "rx": _REACH, "ry": _REACH, "angle": (-360, 360), "feather": (0, 100)},
}
MASK_VALUES = {"exposure": (-4, 4), **{key: (-100, 100) for key in ("contrast", "highlights", "shadows", "temp", "tint", "saturation", "texture", "clarity", "dehaze")},
               "white": (0, 100)}                                                                    # same list in ui/js/gl.js
MASK_MAX, STROKES_MAX, STROKE_POINTS_MAX = 8, 400, 4000
GEOMETRY_KEYS = ("crop", "angle", "turns", "ratio")      # belong to one photo: never pasted onto others


def default_edits(iso):
    """Values an untouched photo starts from. Noise reduction follows the ISO; the rest is neutral."""
    stops = 0
    while iso >= 1600 and stops < 7:
        iso, stops = iso / 2, stops + 1
    return {"sharpen": 40, "nr_luma": min(60, stops * 10), "nr_color": 25 + stops * 5, "lens": True, "grade_blend": 50, "grain_size": 25}


def _number(value, low, high):
    if isinstance(value, bool) or not isinstance(value, (int, float)) or value != value:
        return None
    return round(min(high, max(low, float(value))), 4)


def _normalize_masks(raw):
    masks = []
    for mask in raw if isinstance(raw, list) else []:
        shape = MASK_SHAPES.get(mask.get("type")) if isinstance(mask, dict) and isinstance(mask.get("type"), str) else None
        if shape is None or len(masks) == MASK_MAX:
            continue
        kept = {"type": mask["type"], **{key: _number(mask.get(key), *limits) for key, limits in shape.items()}}
        if None in kept.values():
            continue
        if mask.get("invert") is True:
            kept["invert"] = True
        for key, limits in MASK_VALUES.items():
            value = _number(mask.get(key), *limits)
            if value:
                kept[key] = value
        strokes = []                             # brush: e = erase, r = radius, s = softness, p = x, y, x, y...
        for stroke in mask["strokes"][:STROKES_MAX] if isinstance(mask.get("strokes"), list) else []:
            points = stroke.get("p") if isinstance(stroke, dict) else None
            if not isinstance(points, list) or not 2 <= len(points) <= STROKE_POINTS_MAX * 2 or len(points) % 2:
                continue
            clean = {"r": _number(stroke.get("r"), 0.001, 1), "s": _number(stroke.get("s"), 0, 1)}
            points = [_number(v, *_SPOT) for v in points]
            if None not in clean.values() and None not in points:
                strokes.append({**({"e": True} if stroke.get("e") is True else {}), **clean, "p": points})
        if strokes:
            kept["strokes"] = strokes
        masks.append(kept)
    return masks


def normalize_edits(raw):
    """Keep only valid values; whatever is missing means "default"."""
    edits = {}
    if not isinstance(raw, dict):
        return edits

    for key, (low, high) in EDIT_RANGES.items():
        value = _number(raw.get(key), low, high)
        if value is not None:
            edits[key] = value
    if ("temp" in edits) != ("tint" in edits):           # one means nothing without the other
        edits.pop("temp", None)
        edits.pop("tint", None)
    if isinstance(raw.get("lens"), bool):
        edits["lens"] = raw["lens"]
    if raw.get("turns") in (1, 2, 3):
        edits["turns"] = int(raw["turns"])
    if isinstance(raw.get("ratio"), str) and len(raw["ratio"]) <= 8:
        edits["ratio"] = raw["ratio"]
    curve = raw.get("curve")
    if isinstance(curve, list) and 2 <= len(curve) <= 16:
        points = [[_number(v, 0, 1) for v in p] for p in curve if isinstance(p, (list, tuple)) and len(p) == 2]
        if len(points) == len(curve) and all(None not in p for p in points) and all(a[0] < b[0] for a, b in zip(points, points[1:])):
            edits["curve"] = points
    crop = raw.get("crop")
    if isinstance(crop, dict):
        box = {k: _number(crop.get(k), *limits) for k, limits in (("x", (-1, 1)), ("y", (-1, 1)), ("w", (0.01, 1.5)), ("h", (0.01, 1.5)))}
        if None not in box.values():
            edits["crop"] = box
    masks = _normalize_masks(raw.get("masks"))
    if masks:
        edits["masks"] = masks
    return edits


def sidecar_path(path):
    path = Path(path)
    return path.with_name(path.stem + SIDECAR_SUFFIX)


def load_edits(path):
    try:
        with open(sidecar_path(path), encoding="utf-8") as f:
            return normalize_edits(json.load(f).get("edits"))
    except FileNotFoundError:
        return {}
    except (OSError, ValueError, AttributeError) as error:
        raise RawError(f"the edits saved for this photo can't be read ({error})") from error


def save_edits(path, edits):
    """Write (or, when nothing is left to keep, remove) a photo's edits. Returns what was kept."""
    edits = normalize_edits(edits)
    target = sidecar_path(path)
    if not edits:
        target.unlink(missing_ok=True)
        return edits
    partial = target.with_name(target.name + ".part")
    with open(partial, "w", encoding="utf-8") as f:
        json.dump({"version": 1, "edits": edits}, f, indent=1)
    os.replace(partial, target)
    return edits


def look_of(edits):
    """The part of some edits that can go onto other photos: everything but crop and rotation."""
    return {k: v for k, v in normalize_edits(edits).items() if k not in GEOMETRY_KEYS}


def paste_edits(path, edits, merge=False):
    """Give a photo another one's edits, keeping its own crop and rotation. merge: also keep whatever edits doesn't mention."""
    kept = {k: v for k, v in load_edits(path).items() if merge or k in GEOMETRY_KEYS}
    return save_edits(path, {**kept, **look_of(edits)})


def load_presets(path):
    """Saved looks: [{"name", "edits"}]. They have a file of their own because older versions drop settings they don't know."""
    try:
        with open(path, encoding="utf-8") as f:
            return normalize_presets(json.load(f)["presets"])
    except (OSError, ValueError, KeyError, TypeError):
        return []


def normalize_presets(raw):
    presets = []
    for preset in raw if isinstance(raw, list) else []:
        name = str(preset.get("name") or "").strip()[:60] if isinstance(preset, dict) else ""
        look = look_of(preset.get("edits")) if name else {}
        if look and name not in [p["name"] for p in presets]:
            presets.append({"name": name, "edits": look})
    return presets


def save_presets(path, raw):
    presets, path = normalize_presets(raw), Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    partial = path.with_name(path.name + ".part")
    with open(partial, "w", encoding="utf-8") as f:
        json.dump({"version": 1, "presets": presets}, f, indent=1, ensure_ascii=False)
    os.replace(partial, path)
    return presets


# ----------------------------------------------------------------------
# Marks: the photos worth keeping (flagged) and those to work on next (todo), one short list each per folder
# ----------------------------------------------------------------------

_marks_lock = threading.Lock()


def load_marks(folder, kind):
    """Photos of a folder that are "flagged" or "todo", as lower-case names without extension."""
    try:
        with open(Path(folder) / MARK_FILES[kind], encoding="utf-8") as f:
            return {name.lower() for name in json.load(f)[kind]}
    except FileNotFoundError:
        return set()
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as error:
        raise RawError(f"{MARK_FILES[kind]} can't be read ({error})") from error


def set_marks(paths, kind, on):
    """Put photos on a list (flagged, todo) or take them off."""
    folders = {}
    for path in map(Path, paths):
        folders.setdefault(path.parent, set()).add(path.stem.lower())
    with _marks_lock:
        for folder, names in folders.items():
            before = load_marks(folder, kind)
            after = before | names if on else before - names
            if after == before:
                continue
            target = folder / MARK_FILES[kind]
            partial = target.with_name(target.name + ".part")
            with open(partial, "w", encoding="utf-8") as f:
                json.dump({"version": 1, kind: sorted(after)}, f, indent=1, ensure_ascii=False)
            os.replace(partial, target)


# ----------------------------------------------------------------------
# Export
# ----------------------------------------------------------------------

def _unused_name(folder, stem):
    """DSC_0101.JPG, or DSC_0101-2.JPG and so on: exports never replace a file (same scheme as Lightroom)."""
    n = 1
    while True:
        target = folder / f"{stem}{'' if n == 1 else f'-{n}'}.JPG"
        try:
            with open(target, "xb"):             # reserves the name, even with another export running
                return target
        except FileExistsError:
            n += 1


def save_export(path, pixels, width, height, folder):
    """Save developed RGB pixels as a JPG with the photo's EXIF. Returns the new file's path."""
    import piexif
    if width < 1 or height < 1 or len(pixels) != width * height * 3:
        raise RawError("incomplete picture data")
    image = Image.frombytes("RGB", (width, height), pixels)
    source = Nef(path).exif
    exif = {
        "0th": {**source["0th"], piexif.ImageIFD.Orientation: 1, piexif.ImageIFD.Software: b"Aperture"},
        "Exif": {**source["Exif"], piexif.ExifIFD.PixelXDimension: width, piexif.ExifIFD.PixelYDimension: height, piexif.ExifIFD.ColorSpace: 1},
        "GPS": source["GPS"],
    }
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    target = _unused_name(folder, Path(path).stem)
    partial = target.with_name(target.name + ".part")
    try:
        image.save(partial, "JPEG", quality=EXPORT_QUALITY, subsampling=0, exif=piexif.dump(exif),
                   icc_profile=ImageCms.ImageCmsProfile(ImageCms.createProfile("sRGB")).tobytes())
        os.replace(partial, target)
    except Exception:
        for leftover in (partial, target):
            leftover.unlink(missing_ok=True)
        raise
    return target
