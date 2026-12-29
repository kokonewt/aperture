"""AI Denoise for Develop: takes the noise out of a photo's sensor data and keeps its detail.

Runs Okeinla 1.2 (GPL-3.0, https://huggingface.co/AyedaOk/rawlab-models), a network trained on pairs of noisy and clean RAW
photos, on this PC: see models.py. It works on the colour mosaic, before demosaicing, where noise is still separate from
pixel to pixel, and does the demosaicing itself. Its 117 MB file is downloaded once, on first use.

The network sees the photo in tiles and isn't exact about brightness, so every tile is fitted to the original's local
averages, which noise hardly touches. Clipped highlights and the strength are up to the "linear" step in ui/js/gl.js.
"""
import threading
from collections import OrderedDict
from concurrent.futures import ThreadPoolExecutor

from models import Model
import raw as rawfile

MODEL = Model("okeinla-1.2.onnx",
              "https://huggingface.co/AyedaOk/rawlab-models/resolve/ffc92aa9edd581e2228cc2cbfeb3f1f05e50d92c/models/rawdenoise-okeinla-v1.2/1.2/model_bayer.onnx",
              117_179_233, "7ea8dc9e562eb554e11ad808f551bdc8989258e222bb3846c23d21ce8acf9543")

# In cells of 2 x 2 sensor pixels:
TILE = 512              # what the network takes
RIM = 32                # outermost part of a tile, not used: the network can't see beyond it
FADE = 64               # tiles overlap this much and fade into each other
BLOCK = 16              # averages for the fit are taken over blocks this size
CLIPPED = 0.97          # sensor values from here on say nothing about the real brightness
KEEP = 2                # photos kept in memory (~124 MB each)


class _Stopped(Exception):
    pass


def _blocks(np, a, size):
    """Averages over size x size blocks of (..., h, w); a remainder at the edges is left out."""
    h, w = a.shape[-2] // size, a.shape[-1] // size
    return a[..., :h * size, :w * size].reshape(*a.shape[:-2], h, size, w, size).mean((-3, -1))


def _halved(a):
    return (a[..., 0::2, 0::2] + a[..., 1::2, 0::2] + a[..., 0::2, 1::2] + a[..., 1::2, 1::2]) / 4


def _fit(np, got, want, sure):
    """Per colour, the factor and offset that bring block averages of the network's picture closest to the original's."""
    pairs = []
    for g, w, known in zip(got, want, sure):
        weight = known / (np.abs(w) + 0.004)     # relative errors count, down to the noise in black
        total = weight.sum()
        mg, mw = (weight * g).sum() / total, (weight * w).sum() / total
        level = mw / (mg or 1)                   # the network's own scale is arbitrary, and can be negative
        spread = (weight * (g - mg) ** 2).sum()
        slope = (weight * (g - mg) * (w - mw)).sum() / spread / level if spread * level else 1
        factor = level * min(1.4, max(0.7, slope))
        pairs.append((factor, mw - factor * mg))
    return pairs


def _smooth(np, a, sigma):
    """Gaussian blur of the last two axes, edges repeated."""
    reach = np.arange(-int(sigma * 3 + 1), int(sigma * 3 + 1) + 1)
    weights = np.exp(-reach ** 2 / (2 * sigma * sigma))
    for _ in range(2):
        at = np.arange(a.shape[-1])
        blur = np.zeros((len(at), len(at)), np.float32)
        for step, weight in zip(reach, weights / weights.sum()):
            blur[at, (at + step).clip(0, at[-1])] += weight
        a = (a @ blur.T).swapaxes(-1, -2)        # the other axis next, and back
    return a


