#!/usr/bin/env python3
"""Builds one day's general Vedic Rashifal for all twelve moon signs.

    python -m generate.build_rashifal                      # every language, today
    python -m generate.build_rashifal --languages en,hi    # just these
    python -m generate.build_rashifal --dry-run            # show the plan + prompt
    python -m generate.build_rashifal --evidence-only      # calculations, no LLM

Writes, per language:

    latest/<code>.json                     the app fetches this; URL never changes
    archive/<yyyy>/<mm>/<dd>/<code>.json

`latest/` is what the app reads, so its paths must stay stable forever. The
archive is what makes a bad day recoverable: a file can be copied back over
`latest/` and the app picks it up on its next fetch.

HOW A DAY IS BUILT

    1. generate/vedic/ computes the real sky for the date (Swiss Ephemeris,
       sidereal, Lahiri) and applies classical Gochara Phala from each of the
       twelve rashis. No model is involved and no network is touched.
    2. ENGLISH is written first, once per rashi, from that evidence alone.
       Twelve calls.
    3. Every other language is TRANSLATED from the English entry, not
       generated afresh. This is what keeps the astrology identical in all
       eighteen languages: a translator cannot introduce a planet the
       calculations never found, whereas eighteen independent generations
       would each drift their own way.

So the astrology is decided in Python, the English is written once, and the
other seventeen languages say the same thing.

IF A RASHI FAILS every attempt, ITS LANGUAGE FILE IS NOT WRITTEN. Yesterday's
file stays in place, the app keeps working, and the stale `date` inside the
file makes it visible. The exit code is non-zero so the scheduled job reports
it.
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from datetime import date, datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from generate.client import HoroscopeClient, ProviderConfig
from generate.languages import ALL_CODES, LANGUAGES, UNVERIFIABLE, script_ratio
from generate.rashi_display import display_name, name_letters
from generate.settings import ARCHIVE, LATEST, PROMPTS, ConfigError, Provider
from generate.vedic.ephemeris import (AYANAMSA_NAME, IST, REFERENCE_TIME_LABEL, ayanamsa_value,
                                      moon_sign_changes, panchang, planet_positions,
                                      reference_moment)
from generate.vedic.gochar import evidence_for_all_rashis, sky_snapshot
from generate.vedic.rashis import RASHIS, BY_SIGN_INDEX

#: Version 1 was an earlier Western sun-sign format, now removed. A version 2
#: file is a different thing: Vedic moon signs, no date ranges, one prediction
#: per rashi and no lucky fields. The app must check this and refuse a version
#: it does not know.
SCHEMA_VERSION = 3

#: The base language. Everything else is translated from it, so this is the
#: only language written from the astrology itself.
BASE_LANGUAGE = "en"

REQUIRED = ("rashi", "prediction")

#: Below this share of in-script letters the text is treated as being in the
#: wrong language and the rashi is written again. 0.90 rather than 1.0 because
#: a legitimately borrowed word or a digit sequence should not fail a good
#: entry.
SCRIPT_FLOOR = 0.90

#: Attempts per rashi before its language is abandoned. Content failures
#: (wrong script, missing key, over-length) are retried here; transport
#: failures are retried inside HoroscopeClient. The budgets multiply, so the
#: client is given 2 in main() and one rashi costs at most 6 calls.
RASHI_ATTEMPTS = 3

#: A newspaper entry that runs long stops being the format. The prompt asks
#: for 40-60; this is the hard edge, generous enough that a language which
#: simply uses more words than English is not punished for it.
MAX_WORDS = 110

#: And a character cap, because the word cap ALONE IS VACUOUS for the scripts
#: that do not put spaces between words. A Chinese or Japanese entry counts as
#: one "word" however long it runs, and Thai as a handful, so MAX_WORDS can
#: never fire on them — a runaway reply in those three languages would sail
#: through. Measured over a full eighteen-language day, the longest legitimate
#: entry was 482 characters (Filipino), so 900 leaves nearly 2x headroom and
#: catches only genuine runaways.
MAX_CHARS = 900

#: The Rashifal is the only column this repository publishes, so it takes the
#: plain top-level paths. Every file says `schema_version: 3` and
#: `system: "vedic-moon-sign"`, so a file is self-describing even out of
#: context.
LATEST_RASHIFAL = LATEST
ARCHIVE_RASHIFAL = ARCHIVE


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--languages", default=",".join(ALL_CODES),
                        help=f"comma-separated codes (default: all {len(ALL_CODES)})")
    parser.add_argument("--date", default=datetime.now(IST).date().isoformat(),
                        help="rashifal date, YYYY-MM-DD (default: today in "
                             "Asia/Kolkata, whatever the machine's timezone)")
    parser.add_argument("--dry-run", action="store_true",
                        help="print the plan and the prompt; make no API calls")
    parser.add_argument("--evidence-only", action="store_true",
                        help="print the calculated astrology and stop; no API calls")
    parser.add_argument("--force", action="store_true",
                        help="rebuild languages already built for this date "
                             "(default: reuse them and make no calls)")
    parser.add_argument("--pace", type=float, default=0.0,
                        help="seconds to wait before each call. A free tier is "
                             "metered per minute, and a full 18-language build is "
                             "216 calls; 4.0 keeps it under 15 requests/minute")
    return parser.parse_args()


# --------------------------------------------------------------------------
# Turning calculated evidence into the text the model sees
# --------------------------------------------------------------------------

def format_panchang(sky: dict, almanac: dict, ingress: list[dict]) -> str:
    lines = [
        f"- Weekday: {almanac['weekday']} (lord {almanac['weekday_lord']})",
        f"- Moon's nakshatra: {almanac['moon_nakshatra']} (pada {almanac['moon_nakshatra_pada']})",
        f"- Tithi: {almanac['tithi_name']}, {almanac['paksha']}",
    ]
    for conjunction in sky["conjunctions"]:
        lines.append(f"- Together in {conjunction['sign']}: {', '.join(conjunction['planets'])}")
    for change in ingress:
        lines.append(f"- The Moon moves into {BY_SIGN_INDEX[change['to_sign_index']].name} "
                     f"at {change['at'][11:16]} IST today")
    return "\n".join(lines)


def format_evidence(evidence: dict) -> str:
    """The per-rashi evidence, as the plainest English the rules can be put
    in. Written out rather than handed over as JSON because a model follows
    sentences more reliably than it reads a nested object — and because this
    block is exactly what a reviewer needs to read to check the column
    against the calculations."""
    lines = [f"- Overall today: {evidence['overall_tone']} ({evidence['day_rank_note']})"]

    for condition in evidence["special_conditions"]:
        lines.append(f"- {condition}")

    lines.append("- Where each graha stands, counted from this rashi:")
    for placement in evidence["placements"]:
        flags = []
        if placement["retrograde"]:
            flags.append("retrograde")
        if placement["stationary"]:
            flags.append("stationary, turning")
        suffix = f" [{', '.join(flags)}]" if flags else ""
        lines.append(
            f"    * {placement['planet']} in the {placement['house_from_rashi']}th "
            f"({placement['house_theme']}) — {placement['verdict']}{suffix}"
        )

    if evidence["aspects_on_rashi"]:
        lines.append("- Aspects falling on this rashi itself:")
        for aspect in evidence["aspects_on_rashi"]:
            lines.append(f"    * {aspect['planet']} from the {aspect['from_house']}th "
                         f"({aspect['nature']} by nature)")

    supported = evidence["themes"]["supported"]
    caution = evidence["themes"]["caution"]
    lines.append("- Areas with support today: "
                 + ("; ".join(supported) if supported else "none stand out"))
    lines.append("- Areas needing care today: "
                 + ("; ".join(caution) if caution else "none stand out"))
    lines.append("- Write about the areas named above and no others.")
    return "\n".join(lines)


def build_generation_prompts(evidence: dict, horoscope_date: str, code: str,
                             sky: dict, almanac: dict, ingress: list[dict]) -> tuple[str, str]:
    language = LANGUAGES[code]
    system = (PROMPTS / "rashifal_system.txt").read_text(encoding="utf-8")
    template = (PROMPTS / "rashifal_user.txt").read_text(encoding="utf-8")
    return system, template.format(
        date=horoscope_date,
        rashi_name=evidence["rashi_name"],
        rashi_name_upper=evidence["rashi_name"].upper(),
        rashi_number=evidence["rashi_number"],
        rashi_lord=evidence["rashi_lord"],
        language_name=language.prompt_name,
        language_note=language.note,
        panchang_block=format_panchang(sky, almanac, ingress),
        evidence_block=format_evidence(evidence),
    )


def build_translation_prompts(source: dict, evidence: dict, horoscope_date: str,
                              code: str) -> tuple[str, str]:
    language = LANGUAGES[code]
    system = (PROMPTS / "rashifal_translate_system.txt").read_text(encoding="utf-8")
    template = (PROMPTS / "rashifal_translate_user.txt").read_text(encoding="utf-8")
    return system, template.format(
        date=horoscope_date,
        rashi_name=evidence["rashi_name"],
        rashi_number=evidence["rashi_number"],
        language_name=language.prompt_name,
        language_note=language.note,
        source_prediction=source["prediction"],
    )


# --------------------------------------------------------------------------
# Validation
# --------------------------------------------------------------------------

def check(parsed: dict | None, code: str) -> str:
    '''"" when the entry is publishable, otherwise why it is not.'''
    if not parsed:
        return "no JSON object in the reply"
    missing = [k for k in REQUIRED
               if parsed.get(k) is None or not str(parsed[k]).strip()]
    if missing:
        return f"missing {', '.join(missing)}"
    extra = [k for k in parsed if k not in REQUIRED]
    if extra:
        # The old format's habits die hard; a model will cheerfully add
        # lucky_number back. Caught rather than silently dropped, because an
        # entry that ignored the contract may have ignored the evidence too.
        return f"unexpected key(s): {', '.join(sorted(extra))}"
    prediction = str(parsed["prediction"])
    words = len(prediction.split())
    if words > MAX_WORDS:
        return f"prediction is {words} words, over the {MAX_WORDS} limit"
    if len(prediction) > MAX_CHARS:
        return f"prediction is {len(prediction)} characters, over the {MAX_CHARS} limit"
    ratio = script_ratio(prediction, code)
    if ratio is not None and ratio < SCRIPT_FLOOR:
        return f"wrong script: only {ratio:.0%} of letters are {LANGUAGES[code].name}"
    return ""


# --------------------------------------------------------------------------
# Generation
# --------------------------------------------------------------------------

RATE_LIMIT_MARKERS = ("429", "rate limit", "rate_limit", "resource_exhausted",
                      "quota", "too many requests", "insufficient_quota")

#: How long to wait out a rate limit, in seconds, per successive 429. A free
#: tier is usually per-minute, so the first wait is already long enough to
#: clear one; the rest are for a tier that is genuinely exhausted.
RATE_LIMIT_BACKOFF = (30, 60, 120)


def is_rate_limit(error: str) -> bool:
    low = error.lower()
    return any(marker in low for marker in RATE_LIMIT_MARKERS)


def produce_rashi(client: HoroscopeClient, code: str, evidence: dict,
                  prompts: tuple[str, str], label: str, pace: float) -> tuple[dict | None, list[str]]:
    """One rashi in one language, retried while it keeps coming back unusable.

    A rashi that passes is never asked for again — the loop ends on the first
    good reply, so a clean entry costs exactly one call.

    A RATE LIMIT IS NOT A CONTENT FAILURE and must not spend a content
    attempt. Hammering a 429 three times in a row neither produces text nor
    helps the quota recover; it just converts a wait into a failed language.
    So a 429 waits out RATE_LIMIT_BACKOFF and tries again with the attempt
    counter untouched. Only when the backoffs are exhausted does it become a
    real failure — at which point the quota is genuinely gone and stopping is
    the honest outcome.
    """
    system, user = prompts
    reasons: list[str] = []
    attempt = 0
    rate_limit_waits = 0

    while attempt < RASHI_ATTEMPTS:
        if pace:
            time.sleep(pace)
        result = client.generate(system_prompt=system, user_prompt=user,
                                 sign=evidence["rashi_name"], language=code)
        reason = check(result.parsed, code) if result.ok else result.error

        if not reason:
            suffix = f", attempt {attempt + 1}" if attempt else ""
            print(f"      {evidence['rashi_name']:11} ok  ({result.elapsed_s:.1f}s, "
                  f"{result.completion_tokens or '?'} tok{suffix})")
            return result.parsed, reasons

        if result.error and is_rate_limit(result.error):
            if rate_limit_waits < len(RATE_LIMIT_BACKOFF):
                wait = RATE_LIMIT_BACKOFF[rate_limit_waits]
                rate_limit_waits += 1
                print(f"      {evidence['rashi_name']:11} rate limited — waiting {wait}s "
                      f"(not counted as an attempt)")
                time.sleep(wait)
                continue
            reasons.append(f"rate limited, {rate_limit_waits} backoffs exhausted")
            print(f"      {evidence['rashi_name']:11} FAILED ({label}) — provider quota "
                  f"exhausted after {rate_limit_waits} waits")
            return None, reasons

        attempt += 1
        reasons.append(f"attempt {attempt}: {reason}")
        print(f"      {evidence['rashi_name']:11} "
              f"{'FAILED' if attempt == RASHI_ATTEMPTS else 'retry '} "
              f"({label}, {attempt}/{RASHI_ATTEMPTS}) — {reason[:80]}")
    return None, reasons


def build_language(client: HoroscopeClient, code: str, evidences: list[dict],
                   horoscope_date: str, sky: dict, almanac: dict, ingress: list[dict],
                   base_entries: dict[str, dict] | None,
                   pace: float) -> tuple[dict | None, list[str]]:
    """All twelve rashis for one language.

    `base_entries` is None for the base language, which is written from the
    astrology; for every other language it is the finished English, which is
    translated. Stops at the first rashi that cannot be produced — with the
    all-or-nothing rule the file cannot be published anyway, so further calls
    would be spend with no possible output.
    """
    language = LANGUAGES[code]
    entries, problems = [], []

    for position, evidence in enumerate(evidences):
        if base_entries is None:
            prompts = build_generation_prompts(evidence, horoscope_date, code,
                                               sky, almanac, ingress)
            label = "generate"
        else:
            prompts = build_translation_prompts(base_entries[evidence["rashi_id"]],
                                                evidence, horoscope_date, code)
            label = "translate"

        rashi = BY_SIGN_INDEX[evidence["rashi_number"] - 1]
        parsed, reasons = produce_rashi(client, code, evidence, prompts, label, pace)
        if parsed is None:
            problems.append(f"{evidence['rashi_name']}: " + "; ".join(reasons))
            skipped = len(evidences) - position - 1
            if skipped:
                print(f"      -> giving up on {language.name} ({code}); {skipped} further "
                      f"rashi(s) not attempted, as the file cannot be published "
                      f"without {evidence['rashi_name']}")
            break

        entries.append({
            "id": evidence["rashi_id"],                  # stable key for the app
            "number": evidence["rashi_number"],          # 1-12, classical order
            # Display name and letters come from a fixed table, not the model,
            # so a rashi is called the same thing every day.
            "name": display_name(code, rashi),
            "name_en": evidence["rashi_name"],           # Sanskrit/Hindi romanised
            "western_equivalent": evidence["western_equivalent"],
            "letters": name_letters(code, rashi),
            "prediction": parsed["prediction"],
        })

    if problems:
        return None, problems

    return {
        "schema_version": SCHEMA_VERSION,
        "date": horoscope_date,
        "system": "vedic-moon-sign",
        "zodiac": "sidereal",
        "ayanamsa": AYANAMSA_NAME,
        "reference_time": REFERENCE_TIME_LABEL,
        "language": code,
        "language_name": language.name,
        "rtl": language.rtl,
        "translated_from": None if base_entries is None else BASE_LANGUAGE,
        "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "rashis": entries,
    }, []


# --------------------------------------------------------------------------
# Output
# --------------------------------------------------------------------------

def load_existing(code: str, horoscope_date: str) -> dict | None:
    """Today's already-built file for this language, if there is one.

    This is what stops a re-run from paying for the same day twice. A
    scheduled job that is triggered by hand after a partial night, or that
    retries, would otherwise regenerate languages that are already correct —
    and worse, regenerate them DIFFERENTLY, because the model is sampled at
    temperature and would not repeat itself. Reusing the file keeps the day's
    predictions stable as well as cheap.

    Only a file for the SAME date and the SAME schema counts.
    """
    path = LATEST_RASHIFAL / f"{code}.json"
    if not path.exists():
        return None
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return None
    if payload.get("date") != horoscope_date:
        return None
    if payload.get("schema_version") != SCHEMA_VERSION:
        return None
    if len(payload.get("rashis", [])) != len(RASHIS):
        return None
    return payload


def write_files(payload: dict, code: str, horoscope_date: str) -> None:
    text = json.dumps(payload, ensure_ascii=False, indent=2) + "\n"
    LATEST_RASHIFAL.mkdir(parents=True, exist_ok=True)
    (LATEST_RASHIFAL / f"{code}.json").write_text(text, encoding="utf-8")
    year, month, day = horoscope_date.split("-")
    folder = ARCHIVE_RASHIFAL / year / month / day
    folder.mkdir(parents=True, exist_ok=True)
    (folder / f"{code}.json").write_text(text, encoding="utf-8")


def write_calculations(horoscope_date: str, sky: dict, almanac: dict,
                       ingress: list[dict], evidences: list[dict], ayanamsa: float) -> None:
    """The calculation metadata, published beside the predictions.

    This is the audit trail: anyone can read it and check that the column
    they were shown follows from the sky that was computed. It is also what
    makes a bad day diagnosable without re-running anything.
    """
    payload = {
        "schema_version": SCHEMA_VERSION,
        "date": horoscope_date,
        "zodiac": "sidereal",
        "ayanamsa": AYANAMSA_NAME,
        "ayanamsa_degrees": round(ayanamsa, 6),
        "reference_time": REFERENCE_TIME_LABEL,
        "ephemeris": "Swiss Ephemeris (pyswisseph), built-in Moshier",
        "method": ("Chandra Gochar — each graha judged by the house it occupies "
                   "counted from the moon sign, against the classical Gochara Phala "
                   "table in Brihat Samhita / Phaladeepika"),
        "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "panchang": almanac,
        "sky": sky,
        "moon_sign_changes_today": ingress,
        "rashis": evidences,
    }
    text = json.dumps(payload, ensure_ascii=False, indent=2) + "\n"
    LATEST_RASHIFAL.mkdir(parents=True, exist_ok=True)
    (LATEST_RASHIFAL / "calculations.json").write_text(text, encoding="utf-8")
    year, month, day = horoscope_date.split("-")
    folder = ARCHIVE_RASHIFAL / year / month / day
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "calculations.json").write_text(text, encoding="utf-8")


def write_index(codes: list[str], horoscope_date: str, failed: list[str]) -> None:
    """The index the app fetches to learn what exists.

    It describes WHAT IS ON DISK, not what this run happened to touch. That
    distinction is the whole point: a partial run — `--languages th,ur`, or a
    hand-triggered recovery after a bad night — would otherwise republish an
    index naming two languages, and an app reading it would conclude the other
    sixteen had gone away. So every language is listed if it has a file,
    whoever wrote it and whenever.

    `current` says whether that file is for the date in this index; `updated`
    says whether THIS run rewrote it. An app should read `current` — a
    language sitting at yesterday's date is still perfectly servable, it is
    just stale, and the `date` inside the file says so.
    """
    LATEST_RASHIFAL.mkdir(parents=True, exist_ok=True)
    languages = []
    for code in ALL_CODES:
        payload = load_existing(code, horoscope_date)
        path = LATEST_RASHIFAL / f"{code}.json"
        if payload is None and not path.exists():
            continue                      # never generated; not offered to the app
        languages.append({
            "code": code,
            "name": LANGUAGES[code].name,
            "rtl": LANGUAGES[code].rtl,
            "file": f"{code}.json",
            "current": payload is not None,
            "updated": code in codes and code not in failed,
        })

    (LATEST_RASHIFAL / "index.json").write_text(json.dumps({
        "schema_version": SCHEMA_VERSION,
        "date": horoscope_date,
        "system": "vedic-moon-sign",
        "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "base_language": BASE_LANGUAGE,
        "rashis": [{"id": r.id, "number": r.number, "name_en": r.name,
                    "western_equivalent": r.western_equivalent} for r in RASHIS],
        "languages": languages,
    }, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


# --------------------------------------------------------------------------

def main() -> int:
    args = parse_args()
    codes = [c.strip() for c in args.languages.split(",") if c.strip()]
    unknown = [c for c in codes if c not in LANGUAGES]
    if unknown:
        print(f"Unknown language code(s): {', '.join(unknown)}")
        print(f"Available: {', '.join(ALL_CODES)}")
        return 2

    # The base language is written from the astrology and every other
    # language is translated from it, so it has to be built even if it was
    # not asked for.
    build_codes = ([BASE_LANGUAGE] + [c for c in codes if c != BASE_LANGUAGE]
                   if BASE_LANGUAGE not in codes else
                   [BASE_LANGUAGE] + [c for c in codes if c != BASE_LANGUAGE])
    base_requested = BASE_LANGUAGE in codes

    # ---- the astrology, before any model is involved ----
    target_date = date.fromisoformat(args.date)
    moment = reference_moment(target_date)
    positions = planet_positions(moment)
    almanac = panchang(moment, positions)
    ingress = moon_sign_changes(target_date)
    sky = sky_snapshot(positions)
    evidences = evidence_for_all_rashis(positions)
    ayanamsa = ayanamsa_value(moment)

    if args.evidence_only:
        print(json.dumps({"panchang": almanac, "sky": sky,
                          "moon_sign_changes_today": ingress,
                          "rashis": evidences}, ensure_ascii=False, indent=2))
        return 0

    try:
        provider = Provider()
    except ConfigError as exc:
        print(f"\n{exc}\n")
        return 2

    print(f"\nDaily Vedic Rashifal build")
    print(f"  date      : {args.date}")
    print(f"  system    : Vedic moon signs (sidereal, {AYANAMSA_NAME})")
    print(f"  reference : {REFERENCE_TIME_LABEL}")
    print(f"  ayanamsa  : {ayanamsa:.4f} deg")
    print(f"  panchang  : {almanac['weekday']}, {almanac['tithi_name']} "
          f"{almanac['paksha']}, Moon in {almanac['moon_nakshatra']}")
    print(f"  languages : {len(codes)} ({', '.join(codes)})")
    print(f"  provider  : {provider.name}")
    print(f"  model     : {provider.model}")
    print(f"  key       : {provider.masked_key}  (from {provider.source})")
    print(f"  plan      : {len(RASHIS)} written from the calculations in "
          f"{BASE_LANGUAGE}, then translated into {len(build_codes) - 1} language(s)")
    unverifiable = [c for c in codes if c in UNVERIFIABLE]
    if unverifiable:
        print(f"  note      : {len(unverifiable)} Latin-script language(s) "
              f"({', '.join(unverifiable)}) cannot be script-checked — a clean "
              f"run does not prove the text is in the right language")
    print()

    if args.dry_run:
        system, user = build_generation_prompts(evidences[0], args.date, BASE_LANGUAGE,
                                                sky, almanac, ingress)
        print("--- dry run: no API calls made ---\n")
        print(system + "\n" + "-" * 68 + "\n" + user)
        return 0

    client = HoroscopeClient(ProviderConfig(
        key="rashifal", label=provider.model, api_key=provider.api_key,
        base_url=provider.base_url, model=provider.model,
        extra_body=provider.extra_body, temperature=provider.temperature,
        max_tokens=provider.max_tokens,
    ), max_attempts=2)

    failed: dict[str, list[str]] = {}
    reused: list[str] = []
    base_entries: dict[str, dict] | None = None

    for code in build_codes:
        is_base = code == BASE_LANGUAGE

        # Already built for this date? Reuse it rather than pay again — and
        # rather than quietly replace today's text with a different sample.
        if not args.force:
            existing = load_existing(code, args.date)
            if existing is not None:
                if is_base:
                    base_entries = {e["id"]: e for e in existing["rashis"]}
                if code in codes:
                    reused.append(code)
                    print(f"  {LANGUAGES[code].name} ({code})  [already built for "
                          f"{args.date} — reused, no calls made]\n")
                continue

        print(f"  {LANGUAGES[code].name} ({code})"
              + ("  [written from the calculations]" if is_base
                 else f"  [translated from {BASE_LANGUAGE}]"))

        if not is_base and base_entries is None:
            print(f"    -> skipped; the {BASE_LANGUAGE} base could not be built\n")
            failed[code] = [f"base language {BASE_LANGUAGE} failed, nothing to translate"]
            continue

        payload, problems = build_language(client, code, evidences, args.date,
                                           sky, almanac, ingress,
                                           None if is_base else base_entries, args.pace)
        if payload is None:
            failed[code] = problems
            print(f"    -> NOT written; latest/{code}.json keeps its "
                  f"previous content\n")
            if is_base:
                print("    The base language failed, so no translation can be made "
                      "either. Stopping.\n")
                break
            continue

        if is_base:
            base_entries = {entry["id"]: entry for entry in payload["rashis"]}
            if not base_requested:
                print(f"    -> built as the translation source only "
                      f"({BASE_LANGUAGE} was not requested, so no file is written)\n")
                continue

        write_files(payload, code, args.date)
        print(f"    -> latest/{code}.json + "
              f"archive/{args.date.replace('-', '/')}/{code}.json\n")

    written = [c for c in codes if c not in failed]
    write_calculations(args.date, sky, almanac, ingress, evidences, ayanamsa)
    write_index(codes, args.date, list(failed))

    print(f"  {len(written)}/{len(codes)} languages available"
          + (f" ({len(reused)} reused from an earlier run today)" if reused else ""))
    print(f"  calculations: latest/calculations.json")
    if failed:
        print(f"\n  FAILED: {', '.join(failed)}")
        for code, problems in failed.items():
            for problem in problems[:2]:
                print(f"    {code}: {problem[:110]}")
        print("\n  Those languages keep yesterday's file. The app stays working,")
        print("  and the stale date is visible in the file's `date` field.")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
