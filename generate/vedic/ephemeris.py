"""Swiss Ephemeris, configured the way Jyotish needs it.

Everything astronomical in this package comes from here, so there is exactly
one place where the zodiac, the node and the reference instant are decided.
The configuration matches the astro-chat-backend engine this was modelled on
(astrology/chart.py there): SIDEREAL, Lahiri ayanamsa, mean lunar node, with
Ketu taken as exactly opposite Rahu.

WHY SIDEREAL / LAHIRI. Vedic astrology measures from the fixed stars, not
from the moving equinox, so a tropical (Western) position is the wrong input
for every rule in gochar.py — currently by about 24 degrees, which is most of
a sign. Lahiri (Chitrapaksha) is the ayanamsa the Government of India's
Calendar Reform Committee adopted, and the one Indian panchangs and almanacs
print, so it is the one a reader's own almanac will agree with.

WHICH EPHEMERIS FILE. None is bundled. pyswisseph falls back to its built-in
Moshier analytical ephemeris, accurate to well under an arcsecond for modern
dates. A rashi is 30 degrees wide and the finest division used here, the
nakshatra, is 13 degrees 20 minutes, so that precision is several orders of
magnitude more than any rule in this package can notice. Set SE_EPHE_PATH if
you ever want the JPL-derived .se1 files; nothing else needs to change.

THE REFERENCE INSTANT. A newspaper column is written for a whole day, but the
sky moves during it — the Moon alone crosses about 13 degrees, and changes
rashi every ~2.25 days. So one instant per date has to stand for the day, and
that choice is a convention, not a fact. We use 06:00 IST, close to sunrise
over India, which is the moment a traditional panchang day is reckoned from.
It is recorded in every published file, and any rashi the Moon enters or
leaves during the IST day is reported alongside, so a reader near the edge is
not told something silently wrong.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, time, timedelta, timezone

import swisseph as swe

#: India Standard Time. Fixed offset, no DST, so a plain timezone is correct
#: and avoids depending on the tz database being present.
IST = timezone(timedelta(hours=5, minutes=30))

#: The instant each day's sky is read at. See the module docstring.
REFERENCE_LOCAL_TIME = time(6, 0)
REFERENCE_TIME_LABEL = "06:00 IST (Asia/Kolkata), approximately sunrise over India"

AYANAMSA_NAME = "Lahiri (Chitrapaksha)"

#: The nine grahas, in the classical order. Rahu is the MEAN node (the node
#: Indian almanacs print); Ketu is derived from it, 180 degrees away.
PLANET_IDS: dict[str, int] = {
    "Sun": swe.SUN,
    "Moon": swe.MOON,
    "Mars": swe.MARS,
    "Mercury": swe.MERCURY,
    "Jupiter": swe.JUPITER,
    "Venus": swe.VENUS,
    "Saturn": swe.SATURN,
    "Rahu": swe.MEAN_NODE,
}
PLANET_ORDER = list(PLANET_IDS) + ["Ketu"]

#: The 27 nakshatras, each 13 deg 20 min of sidereal longitude.
NAKSHATRAS = [
    "Ashwini", "Bharani", "Krittika", "Rohini", "Mrigashira", "Ardra",
    "Punarvasu", "Pushya", "Ashlesha", "Magha", "Purva Phalguni", "Uttara Phalguni",
    "Hasta", "Chitra", "Swati", "Vishakha", "Anuradha", "Jyeshtha",
    "Mula", "Purva Ashadha", "Uttara Ashadha", "Shravana", "Dhanishta",
    "Shatabhisha", "Purva Bhadrapada", "Uttara Bhadrapada", "Revati",
]

#: The 30 tithis of a lunar month, by name within a paksha.
TITHI_NAMES = [
    "Pratipada", "Dwitiya", "Tritiya", "Chaturthi", "Panchami", "Shashthi",
    "Saptami", "Ashtami", "Navami", "Dashami", "Ekadashi", "Dwadashi",
    "Trayodashi", "Chaturdashi", "Purnima/Amavasya",
]

WEEKDAY_LORDS = {
    0: ("Monday", "Moon"), 1: ("Tuesday", "Mars"), 2: ("Wednesday", "Mercury"),
    3: ("Thursday", "Jupiter"), 4: ("Friday", "Venus"), 5: ("Saturday", "Saturn"),
    6: ("Sunday", "Sun"),
}

_CALC_FLAGS = swe.FLG_SWIEPH | swe.FLG_SIDEREAL | swe.FLG_SPEED
_SIDEREAL_READY = False


def _ensure_sidereal() -> None:
    """Set the sidereal mode once. swisseph keeps this as process-global
    state, so it must be set before any calc_ut call and must not be changed
    underneath one."""
    global _SIDEREAL_READY
    if not _SIDEREAL_READY:
        swe.set_sid_mode(swe.SIDM_LAHIRI)
        _SIDEREAL_READY = True


def reference_moment(day: date) -> datetime:
    """The instant this date's sky is read at, as an aware IST datetime."""
    return datetime.combine(day, REFERENCE_LOCAL_TIME, tzinfo=IST)


