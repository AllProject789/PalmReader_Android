#!/usr/bin/env python3
"""Checks on the Vedic calculation engine. No network, no API key, no cost.

    venv/bin/python tests/test_vedic.py

Plain asserts rather than pytest: the repository has no test framework and
adding one for seven checks would cost more than it returns. Exit code is 0
when everything passes, 1 otherwise, so CI can run it as-is.

These test the CALCULATIONS, which are deterministic and therefore testable.
They say nothing about the writing, which is produced by a model and is
checked by generate/build_rashifal.py's own validation at generation time.
"""
from __future__ import annotations

import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from generate.vedic.ephemeris import (PLANET_ORDER, ayanamsa_value, panchang,
                                      planet_positions, reference_moment)
from generate.vedic.gochar import (ASPECTS, FAVOURABLE_HOUSES, evidence_for_all_rashis,
                                   evidence_for_rashi)
from generate.vedic.rashis import BY_SIGN_INDEX, HOUSE_THEMES, RASHIS, house_from

FAILURES: list[str] = []


def check(label: str, condition: bool, detail: str = "") -> None:
    print(f"  {'PASS' if condition else 'FAIL'}  {label}" + (f" — {detail}" if detail else ""))
    if not condition:
        FAILURES.append(label)


print("\n[1] The twelve rashis are well-formed")
check("twelve rashis", len(RASHIS) == 12)
check("numbers are 1..12 in order", [r.number for r in RASHIS] == list(range(1, 13)))
check("ids are unique", len({r.id for r in RASHIS}) == 12)
check("every rashi has name letters", all(r.letters_native and r.letters_roman for r in RASHIS))
check("no barakhadi syllables", all(len(l) <= 3 for r in RASHIS for l in r.letters_roman),
      "the short newspaper set (A, L, E), not Chu/Che/Cho")

from generate.rashi_display import NAMES, display_name, name_letters  # noqa: E402
check("English shows the Western name", display_name("en", RASHIS[0]) == "Aries")
check("Hindi shows the Hindi name", display_name("hi", RASHIS[0]) == "मेष")
check("Hindi letters are Devanagari", name_letters("hi", RASHIS[0]) == ["अ", "ल", "ई"])
check("other languages get Roman letters", name_letters("fr", RASHIS[0]) == ["A", "L", "E"])
check("names are unique within each language",
      all(len(set(n)) == 12 for n in NAMES.values()))
check("no date ranges anywhere", not any(hasattr(r, "date_range") for r in RASHIS),
      "a moon sign cannot be derived from a birth date")
check("every house 1-12 has a theme", sorted(HOUSE_THEMES) == list(range(1, 13)))

print("\n[2] 'Nth from' counting, the rule everything else rests on")
check("a rashi is the 1st from itself", all(house_from(r.number, r.number - 1) == 1 for r in RASHIS))
check("the next sign is the 2nd", house_from(1, 1) == 2)
check("the previous sign is the 12th", house_from(1, 11) == 12)
check("it wraps", house_from(12, 0) == 2, "Mesh is the 2nd from Meen")
check("always within 1..12",
      all(1 <= house_from(n, s) <= 12 for n in range(1, 13) for s in range(12)))

print("\n[3] Aspect geometry is self-consistent")
# A planet H houses from the rashi sees the rashi ((13-H) mod 12)+1 houses on.
# Verified here against first principles rather than against the formula.
geometry_ok = True
for rashi_sign in range(12):
    for house in range(1, 13):
        planet_sign = (rashi_sign + house - 1) % 12
        from_first_principles = ((rashi_sign - planet_sign) % 12) + 1
        from_formula = ((13 - house) % 12) + 1
        geometry_ok &= from_first_principles == from_formula
check("distance back to the rashi matches first principles", geometry_ok)
check("the 7th is mutual", ((13 - 7) % 12) + 1 == 7,
      "a planet in the 7th aspects the rashi with its own 7th")
