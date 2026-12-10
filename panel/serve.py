#!/usr/bin/env python3
"""Local review panel for the daily Rashifal. Standard library only.

    venv/bin/python panel/serve.py            # http://127.0.0.1:8900/
    venv/bin/python panel/serve.py --port 9100

Bound to 127.0.0.1 ON PURPOSE. The Generate button spends real API credit
using the key in config/.env, so nothing outside this machine may reach it.

WHAT IT IS FOR. The whole claim of this system is that the text follows from
the calculations. This panel is where that claim can actually be checked: the
prediction for a rashi sits beside the planetary evidence that produced it,
so "Jupiter supports your savings" can be read against "Jupiter in the 2nd,
favourable".

GENERATION IS NEVER REPEATED. The Generate button runs the same
generate.build_rashifal the scheduled job runs, and that reuses any language
already built for the date — see its load_existing(). Pressing Generate on a
language that exists costs nothing, changes nothing, and simply shows what is
already stored. There is no force option in this panel by design: a published
day's text should not change under the reader.
"""
from __future__ import annotations

import argparse
import json
import os
import queue
import subprocess
import sys
import threading
import uuid
import webbrowser
from datetime import date
from functools import partial
from http import HTTPStatus
from http.server import SimpleHTTPRequestHandler
from pathlib import Path
from socketserver import ThreadingTCPServer

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT))

from generate.languages import ALL_CODES, LANGUAGES, UNVERIFIABLE  # noqa: E402
from generate.rashi_display import display_name, name_letters  # noqa: E402
from generate.vedic.rashis import RASHIS  # noqa: E402

LATEST = ROOT / "latest"
HOST = "127.0.0.1"

#: Pace between calls when the panel generates. The scheduled job uses the
#: same figure; a free tier is metered per minute and twelve calls in a burst
#: will trip it.
PACE = "4.5"


class Jobs:
    """Generation runs, kept in memory for the life of the server.

    Generation takes about a minute per language, which is far too long to
    hold an HTTP request open, so a run is a background thread and the page
    polls it. Output lines are queued as they arrive so the page can show
    progress rather than a spinner that says nothing.
    """

    def __init__(self) -> None:
        self._jobs: dict[str, dict] = {}
        self._lock = threading.Lock()

    def start(self, codes: list[str], target_date: str) -> str:
        job_id = uuid.uuid4().hex[:12]
        record = {"id": job_id, "codes": codes, "date": target_date,
                  "state": "running", "lines": [], "returncode": None,
                  "queue": queue.Queue()}
        with self._lock:
            self._jobs[job_id] = record
        threading.Thread(target=self._run, args=(record,), daemon=True).start()
        return job_id

    def _run(self, record: dict) -> None:
        command = [sys.executable, "-m", "generate.build_rashifal",
                   "--date", record["date"], "--pace", PACE,
                   "--languages", ",".join(record["codes"])]
        try:
            # The generator's own environment, inherited. If config/.env has
            # the provider settings it picks them up itself; if the server was
            # started with them exported, those win. Either way the key never
            # passes through this module.
            process = subprocess.Popen(
                command, cwd=str(ROOT), stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT, text=True, bufsize=1,
                env={**os.environ, "PYTHONUNBUFFERED": "1"},
            )
            for line in process.stdout:
                line = line.rstrip("\n")
                record["lines"].append(line)
                record["queue"].put(line)
            process.wait()
            record["returncode"] = process.returncode
            record["state"] = "done" if process.returncode == 0 else "failed"
        except Exception as exc:                      # noqa: BLE001
            record["lines"].append(f"panel error: {type(exc).__name__}: {exc}")
            record["state"] = "failed"
            record["returncode"] = -1
        record["queue"].put(None)

    def get(self, job_id: str) -> dict | None:
        with self._lock:
            return self._jobs.get(job_id)


JOBS = Jobs()


def read_json(path: Path) -> dict | None:
    if not path.exists():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return None


def built_languages(target_date: str) -> dict[str, bool]:
    """Which languages already have a file for this date. Drives both the
    per-language status dots and whether Generate will actually call out."""
    status = {}
    for code in ALL_CODES:
        payload = read_json(LATEST / f"{code}.json")
        status[code] = bool(payload and payload.get("date") == target_date)
    return status


def default_date() -> str:
    """The date the panel opens on.

    Today is the obvious choice and the wrong one: the scheduled job builds
    the NEXT IST day, so for most of the day the freshest file on disk is
    dated tomorrow and opening on today would show an empty panel beside a
    full latest/. So: whatever latest/calculations.json says, and only
    today when there is nothing published at all.
    """
    published = read_json(LATEST / "calculations.json")
    if published and published.get("date"):
        return str(published["date"])
    return date.today().isoformat()


