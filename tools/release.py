"""Turns the fresh build into a release: names dist/app.exe after its version and writes dist/latest.json.

buildApp.bat runs this. Running copies of Aperture read latest.json from GitHub, so a version is out as soon as its exe and
latest.json are pushed to main. What is new comes from release_notes.json, in both languages.
"""
import hashlib
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DIST = ROOT / "dist"
GITHUB_LIMIT = 100 << 20        # bytes; GitHub refuses larger files


def main():
    version = re.search(r'^APP_VERSION = "([\d.]+)"', (ROOT / "app.py").read_text(encoding="utf-8"), re.M).group(1)
    built, exe = DIST / "app.exe", DIST / f"ApertureV{version}.exe"
    if not built.exists():
        sys.exit("There is no dist/app.exe: the build failed.")
    if exe.exists():
        sys.exit(f"{exe.name} exists already, so the build stays app.exe. Raise APP_VERSION in app.py, or delete the old exe first.")
    notes = json.loads((ROOT / "release_notes.json").read_text(encoding="utf-8")).get(version)
    if not notes or set(notes) != {"en", "jp"}:
        sys.exit(f"release_notes.json says nothing about {version} yet (it needs en and jp). Add that and run tools/release.py.")
    data = built.read_bytes()
    if len(data) > GITHUB_LIMIT:
        sys.exit(f"The exe is {len(data) / 1e6:.0f} MB; GitHub takes at most {GITHUB_LIMIT / 1e6:.0f} MB per file.")
    built.rename(exe)
    latest = {"version": version, "url": f"https://raw.githubusercontent.com/kokonewt/aperture/main/dist/{exe.name}",
              "size": len(data), "sha256": hashlib.sha256(data).hexdigest(), "notes": notes}
    (DIST / "latest.json").write_text(json.dumps(latest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")
    print(f"{exe.name} is ready. Commit and push it together with dist/latest.json to release it.")


if __name__ == "__main__":
    main()
