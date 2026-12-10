#!/usr/bin/env python3
"""Build the read-only review panel as a static site for GitHub Pages.

    venv/bin/python panel/build_site.py            # writes _site/

The same panel.html as the local panel, switched to read-only: no Generate
buttons and no date picker, because a static page cannot call the model (and
must not: anyone with the link could spend the API quota). It shows the
latest published day, exactly as committed.

Layout of _site/:

    index.html          redirects to panel/
    panel/index.html    the read-only panel
    panel/state.json    what the local panel's /api/state would return
    latest/             a copy of latest/, so the page reads the very files
                        the app fetches (and so the app can later move to
                        https://<owner>.github.io/<repo>/latest/<code>.json)
"""
from __future__ import annotations

import json
import shutil
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(HERE))

from serve import LATEST, default_date, state_payload  # noqa: E402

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
    (out / "index.html").write_text(
        '<!doctype html><meta charset="utf-8">'
        '<meta http-equiv="refresh" content="0; url=panel/">'
        '<a href="panel/">Daily Rashifal panel</a>\n', encoding="utf-8")

    built = sum(1 for l in state["languages"] if l["built"])
    print(f"_site built for {state['date']}: {built}/{len(state['languages'])} languages")


if __name__ == "__main__":
    build(ROOT / (sys.argv[1] if len(sys.argv) > 1 else "_site"))