def state_payload(target_date: str) -> dict:
    calculations = read_json(LATEST / "calculations.json")
    calculations_match = bool(calculations and calculations.get("date") == target_date)
    return {
        "date": target_date,
        "today": date.today().isoformat(),
        "languages": [
            {"code": code, "name": LANGUAGES[code].name,
             "rtl": LANGUAGES[code].rtl,
             "script_checkable": code not in UNVERIFIABLE and code != "en",
             "built": built}
            for code, built in built_languages(target_date).items()
        ],
        # Name and letters per language, from the same fixed table the build
        # publishes, so a card reads right even before a language is built.
        "rashis": [{"id": r.id, "number": r.number,
                    "names": {c: display_name(c, r) for c in ALL_CODES},
                    "letters": {c: name_letters(c, r) for c in ALL_CODES}}
                   for r in RASHIS],
        "calculations": calculations if calculations_match else None,
        "unverifiable": UNVERIFIABLE,
    }


class Handler(SimpleHTTPRequestHandler):
    """Static files from panel/, plus a small JSON API."""

    def _send_json(self, payload: dict, status: int = HTTPStatus.OK) -> None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store, max-age=0")
        self.end_headers()
        self.wfile.write(body)

    # ---- routes -------------------------------------------------------

    def do_GET(self) -> None:                                  # noqa: N802
        path, _, query = self.path.partition("?")
        params = dict(p.split("=", 1) for p in query.split("&") if "=" in p)

        if path == "/api/state":
            return self._send_json(state_payload(params.get("date") or default_date()))

        if path == "/api/rashifal":
            code = params.get("lang", "")
            if code not in LANGUAGES:
                return self._send_json({"error": "unknown language"}, HTTPStatus.BAD_REQUEST)
            payload = read_json(LATEST / f"{code}.json")
            if payload is None:
                return self._send_json({"error": "not generated yet"}, HTTPStatus.NOT_FOUND)
            return self._send_json(payload)

        if path == "/api/job":
            record = JOBS.get(params.get("id", ""))
            if record is None:
                return self._send_json({"error": "unknown job"}, HTTPStatus.NOT_FOUND)
            return self._send_json({"id": record["id"], "state": record["state"],
                                    "returncode": record["returncode"],
                                    "codes": record["codes"],
                                    "lines": record["lines"][-200:]})

        if path == "/":
            self.path = "/panel.html"
        return super().do_GET()

    def do_POST(self) -> None:                                 # noqa: N802
        if self.path != "/api/generate":
            return self._send_json({"error": "not found"}, HTTPStatus.NOT_FOUND)
        length = int(self.headers.get("Content-Length") or 0)
        try:
            body = json.loads(self.rfile.read(length) or b"{}")
        except json.JSONDecodeError:
            return self._send_json({"error": "bad JSON"}, HTTPStatus.BAD_REQUEST)

        codes = body.get("languages") or []
        if codes == ["*"]:
            codes = list(ALL_CODES)
        unknown = [c for c in codes if c not in LANGUAGES]
        if not codes or unknown:
            return self._send_json({"error": f"unknown language(s): {unknown}"},
                                   HTTPStatus.BAD_REQUEST)
        target_date = body.get("date") or default_date()
        return self._send_json({"job": JOBS.start(codes, target_date)})

    # ---- plumbing -----------------------------------------------------

    def translate_path(self, path: str) -> str:
        """Only ever serve files from panel/. Belt and braces over
        SimpleHTTPRequestHandler's own normalisation: nothing outside this
        directory is servable, whatever the URL asks for — config/.env above
        all."""
        resolved = Path(super().translate_path(path)).resolve()
        if resolved != HERE and HERE not in resolved.parents:
            return str(HERE / "__forbidden__")
        return str(resolved)

    def end_headers(self) -> None:
        self.send_header("Cache-Control", "no-store, max-age=0")
        super().end_headers()

    def log_message(self, fmt: str, *args) -> None:
        if "/api/job" not in (args[0] if args else ""):        # polling is noise
            sys.stderr.write(f"  {fmt % args}\n")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--port", type=int, default=8900)
    parser.add_argument("--no-open", action="store_true")
    args = parser.parse_args()

    url = f"http://{HOST}:{args.port}/"
    ThreadingTCPServer.allow_reuse_address = True
    try:
        # Threading, because a generation run holds a worker for a minute or
        # more and the page must stay responsive while it does.
        with ThreadingTCPServer((HOST, args.port),
                                partial(Handler, directory=str(HERE))) as httpd:
            print(f"\n  Rashifal panel: {url}")
            print(f"  Serving {HERE} on {HOST} only. Ctrl-C to stop.\n")
            if not args.no_open:
                webbrowser.open(url)
            httpd.serve_forever()
    except OSError as exc:
        print(f"\n  Could not bind {HOST}:{args.port} — {exc}")
        print(f"  Try:  venv/bin/python panel/serve.py --port {args.port + 1}\n")
        return 1
    except KeyboardInterrupt:
        print("\n  Stopped.\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