check("Saturn in the 4th reaches the rashi", ((13 - 4) % 12) + 1 in ASPECTS["Saturn"],
      "via its 10th aspect — this is the one the obvious 13-H formula got wrong")
check("every graha aspects the 7th", all(7 in a for a in ASPECTS.values()))

print("\n[4] The classical favourable-house table")
check("all nine grahas present", set(FAVOURABLE_HOUSES) == set(PLANET_ORDER))
check("every house listed is 1..12",
      all(all(1 <= h <= 12 for h in houses) for houses in FAVOURABLE_HOUSES.values()))
check("Saturn is favourable only in 3, 6, 11", FAVOURABLE_HOUSES["Saturn"] == {3, 6, 11})
check("Jupiter is favourable in 2, 5, 7, 9, 11", FAVOURABLE_HOUSES["Jupiter"] == {2, 5, 7, 9, 11})

print("\n[5] A known sky: 11 December 2026, 06:00 IST")
day = date(2026, 12, 11)
moment = reference_moment(day)
positions = planet_positions(moment)
check("reference instant is 06:00 IST", moment.isoformat() == "2026-12-11T06:00:00+05:30")
check("ayanamsa is plausible for 2026", 24.0 < ayanamsa_value(moment) < 24.5,
      f"{ayanamsa_value(moment):.4f} deg")
check("all nine grahas computed", set(positions) == set(PLANET_ORDER))
ketu_opposite = abs(((positions["Ketu"].longitude - positions["Rahu"].longitude) % 360) - 180)
check("Ketu is exactly opposite Rahu", ketu_opposite < 1e-9, f"offset {ketu_opposite:.2e} deg")
check("every longitude is in 0..360",
      all(0 <= p.longitude < 360 for p in positions.values()))
check("Saturn is at a station this date", positions["Saturn"].stationary,
      "it turns direct on 11 Dec 2026 — a real event the engine should see")
almanac = panchang(moment, positions)
check("tithi is 1..30", 1 <= almanac["tithi_number"] <= 30, str(almanac["tithi_number"]))
check("paksha agrees with the tithi number",
      almanac["paksha"].startswith("Shukla") == (almanac["tithi_number"] <= 15))

print("\n[6] Evidence is per-rashi, not one-size-fits-all")
evidences = evidence_for_all_rashis(positions)
check("one evidence block per rashi", len(evidences) == 12)
check("each has all nine placements", all(len(e["placements"]) == 9 for e in evidences))
check("favourable + unfavourable == 9",
      all(e["favourable_planets"] + e["unfavourable_planets"] == 9 for e in evidences))
check("the twelve differ from each other",
      len({tuple(p["house_from_rashi"] for p in e["placements"]) for e in evidences}) == 12,
      "if these collapsed, every rashi would read the same")
mesh = next(e for e in evidences if e["rashi_id"] == "mesh")
check("Mesh is in Sade Sati on this date",
      any("Sade Sati" in c for c in mesh["special_conditions"]),
      "Saturn is in Meen, the 12th from Mesh")

print("\n[7] Day-relative tone spreads across the twelve")
ranks = sorted(e["day_rank"] for e in evidences)
check("ranks are 1..12 with no ties", ranks == list(range(1, 13)))
tones = {e["overall_tone"] for e in evidences}
check("all three tones are used", tones == {"mostly supportive", "mixed", "needs care"},
      "an absolute score put 8 of 12 in 'needs care'; relative ranking fixes that")

print("\n[8] The same date always gives the same astrology")
again = evidence_for_all_rashis(planet_positions(reference_moment(day)))
check("recomputing is identical", again == evidences,
      "a re-run must not change a published day's calculations")
other = evidence_for_all_rashis(planet_positions(reference_moment(date(2026, 12, 25))))
check("a different date gives different astrology", other != evidences)

print("\n" + ("ALL PASSED" if not FAILURES else f"{len(FAILURES)} FAILED: {FAILURES}"))
sys.exit(1 if FAILURES else 0)
