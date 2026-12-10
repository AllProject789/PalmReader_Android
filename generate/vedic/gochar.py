"""Gochar — classical transit rules, applied from each of the twelve rashis.

This is the interpretation layer, and it is deliberately the only place where
astrology (as opposed to astronomy) is decided. ephemeris.py says where the
planets are; this module says what that means counted from a given moon sign;
build_rashifal.py hands the result to a model that may only put it into words.

THE CORE RULE. In a general Rashifal nobody's birth chart is known — there is
no ascendant, no natal planet, no dasha. The one frame that still works is
Chandra Gochar: judge every transiting planet by the house it occupies
COUNTED FROM THE MOON SIGN. That is exactly the frame an Indian newspaper
column uses, and it is why the column can be written for everyone of a rashi
at once.

THE BENEFIC-HOUSE TABLE below is the classical Gochara Phala, as given in
Brihat Samhita and repeated in Phaladeepika: for each graha, the houses from
the Moon in which its transit is held to give good results. Everything else
in this module is derived from it. It is a table of tradition, not of
physics, and it is written out here so a reviewer can check it against their
own almanac rather than guess what the code believes.
"""
from __future__ import annotations

from .ephemeris import Position
from .rashis import HOUSE_THEMES, RASHIS, Rashi, house_from

#: Houses from the Moon in which each graha's transit is classically
#: favourable. Any other house is treated as unfavourable for that graha.
FAVOURABLE_HOUSES: dict[str, frozenset[int]] = {
    "Sun": frozenset({3, 6, 10, 11}),
    "Moon": frozenset({1, 3, 6, 7, 10, 11}),
    "Mars": frozenset({3, 6, 11}),
    "Mercury": frozenset({2, 4, 6, 8, 10, 11}),
    "Jupiter": frozenset({2, 5, 7, 9, 11}),
    "Venus": frozenset({1, 2, 3, 4, 5, 8, 9, 11, 12}),
    "Saturn": frozenset({3, 6, 11}),
    "Rahu": frozenset({3, 6, 10, 11}),
    "Ketu": frozenset({3, 6, 10, 11}),
}

#: Graha drishti — the houses ahead a planet casts its aspect on, counted
#: from where it stands. Every graha aspects the 7th; Mars, Jupiter and
#: Saturn have their additional special aspects. The nodes are given the
#: Jupiter-like 5/7/9, which is the commonest treatment.
ASPECTS: dict[str, tuple[int, ...]] = {
    "Sun": (7,), "Moon": (7,), "Mercury": (7,), "Venus": (7,),
    "Mars": (4, 7, 8),
    "Jupiter": (5, 7, 9),
    "Saturn": (3, 7, 10),
    "Rahu": (5, 7, 9), "Ketu": (5, 7, 9),
}

#: The grahas held to give difficult results by nature. Used only to describe
#: an aspect's flavour — the house table above is what decides a placement.
NATURAL_MALEFICS = frozenset({"Sun", "Mars", "Saturn", "Rahu", "Ketu"})

#: Saturn's position from the Moon is the single most-quoted thing in Indian
#: popular astrology, so it is named explicitly rather than left as "Saturn
#: in an unfavourable house".
SATURN_PHASES: dict[int, str] = {
    12: "Sade Sati, first phase (rising) — Saturn in the 12th from this rashi",
    1: "Sade Sati, peak phase — Saturn over this rashi itself",
    2: "Sade Sati, final phase (setting) — Saturn in the 2nd from this rashi",
    4: "Kantaka Shani — Saturn in the 4th from this rashi",
    8: "Ashtama Shani — Saturn in the 8th from this rashi",
}


def _placement(planet: str, position: Position, rashi: Rashi) -> dict:
    house = house_from(rashi.number, position.sign_index)
    favourable = house in FAVOURABLE_HOUSES[planet]
    return {
        "planet": planet,
        "house_from_rashi": house,
        "house_theme": HOUSE_THEMES[house],
        "sign": RASHIS[position.sign_index].name,
        "degree": round(position.degree_in_sign, 2),
        "nakshatra": position.nakshatra,
        "retrograde": position.retrograde,
        "stationary": position.stationary,
        "verdict": "favourable" if favourable else "unfavourable",
        "rule": (f"{planet} transiting the {house}th from the moon sign is "
                 f"{'favourable' if favourable else 'unfavourable'} by classical "
                 f"Gochara Phala (favourable houses for {planet}: "
                 f"{', '.join(str(h) for h in sorted(FAVOURABLE_HOUSES[planet]))})"),
    }


def _aspects_received(positions: dict[str, Position], rashi: Rashi) -> list[dict]:
    """Which grahas cast an aspect onto the rashi itself (its 1st house).

    Aspects are counted FORWARD from the planet, so a planet standing H
    houses from the rashi sees the rashi at ((13 - H) mod 12) + 1 houses from
    itself. Worth spelling out, because the obvious `13 - H` is wrong at both
    ends and silently off by one in the middle: a planet in the 7th is 7th
    from the rashi (mutual), not 6th, and a planet in the 4th is seen by
    Saturn's 10th aspect, not a 9th that does not exist.
    """
    received = []
    for planet, position in positions.items():
        house = house_from(rashi.number, position.sign_index)
        if house == 1:
            continue                      # standing in the rashi, not aspecting it
        distance_to_rashi = ((13 - house) % 12) + 1
        if distance_to_rashi in ASPECTS[planet]:
            received.append({
                "planet": planet,
                "from_house": house,
                "nature": "malefic" if planet in NATURAL_MALEFICS else "benefic",
                "rule": f"{planet} in the {house}th casts its {distance_to_rashi}th aspect "
                        f"onto {rashi.name} itself",
            })
    return received


