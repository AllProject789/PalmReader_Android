#!/usr/bin/env python3
"""Build the read-only review panel as a static site for GitHub Pages.

    venv/bin/python panel/build_site.py            # writes _site/

The same panel.html as the local panel, switched to read-only: no Generate
buttons and no date picker for future dates, but the date picker lets a
reviewer browse past days from the archive. It shows the latest published
day by default.

Layout of _site/:

    index.html                      redirects to panel/
    panel/index.html                the read-only panel
    panel/state.json                latest day state
    latest/                         copy of latest/ (what the app fetches)
    archive/YYYY/MM/DD/state.json   per-date state so the panel can browse
    archive/YYYY/MM/DD/<lang>.json  the archived language files themselves
"""
from __future__ import annotations

import json
import shutil
import sys
from datetime import date
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(ROOT))

from serve import LATEST, default_date, state_payload  # noqa: E402
from generate.languages import ALL_CODES, LANGUAGES, UNVERIFIABLE  # noqa: E402
from generate.rashi_display import display_name, name_letters  # noqa: E402
from generate.vedic.rashis import RASHIS  # noqa: E402

ARCHIVE = ROOT / "archive"


def _read_json(p: Path) -> dict | None:
    if not p.exists():
        return None
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return None


def _rashi_stubs() -> list[dict]:
    return [{"id": r.id, "number": r.number,
             "names": {c: display_name(c, r) for c in ALL_CODES},
             "letters": {c: name_letters(c, r) for c in ALL_CODES}}
            for r in RASHIS]


def archive_state_payload(date_dir: Path, date_str: str) -> dict:
    """State payload built from an archive date directory (no latest/ needed)."""
    calculations = _read_json(date_dir / "calculations.json")
    languages = []
    for code in ALL_CODES:
        payload = _read_json(date_dir / f"{code}.json")
        built = bool(payload and payload.get("date") == date_str)
        languages.append({
            "code": code,
            "name": LANGUAGES[code].name,
            "rtl": LANGUAGES[code].rtl,
            "script_checkable": code not in UNVERIFIABLE and code != "en",
            "built": built,
        })
    return {
        "date": date_str,
        "today": date.today().isoformat(),
        "languages": languages,
        "rashis": _rashi_stubs(),
        "calculations": calculations if (calculations and calculations.get("date") == date_str) else None,
        "unverifiable": UNVERIFIABLE,
    }

STATIC_HEAD = ('<html lang="en" data-mode="static">\n'
               '<meta name="robots" content="noindex, nofollow">')


def build(out: Path) -> None:
    if out.exists():
        shutil.rmtree(out)
    (out / "panel").mkdir(parents=True)

    html = (HERE / "panel.html").read_text(encoding="utf-8")
    marker = '<html lang="en">'
    if html.count(marker) != 1:
        raise SystemExit("panel.html: could not find the <html> tag to mark static")
    (out / "panel" / "index.html").write_text(html.replace(marker, STATIC_HEAD),
                                              encoding="utf-8")

    state = state_payload(default_date())
    (out / "panel" / "state.json").write_text(
        json.dumps(state, ensure_ascii=False) + "\n", encoding="utf-8")

    shutil.copytree(LATEST, out / "latest")

    # Copy archive and write a state.json per date so the static panel can
    # browse past days without a server.
    if ARCHIVE.exists():
        archive_out = out / "archive"
        shutil.copytree(ARCHIVE, archive_out)
        date_count = 0
        for year_dir in sorted(ARCHIVE.iterdir()):
            if not year_dir.is_dir():
                continue
            for month_dir in sorted(year_dir.iterdir()):
                if not month_dir.is_dir():
                    continue
                for day_dir in sorted(month_dir.iterdir()):
                    if not day_dir.is_dir():
                        continue
                    date_str = f"{year_dir.name}-{month_dir.name}-{day_dir.name}"
                    arc_state = archive_state_payload(day_dir, date_str)
                    (archive_out / year_dir.name / month_dir.name / day_dir.name
                     / "state.json").write_text(
                        json.dumps(arc_state, ensure_ascii=False) + "\n", encoding="utf-8")
                    date_count += 1
        print(f"Archive: {date_count} date(s) indexed")

    (out / "index.html").write_text(
        '<!doctype html><meta charset="utf-8">'
        '<meta http-equiv="refresh" content="0; url=panel/">'
        '<a href="panel/">Daily Rashifal panel</a>\n', encoding="utf-8")

    built = sum(1 for l in state["languages"] if l["built"])
    print(f"_site built for {state['date']}: {built}/{len(state['languages'])} languages")


if __name__ == "__main__":
    build(ROOT / (sys.argv[1] if len(sys.argv) > 1 else "_site"))
