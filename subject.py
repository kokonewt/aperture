"""Finds the subject of a photo, for one-click masks in Develop.

Runs BiRefNet (MIT licence, https://github.com/ZhengPeng7/BiRefNet) on this PC: see models.py. Its 490 MB file is downloaded
once, on first use.

A result is a 1024 x 1024 grey picture (255 = subject) that covers the whole frame as the sensor recorded it. Results are
kept in the settings folder, so a photo is only looked at once.
"""
import hashlib
import os
import threading
from pathlib import Path

import core
from models import Model

MODEL = Model("birefnet-fp16.onnx",
              "https://huggingface.co/onnx-community/BiRefNet-ONNX/resolve/534d3c82d3bb8b2f0867db6dfbc3a525b8e42f67/onnx/model_fp16.onnx",
              489_666_272, "3654c741eb80bd926ada8fed1713b506ccf8d30eb1f6487e87eb9f234f33df09")
SIDE = 1024
_MEAN, _STD = (0.485, 0.456, 0.406), (0.229, 0.224, 0.225)


def find_subject(rgb, width, height):
    """The subject of an upright picture (RGB bytes) as a SIDE x SIDE array, 0..255."""
    import numpy as np
    picture = core.Image.frombytes("RGB", (width, height), rgb).resize((SIDE, SIDE), core.Image.Resampling.BICUBIC)
    data = (np.asarray(picture, np.float32) / 255 - np.array(_MEAN, np.float32)) / np.array(_STD, np.float32)
    found = MODEL.run(data.transpose(2, 0, 1)[None])
    scores = np.clip(np.nan_to_num(np.squeeze(found).astype(np.float32)), -30, 30)      # the model gives raw scores
    return (255 / (1 + np.exp(-scores)) + 0.5).astype(np.uint8)


# ----------------------------------------------------------------------
# Kept results
# ----------------------------------------------------------------------

def _kept_path(path):
    stat = os.stat(path)
    key = f"{os.path.normcase(str(path))}|{stat.st_size}|{stat.st_mtime_ns}"
    return Path(core.SETTINGS_DIR) / "subjects" / f"{hashlib.sha1(key.encode('utf-8')).hexdigest()}.png"


def kept(path):
    """The stored mask of a photo as SIDE * SIDE bytes, or None."""
    try:
        with core.Image.open(_kept_path(path)) as image:
            image = image.convert("L")
            return image.tobytes() if image.size == (SIDE, SIDE) else None
    except (OSError, ValueError):
        return None


def look(path, rgb, width, height, turns):
    """Find and keep a photo's subject. rgb: the photo upright; turns: quarter turns clockwise that brought it there."""
    import numpy as np
    mask = np.ascontiguousarray(np.rot90(find_subject(rgb, width, height), turns % 4))      # back to how the sensor lies
    target = _kept_path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    partial = target.with_name(f"{target.name}.{threading.get_ident()}.part")
    core.Image.fromarray(mask).save(partial, "PNG")
    os.replace(partial, target)
    return mask.tobytes()