def _conjunctions(positions: dict[str, Position]) -> list[dict]:
    """Grahas sharing a sign today. Sign-level (whole-sign) conjunction, the
    same resolution everything else here works at."""
    by_sign: dict[int, list[str]] = {}
    for planet, position in positions.items():
        by_sign.setdefault(position.sign_index, []).append(planet)
    return [{"sign": RASHIS[sign_index].name,
             "sign_index": sign_index,
             "planets": planets}
            for sign_index, planets in sorted(by_sign.items())
            if len(planets) > 1]


def _themes(placements: list[dict]) -> dict[str, list[str]]:
    """The areas of life today's placements actually speak to.

    Only houses holding a planet appear. This is what stops the writing from
    covering career, money, health, family and travel every single day
    regardless of the sky: a topic is available to the model only because a
    graha is sitting in the house that governs it.
    """
    supported, caution = [], []
    for placement in placements:
        entry = f"{placement['house_theme']} ({placement['planet']} in the {placement['house_from_rashi']}th)"
        (supported if placement["verdict"] == "favourable" else caution).append(entry)
    return {"supported": supported, "caution": caution}


def evidence_for_rashi(rashi: Rashi, positions: dict[str, Position]) -> dict:
    """Everything calculated that bears on one rashi today.

    This dict is the ONLY thing the language model is given about astrology.
    If a claim is not in here, the model has no basis for it and the prompt
    forbids it.
    """
    placements = [_placement(planet, positions[planet], rashi)
                  for planet in positions]
    placements.sort(key=lambda p: p["house_from_rashi"])

    saturn_house = house_from(rashi.number, positions["Saturn"].sign_index)
    jupiter_house = house_from(rashi.number, positions["Jupiter"].sign_index)
    moon_house = house_from(rashi.number, positions["Moon"].sign_index)

    special: list[str] = []
    if saturn_house in SATURN_PHASES:
        special.append(SATURN_PHASES[saturn_house])
    if jupiter_house in FAVOURABLE_HOUSES["Jupiter"]:
        special.append(f"Guru Bal — Jupiter favourably placed in the {jupiter_house}th "
                       f"from this rashi")
    if moon_house in FAVOURABLE_HOUSES["Moon"]:
        special.append(f"Chandra Bal — the Moon is in the {moon_house}th from this rashi today")
    else:
        special.append(f"Chandra Bal is weak — the Moon is in the {moon_house}th from this rashi today")

    favourable_count = sum(1 for p in placements if p["verdict"] == "favourable")
    return {
        "rashi_id": rashi.id,
        "rashi_number": rashi.number,
        "rashi_name": rashi.name,
        "western_equivalent": rashi.western_equivalent,
        "rashi_lord": rashi.lord,
        "lord_placement": next(p for p in placements if p["planet"] == rashi.lord),
        "placements": placements,
        "aspects_on_rashi": _aspects_received(positions, rashi),
        "special_conditions": special,
        "themes": _themes(placements),
        "favourable_planets": favourable_count,
        "unfavourable_planets": len(placements) - favourable_count,
        # overall_tone is filled in by evidence_for_all_rashis, which can see
        # the other eleven. On its own a rashi cannot be scored sensibly —
        # see that function.
        "overall_tone": None,
        "day_rank": None,
    }


def evidence_for_all_rashis(positions: dict[str, Position]) -> list[dict]:
    """All twelve rashis for one day, with each one's tone set RELATIVE to
    the other eleven.

    Why relative. The classical table gives most grahas only three or four
    favourable houses out of twelve, so counted absolutely almost every rashi
    is "unfavourable" almost every day — on 11 Dec 2026, eight of twelve. That
    is a property of the table, not a reading of the day, and a column that
    tells eight rashis in twelve to be careful every morning is both useless
    and untrue to the format.

    Ranking the twelve against each other restores the spread a newspaper
    column actually has: on any given day some rashis genuinely do have more
    support than others, and that comparison is exactly what the counts can
    honestly answer. The raw favourable/unfavourable counts stay in the
    evidence unchanged, so nothing is hidden — this only decides which of
    three words the writer is handed.
    """
    evidences = [evidence_for_rashi(rashi, positions) for rashi in RASHIS]
    ordered = sorted(evidences, key=lambda e: e["favourable_planets"], reverse=True)
    for rank, evidence in enumerate(ordered, start=1):
        evidence["day_rank"] = rank
        evidence["overall_tone"] = ("mostly supportive" if rank <= 4
                                    else "mixed" if rank <= 8
                                    else "needs care")
        evidence["day_rank_note"] = (
            f"{rank} of 12 by favourable placements today "
            f"({evidence['favourable_planets']} of 9 grahas favourably placed). "
            f"This is a comparison with the other eleven rashis for this date, "
            f"not an absolute score."
        )
    return evidences


def sky_snapshot(positions: dict[str, Position]) -> dict:
    """The shared sky, identical for all twelve rashis. Published once per
    file rather than repeated twelve times."""
    return {
        "planets": [
            {"planet": planet,
             "sign": RASHIS[position.sign_index].name,
             "sign_number": position.rashi_number,
             "degree": round(position.degree_in_sign, 2),
             "nakshatra": position.nakshatra,
             "nakshatra_pada": position.nakshatra_pada,
             "retrograde": position.retrograde,
             "stationary": position.stationary}
            for planet, position in positions.items()
        ],
        "conjunctions": _conjunctions(positions),
    }
