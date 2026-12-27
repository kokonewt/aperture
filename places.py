"""Offline "where was this taken": the town nearest to a photo's coordinates.

The list (resources/places.tsv.gz, made by tools/build_places.py) comes from GeoNames, CC BY 4.0.
Looking places up here rather than online keeps photo locations on this computer.
"""
import gzip
import math
import threading
from array import array
from bisect import bisect_left
from collections import namedtuple
from functools import lru_cache

MAX_KM = 60          # farther than this from any town, a place name would mislead
KM_PER_DEGREE = 111.2

# name/ascii: the town, with and without accents. area: what follows the comma ("Japan", "Utah").
Place = namedtuple("Place", "name ascii area country")

_lock = threading.Lock()
_data = None


def _load(path):
    """Rows sorted by latitude, read on first use (about 0.2 s) and kept."""
    global _data
    with _lock:
        if _data is None:
            countries, regions, rows, lats, lons = {}, {}, [], array("i"), array("i")
            with gzip.open(path, "rt", encoding="utf-8") as f:
                for line in f.read().split("\n"):
                    if line[0] in "CR":
                        kind, code, name = line.split("\t")
                        (countries if kind == "C" else regions)[code] = name
                    else:
                        lat, lon, rest = line.split("\t", 2)
                        lats.append(int(lat))
                        lons.append(int(lon))
                        rows.append(rest)
            _data = countries, regions, rows, lats, lons
        return _data


def _window(lats, low, high):
    return range(bisect_left(lats, int(low * 1000)), bisect_left(lats, int(high * 1000) + 1))


def _lon_gap(a, b):
    """Degrees from b to a the short way round, so the date line is no obstacle."""
    return (a - b + 180) % 360 - 180


@lru_cache(maxsize=512)
def find(path, lat, lon):
    """The Place at these coordinates, or None in the middle of nowhere.

    Not simply the nearest entry: a well-known city a little farther off beats an unheard-of
    suburb, so distance is weighed against population.
    """
    countries, regions, rows, lats, lons = _load(path)
    reach = MAX_KM / KM_PER_DEGREE
    shrink = math.cos(math.radians(lat))
    best, best_score = None, None
    for i in _window(lats, lat - reach, lat + reach):
        dx = _lon_gap(lons[i] / 1000, lon) * shrink
        if abs(dx) > reach:
            continue
        km = math.hypot(dx, lats[i] / 1000 - lat) * KM_PER_DEGREE
        if km > MAX_KM:
            continue
        score = (km + 1) / (int(rows[i].split("\t", 1)[0]) + 1000) ** 0.25
        if best is None or score < best_score:
            best, best_score = rows[i], score
    if best is None:
        return None
    _, code, region, name, plain = best.split("\t")
    country = countries.get(code, "")
    return Place(name, plain or name, regions.get(f"{code}.{region}") or country, country)


@lru_cache(maxsize=64)
def dots(path, lat, lon, span):
    """Towns around a point, as (x, y, same_country) with x, y in -1..1 of `span` degrees, y down.

    Enough of them draw the coastline by themselves.
    """
    _, _, rows, lats, lons = _load(path)
    shrink = max(0.2, math.cos(math.radians(lat)))
    here = find(path, lat, lon)
    countries = _load(path)[0]
    out = []
    for i in _window(lats, lat - span, lat + span):
        x = _lon_gap(lons[i] / 1000, lon) * shrink / span
        if abs(x) <= 1:
            out.append((x, (lat - lats[i] / 1000) / span, bool(here) and countries.get(rows[i].split("\t", 2)[1]) == here.country))
    return tuple(out)


def coordinates(lat, lon):
    """35°01'N 135°46'E: whole minutes, the way maps print them, and vague enough (1-2 km) to share."""
    def part(value, marks):
        minutes = round(abs(value) * 60)
        return f"{minutes // 60}°{minutes % 60:02d}'{marks[value < 0]}"
    return f"{part(lat, 'NS')} {part(lon, 'EW')}"
