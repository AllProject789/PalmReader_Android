"""The languages the app offers, and what we can check about each one.

The list mirrors the eighteen entries in the Android app's own language
picker. `code` is the BCP-47 tag the app uses and the filename it will fetch
(`latest/<code>.json`), so changing one here renames a published file — do
that only in step with the app.

`script_ranges` drives the only objective check available after generation:
whether the text is written in the writing system the language actually uses.
That check is decisive for Hindi, Thai, Urdu, Arabic, Russian, Chinese,
Japanese and Korean — a Thai horoscope in Latin letters is wrong, and no
native speaker is needed to establish it.

It proves nothing for the ten Latin-script languages. A model that silently
answers in English passes a script check while being completely wrong, and
that is the failure most worth catching. For those, generation is checked for
structure only, and the text itself needs a human who reads the language.
"""
from dataclasses import dataclass

# Unicode blocks, named once so the table below stays readable.
DEVANAGARI = ((0x0900, 0x097F),)
THAI = ((0x0E00, 0x0E7F),)
ARABIC = ((0x0600, 0x06FF), (0x0750, 0x077F), (0xFB50, 0xFDFF), (0xFE70, 0xFEFF))
CYRILLIC = ((0x0400, 0x04FF),)
HAN = ((0x4E00, 0x9FFF), (0x3400, 0x4DBF))
JAPANESE = ((0x3040, 0x309F), (0x30A0, 0x30FF)) + HAN   # kana + kanji
HANGUL = ((0xAC00, 0xD7AF), (0x1100, 0x11FF), (0x3130, 0x318F))


@dataclass(frozen=True)
class Language:
    code: str
    name: str
    #: What the model is told to write in. Spelled out where "the language"
    #: alone is ambiguous (Filipino vs Tagalog, Urdu vs Roman Urdu).
    prompt_name: str
    script_ranges: tuple[tuple[int, int], ...] = ()
    #: Right-to-left. The app needs this for layout; it is published in the
    #: JSON so the app does not have to keep its own copy of the list.
    rtl: bool = False
    #: Extra steer for languages where models are known to drift, appended to
    #: the user prompt. Kept beside the language, not in the prompt file.
    note: str = ""


#: Order follows the app's own picker, so a reviewer comparing the two lists
#: can read straight down.
LANGUAGES: dict[str, Language] = {
    "en":  Language("en", "English", "English"),
    "hi":  Language("hi", "Hindi", "Hindi", DEVANAGARI,
                    note=" — write in Hindi in Devanagari script, not Roman."),
    "ha":  Language("ha", "Hausa", "Hausa",
                    note=" — write in Hausa as spoken in Nigeria and Niger. Do not answer in English."),
    "fr":  Language("fr", "French", "French"),
    "pt":  Language("pt", "Portuguese", "Portuguese"),
    "it":  Language("it", "Italian", "Italian"),
    "fil": Language("fil", "Filipino", "Filipino (Tagalog)",
                    note=" — write in Filipino (Tagalog). Do not answer in English."),
    "ru":  Language("ru", "Russian", "Russian", CYRILLIC),
    "ko":  Language("ko", "Korean", "Korean", HANGUL),
    "zh":  Language("zh", "Chinese", "Simplified Chinese", HAN,
                    note=" — write in Simplified Chinese characters."),
    "ar":  Language("ar", "Arabic", "Modern Standard Arabic", ARABIC, rtl=True),
    "ja":  Language("ja", "Japanese", "Japanese", JAPANESE),
    "da":  Language("da", "Danish", "Danish"),
    "es":  Language("es", "Spanish", "Spanish"),
    "af":  Language("af", "Afrikaans", "Afrikaans",
                    note=" — write in Afrikaans, not Dutch and not English."),
    "th":  Language("th", "Thai", "Thai", THAI),
    "ur":  Language("ur", "Urdu", "Urdu", ARABIC, rtl=True,
                    note=" — write in Urdu in the Nastaliq/Arabic script, not Hindi and not Roman Urdu."),
    "tr":  Language("tr", "Turkish", "Turkish"),
}

ALL_CODES = list(LANGUAGES)

#: Latin-script languages other than English. A script check cannot tell these
#: apart from English, so a clean generation run says nothing about whether
#: the text is right. Flagged in the run summary so it stays visible.
UNVERIFIABLE = [c for c, l in LANGUAGES.items() if not l.script_ranges and c != "en"]


def script_ratio(text: str, code: str) -> float | None:
    """Share of alphabetic characters written in the language's own script,
    or None where the language uses the Latin alphabet and the question has
    no answer. Digits and punctuation are excluded — they are script-neutral
    and would dilute an otherwise perfect result."""
    ranges = LANGUAGES[code].script_ranges
    if not ranges:
        return None
    letters = [ch for ch in text if ch.isalpha()]
    if not letters:
        return 0.0
    inside = sum(1 for ch in letters if any(lo <= ord(ch) <= hi for lo, hi in ranges))
    return inside / len(letters)
