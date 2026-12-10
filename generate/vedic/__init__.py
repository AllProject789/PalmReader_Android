"""Vedic (sidereal) calculation engine for the general daily Rashifal.

Three layers, deliberately separate:

    ephemeris.py  where the grahas are       (astronomy — Swiss Ephemeris)
    gochar.py     what that means per rashi  (classical transit rules)
    rashis.py     the twelve signs themselves

Nothing here calls a language model, and nothing here needs a birth chart.
The whole package is pure computation: same date in, same numbers out.
"""
