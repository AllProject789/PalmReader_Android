"""The twelve Vedic rashis (moon signs), and what a reader uses to find theirs.

These replaced an earlier Western sun-sign table, now removed. The twelve
divisions are the same twelve 30-degree arcs in the same order — Mesh is the
first, Vrishabh the second — so an app's existing sign icons stay correct
(Mesh means ram, Vrishabh means bull). What changes is which zodiac the arcs
are measured against: sidereal (Lahiri) here, tropical there, currently about
24 degrees apart.

NO DATE RANGES. A sun sign follows from the birth DATE alone, which is why
"Mar 21 - Apr 20" works for it. A moon sign depends on where the Moon was at
birth; the Moon crosses a rashi in roughly 2.25 days, so it cannot be derived
from a birthday at all. Printing Gregorian dates beside a rashi would tell
the reader to pick the wrong one.

Instead each rashi carries its NAME LETTERS — the plain initial letters a
printed Indian newspaper lists beside each rashi (Mesh: A, L, E), so a reader
can find theirs from the first letter of their given name. Deliberately the
short newspaper set, not the full nakshatra-pada syllables (Chu, Che, Cho…).
It is fixed data, not anything a model produced.
"""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Rashi:
    #: 1-12, the classical rashi number. Also its sidereal sign index + 1.
    number: int
    #: Stable key for the app: never translated, never changes. The app keys
    #: its icons and its own strings on this, exactly as it did on the old
    #: sun-sign ids.
    id: str
    #: Sanskrit/Hindi name, the one Indian readers look for.
    name: str
    #: The Western sign occupying the same arc. Published so an app migrating
    #: from sun signs can map its existing assets without a lookup table.
    western_equivalent: str
    #: Traditional ruling planet, used by the transit rules.
    lord: str
    #: Name-initial letters in Devanagari, the newspaper set (अ, ल, ई).
    letters_native: tuple[str, ...]
    #: The same letters romanised (A, L, E). A few collapse in Roman —
    #: ट and त are both "T" — exactly as in English-language Indian papers.
    letters_roman: tuple[str, ...]


RASHIS: list[Rashi] = [
    Rashi(1, "mesh", "Mesh", "Aries", "Mars",
          ("अ", "ल", "ई"), ("A", "L", "E")),
    Rashi(2, "vrishabh", "Vrishabh", "Taurus", "Venus",
          ("ब", "व", "उ"), ("B", "V", "U")),
    Rashi(3, "mithun", "Mithun", "Gemini", "Mercury",
          ("क", "छ", "घ"), ("K", "Chh", "Gh")),
    Rashi(4, "kark", "Kark", "Cancer", "Moon",
          ("ड", "ह"), ("D", "H")),
    Rashi(5, "simha", "Simha", "Leo", "Sun",
          ("म", "ट"), ("M", "T")),
    Rashi(6, "kanya", "Kanya", "Virgo", "Mercury",
          ("प", "ठ", "ण"), ("P", "Th", "N")),
    Rashi(7, "tula", "Tula", "Libra", "Venus",
          ("र", "त"), ("R", "T")),
    Rashi(8, "vrishchik", "Vrishchik", "Scorpio", "Mars",
          ("न", "य"), ("N", "Y")),
    Rashi(9, "dhanu", "Dhanu", "Sagittarius", "Jupiter",
          ("भ", "ध", "फ", "ढ"), ("Bh", "Dh", "F")),
    Rashi(10, "makar", "Makar", "Capricorn", "Saturn",
          ("ख", "ज"), ("Kh", "J")),
    Rashi(11, "kumbh", "Kumbh", "Aquarius", "Saturn",
          ("ग", "स", "श", "ष"), ("G", "S", "Sh")),
    Rashi(12, "meen", "Meen", "Pisces", "Jupiter",
          ("द", "च", "झ", "थ"), ("D", "Ch", "Z", "Th")),
]

RASHI_IDS = [r.id for r in RASHIS]
BY_ID = {r.id: r for r in RASHIS}

#: sidereal sign index (0-11) -> Rashi. The ephemeris speaks in 0-based sign
#: indices; everything classical speaks in 1-based rashi numbers.
BY_SIGN_INDEX = {r.number - 1: r for r in RASHIS}


def house_from(rashi_number: int, sign_index: int) -> int:
    """Which house a sidereal sign occupies counted FROM a rashi.

    The standard Vedic "Nth from" convention: the rashi itself is the 1st,
    the next sign the 2nd, and so on round to the 12th. This single function
    is what turns "Saturn is in Meen" into "Saturn is in the 12th from Mesh",
    which is the only thing the classical transit rules care about.
    """
    return ((sign_index - (rashi_number - 1)) % 12) + 1


#: What each house counted from the moon sign is traditionally about. Handed
#: to the model as the vocabulary for a house, so it describes the right area
#: of life instead of guessing one.
HOUSE_THEMES: dict[int, str] = {
    1: "yourself, health, mood, how you come across",
    2: "money in hand, savings, family, speech",
    3: "courage, effort, siblings, short trips, communication",
    4: "home, mother, property, vehicles, peace of mind",
    5: "children, studies, creativity, romance",
    6: "competition, debts, health niggles, daily work, rivals",
    7: "partnership, marriage, business dealings, the public",
    8: "sudden turns, obstacles, delays, hidden matters",
    9: "luck, father, long journeys, faith, higher learning",
    10: "career, work status, reputation, authority",
    11: "income, gains, friends, elder siblings, wishes fulfilled",
    12: "expenses, loss, travel abroad, rest, letting go",
}
