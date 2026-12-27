"""Build resources/places.tsv.gz, the offline place list used by places.py.

Usage: python tools/build_places.py <folder>
The folder holds cities1000.zip, countryInfo.txt and admin1CodesASCII.txt from
https://download.geonames.org/export/dump/ (GeoNames, CC BY 4.0).
"""
import gzip
import re
import sys
import unicodedata
import zipfile
from pathlib import Path

SKIP = {"PPLH", "PPLQ", "PPLW", "PPLCH", "STLMT"}   # historical, abandoned, destroyed...
SHORT = {"The Netherlands": "Netherlands", "Czechia": "Czech Republic"}


def names(name, ascii_name, country):
    """(name, name without accents)"""
    plain = "".join(ch for ch in unicodedata.normalize("NFKD", name) if not unicodedata.combining(ch))
    plain = plain.replace("\u2019", "'").replace("\u2018", "'")
    if not plain.isascii():
        plain = ascii_name
    if country == "JP":           # "Nara-shi" is Nara, and English drops the long vowel marks
        plain = re.sub(r"-(shi|ku|machi|cho|mura)$", "", plain)
        name = plain
    return name, plain


def main(folder):
    countries = []
    for line in (folder / "countryInfo.txt").read_text(encoding="utf-8").splitlines():
        if line and not line.startswith("#"):
            cells = line.split("\t")
            countries.append(f"C\t{cells[0]}\t{SHORT.get(cells[4], cells[4])}")
    # Regions are only shown where addresses name them.
    regions = []
    for line in (folder / "admin1CodesASCII.txt").read_text(encoding="utf-8").splitlines():
        code, name = line.split("\t")[:2]
        if code[:3] in ("US.", "CA.", "AU."):
            regions.append(f"R\t{code}\t{name}")
    places = []
    with zipfile.ZipFile(folder / "cities1000.zip") as z:
        for line in z.read("cities1000.txt").decode("utf-8").splitlines():
            c = line.split("\t")
            population = int(c[14] or 0)
            if c[7] in SKIP or (c[7] == "PPLX" and population < 10000) or re.search(r"\d", c[1]):
                continue
            name, plain = names(c[1], c[2], c[8])
            region = c[10] if c[8] in ("US", "CA", "AU") else ""
            # Coordinates in thousandths of a degree (about 100 m); ASCII name only when it differs.
            places.append((round(float(c[4]) * 1000), "\t".join((
                str(round(float(c[4]) * 1000)), str(round(float(c[5]) * 1000)), str(population), c[8], region,
                name, "" if plain == name else plain))))
    places.sort()
    target = Path(__file__).resolve().parent.parent / "resources" / "places.tsv.gz"
    text = "\n".join(countries + regions + [line for _, line in places])
    target.write_bytes(gzip.compress(text.encode("utf-8"), 9, mtime=0))
    print(f"{len(places)} places, {target.stat().st_size / 1e6:.1f} MB")


if __name__ == "__main__":
    main(Path(sys.argv[1]))