def julian_day(moment: datetime) -> float:
    utc = moment.astimezone(timezone.utc)
    return swe.julday(utc.year, utc.month, utc.day,
                      utc.hour + utc.minute / 60 + utc.second / 3600)


@dataclass(frozen=True)
class Position:
    """One graha at one instant. Everything downstream reads this, never
    swisseph directly."""
    planet: str
    longitude: float          # sidereal, 0-360
    sign_index: int           # 0-11, Mesh = 0
    degree_in_sign: float
    nakshatra: str
    nakshatra_pada: int
    speed: float              # degrees/day; negative means retrograde
    retrograde: bool
    stationary: bool          # turning; |speed| under a tenth of a degree/day

    @property
    def rashi_number(self) -> int:
        return self.sign_index + 1


def _position(planet: str, longitude: float, speed: float) -> Position:
    longitude %= 360.0
    nak_index = int(longitude // (360 / 27))
    pada = int((longitude % (360 / 27)) // (360 / 108)) + 1
    return Position(
        planet=planet,
        longitude=longitude,
        sign_index=int(longitude // 30),
        degree_in_sign=longitude % 30,
        nakshatra=NAKSHATRAS[nak_index],
        nakshatra_pada=pada,
        speed=speed,
        # Rahu and Ketu are always retrograde in the mean-node model; the
        # speed sign already says so, and no rule here treats that as news.
        retrograde=speed < 0,
        stationary=abs(speed) < 0.1 and planet not in ("Rahu", "Ketu"),
    )


def planet_positions(moment: datetime) -> dict[str, Position]:
    """All nine grahas at one instant."""
    _ensure_sidereal()
    jd = julian_day(moment)
    positions: dict[str, Position] = {}
    for name, planet_id in PLANET_IDS.items():
        values, _ = swe.calc_ut(jd, planet_id, _CALC_FLAGS)
        positions[name] = _position(name, values[0], values[3])
    rahu = positions["Rahu"]
    positions["Ketu"] = _position("Ketu", rahu.longitude + 180.0, rahu.speed)
    return positions


def panchang(moment: datetime, positions: dict[str, Position]) -> dict:
    """The almanac facts a Rashifal column normally opens with: the day's
    nakshatra, the tithi and its paksha, and the weekday lord.

    Tithi is the Moon's elongation from the Sun in 12-degree steps — the
    actual definition, computed, not looked up."""
    sun, moon = positions["Sun"], positions["Moon"]
    elongation = (moon.longitude - sun.longitude) % 360.0
    tithi_index = int(elongation // 12)                 # 0-29
    waxing = tithi_index < 15
    weekday_name, weekday_lord = WEEKDAY_LORDS[moment.weekday()]
    return {
        "weekday": weekday_name,
        "weekday_lord": weekday_lord,
        "moon_nakshatra": moon.nakshatra,
        "moon_nakshatra_pada": moon.nakshatra_pada,
        "tithi_number": tithi_index + 1,
        "tithi_name": TITHI_NAMES[min(tithi_index % 15, 14)],
        "paksha": "Shukla (waxing)" if waxing else "Krishna (waning)",
        "sun_moon_elongation": round(elongation, 2),
    }


def moon_sign_changes(day: date) -> list[dict]:
    """Any rashi the Moon enters during the IST calendar day.

    The reference instant is one moment, but the Moon can cross into the next
    rashi hours later — and for a column read all day that matters. Found by
    scanning the day in 15-minute steps and bisecting the crossing to the
    minute; no root-finder is needed for an event this slow and this coarse.
    """
    _ensure_sidereal()
    start = datetime.combine(day, time(0, 0), tzinfo=IST)
    step = timedelta(minutes=15)

    def sign_at(moment: datetime) -> int:
        values, _ = swe.calc_ut(julian_day(moment), swe.MOON, _CALC_FLAGS)
        return int((values[0] % 360.0) // 30)

    changes: list[dict] = []
    previous_moment = start
    previous_sign = sign_at(start)
    for stepped in range(1, 96 + 1):
        moment = start + step * stepped
        sign = sign_at(moment)
        if sign != previous_sign:
            low, high = previous_moment, moment
            while (high - low) > timedelta(minutes=1):
                middle = low + (high - low) / 2
                if sign_at(middle) == previous_sign:
                    low = middle
                else:
                    high = middle
            changes.append({"at": high.isoformat(timespec="minutes"),
                            "from_sign_index": previous_sign,
                            "to_sign_index": sign})
            previous_sign = sign
        previous_moment = moment
    return changes


def ayanamsa_value(moment: datetime) -> float:
    _ensure_sidereal()
    return swe.get_ayanamsa_ut(julian_day(moment))