def _compute(sensor, step):
    """A photo without its noise, encoded like raw._Sensor.full(). step(done, total) is called for every tile."""
    import numpy as np
    from PIL import Image
    m = sensor.mosaic
    cells = np.stack([m[0::2, 0::2], m[0::2, 1::2], m[1::2, 0::2], m[1::2, 1::2]]).astype(np.float32)
    cells = (cells - sensor.black) / (sensor.white - sensor.black)
    _, h, w = cells.shape
    used = TILE - 2 * RIM
    ys, xs = range(0, max(1, h - FADE), used - FADE), range(0, max(1, w - FADE), used - FADE)
    cells = np.pad(cells, ((0, 0), (RIM, ys[-1] + TILE - RIM - h), (RIM, xs[-1] + TILE - RIM - w)), mode="symmetric")
    want = np.stack([cells[0], (cells[1] + cells[2]) / 2, cells[3]])        # noisy, but right on average
    sure = (np.stack([cells[0], np.maximum(cells[1], cells[2]), cells[3]]) < CLIPPED).astype(np.float32)
    out = np.zeros((3, h * 2, w * 2), np.float32)
    ramp = (np.arange(FADE * 2, dtype=np.float32) + 0.5) / (FADE * 2)
    ramp = ramp * ramp * (3 - 2 * ramp)
    adding = threading.Lock()

    def place(tile, y, x):
        """Fit the used part of a tile and blend it in; what lies over the photo's edge is dropped."""
        tile = tile[:, RIM * 2:-RIM * 2, RIM * 2:-RIM * 2]
        area = np.s_[:, y + RIM:y + RIM + used, x + RIM:x + RIM + used]
        got, wanted, known = (_blocks(np, a, BLOCK) for a in (_halved(tile), want[area], sure[area]))
        pairs = _fit(np, got, wanted, (known > 0.98) + 1e-4)
        th, tw = min(used, h - y), min(used, w - x)
        tile = tile[:, :th * 2, :tw * 2]
        fade_y, fade_x = np.ones(th * 2, np.float32), np.ones(tw * 2, np.float32)
        for fade, at, last in ((fade_y, y, ys[-1]), (fade_x, x, xs[-1])):
            if at:
                fade[:FADE * 2] = ramp
            if at != last:
                fade[-FADE * 2:] = ramp[::-1]
        fitted = [(a * layer + b) * fade_y[:, None] * fade_x for layer, (a, b) in zip(tile, pairs)]
        with adding:
            for layer, add in zip(out, fitted):
                layer[y * 2:(y + th) * 2, x * 2:(x + tw) * 2] += add

    with ThreadPoolExecutor(3) as pool:
        jobs = []
        for i, (y, x) in enumerate((y, x) for y in ys for x in xs):
            step(i, len(ys) * len(xs))
            tile = MODEL.run(np.clip(cells[None, :, y:y + TILE, x:x + TILE], 0, 1))[0]
            jobs.append(pool.submit(place, tile.astype(np.float32), y, x))
        for job in jobs:
            job.result()

        # What is left of the error at scales where the noise averages out: shifts of brightness and colour from tile to tile and
        # within one. From coarse to fine, and only as far as they stand out from what noise still does to such an average.
        half, inside = BLOCK // 2, np.s_[:, RIM:RIM + h, RIM:RIM + w]
        error = (want[inside] - _halved(out)) * sure[inside]
        trust, error, squares = (_blocks(np, a, half) for a in (sure[inside], error, error * error))
        off = np.zeros_like(error)
        for wide in (16, 6.5, 2.6):
            weight = _smooth(np, trust, wide) + 1e-3
            shift = _smooth(np, error - off * trust, wide) / weight
            chance = _smooth(np, squares, wide) / weight / (half * half * 4 * np.pi * wide * wide)
            off += shift * np.minimum(1, weight * 2) * np.clip(1 - 9 * chance / (shift * shift + 1e-20), 0, 1)
        most, result = max(sensor.wb), np.empty((h * 2, w * 2, 3), np.uint16)
        size, box = (w * 2, h * 2), (0, 0, w / half, h / half)

        def finish(c):
            shift = np.asarray(Image.fromarray(np.pad(off[c], 1, mode="edge")).resize(size, Image.Resampling.BILINEAR, tuple(v + 1 for v in box)))
            scale = sensor.wb[c] / most * 65535 / sensor.white
            result[..., c] = np.clip((out[c] + shift) * ((sensor.white - sensor.black) * scale) + (sensor.black * scale + 0.5), 0, 65535)
        list(pool.map(finish, range(3)))
    return result


_kept = OrderedDict()                            # (path, mtime) -> pixels
_busy = threading.Lock()                         # one photo at a time


def clean(path, progress=lambda percent: None, cancelled=lambda: False):
    """A photo without its noise as full-size RGB, laid out like raw.load_full(); None when cancelled() came true meanwhile."""
    key = rawfile.stamp(path)

    def step(done, total):
        if cancelled():
            raise _Stopped
        progress(done * 100 // total)
    with _busy:
        if key not in _kept:
            try:
                step(0, 1)
                _kept[key] = _compute(rawfile.Sensor(path), step)
            except _Stopped:
                return None
            while len(_kept) > KEEP:
                _kept.popitem(last=False)
        _kept.move_to_end(key)
        return _kept[key]


def halved(pixels):
    """The same for the live view: half the size, like raw.load_half()'s picture."""
    import numpy as np
    total = pixels[0::2, 0::2].astype(np.uint32) + pixels[1::2, 0::2] + pixels[0::2, 1::2] + pixels[1::2, 1::2]
    return ((total + 2) >> 2).astype(np.uint16)
