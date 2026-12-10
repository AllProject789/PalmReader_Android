"""What the app shows for each rashi, per language: its name and the
letters a reader uses to find it.

Both are FIXED here, never taken from the model. A model asked for "the rashi
name in Korean" will sometimes answer in Hindi (कुंभ), mix Sanskrit and
English in one language, or change its mind between days. A rashi's name is
not something that should vary, so it is a table.

Names follow each language's ordinary zodiac terms: English uses the Western
sign (Aries), Hindi and Thai their own Indian-derived names (मेष, เมษ), Urdu
and Arabic the traditional Arabic names (حمل, الحمل). Hausa and Filipino use
the English names, as horoscope columns in those languages normally do.

Letters are in Devanagari for Hindi and romanised for every other language,
so every reader can read them.
"""
from generate.languages import LANGUAGES
from generate.vedic.rashis import RASHIS, Rashi

_ENGLISH = ("Aries", "Taurus", "Gemini", "Cancer", "Leo", "Virgo", "Libra",
            "Scorpio", "Sagittarius", "Capricorn", "Aquarius", "Pisces")

#: language code -> the twelve names in classical order, Mesh first.
NAMES: dict[str, tuple[str, ...]] = {
    "en":  _ENGLISH,
    "hi":  ("मेष", "वृषभ", "मिथुन", "कर्क", "सिंह", "कन्या", "तुला",
            "वृश्चिक", "धनु", "मकर", "कुंभ", "मीन"),
    "ha":  _ENGLISH,
    "fr":  ("Bélier", "Taureau", "Gémeaux", "Cancer", "Lion", "Vierge",
            "Balance", "Scorpion", "Sagittaire", "Capricorne", "Verseau", "Poissons"),
    "pt":  ("Áries", "Touro", "Gêmeos", "Câncer", "Leão", "Virgem", "Libra",
            "Escorpião", "Sagitário", "Capricórnio", "Aquário", "Peixes"),
    "it":  ("Ariete", "Toro", "Gemelli", "Cancro", "Leone", "Vergine",
            "Bilancia", "Scorpione", "Sagittario", "Capricorno", "Acquario", "Pesci"),
    "fil": _ENGLISH,
    "ru":  ("Овен", "Телец", "Близнецы", "Рак", "Лев", "Дева", "Весы",
            "Скорпион", "Стрелец", "Козерог", "Водолей", "Рыбы"),
    "ko":  ("양자리", "황소자리", "쌍둥이자리", "게자리", "사자자리", "처녀자리",
            "천칭자리", "전갈자리", "사수자리", "염소자리", "물병자리", "물고기자리"),
    "zh":  ("白羊座", "金牛座", "双子座", "巨蟹座", "狮子座", "处女座",
            "天秤座", "天蝎座", "射手座", "摩羯座", "水瓶座", "双鱼座"),
    "ar":  ("الحمل", "الثور", "الجوزاء", "السرطان", "الأسد", "العذراء",
            "الميزان", "العقرب", "القوس", "الجدي", "الدلو", "الحوت"),
    "ja":  ("おひつじ座", "おうし座", "ふたご座", "かに座", "しし座", "おとめ座",
            "てんびん座", "さそり座", "いて座", "やぎ座", "みずがめ座", "うお座"),
    "da":  ("Vædderen", "Tyren", "Tvillingerne", "Krebsen", "Løven", "Jomfruen",
            "Vægten", "Skorpionen", "Skytten", "Stenbukken", "Vandbæreren", "Fiskene"),
    "es":  ("Aries", "Tauro", "Géminis", "Cáncer", "Leo", "Virgo", "Libra",
            "Escorpio", "Sagitario", "Capricornio", "Acuario", "Piscis"),
    "af":  ("Ram", "Bul", "Tweeling", "Kreef", "Leeu", "Maagd", "Weegskaal",
            "Skerpioen", "Boogskutter", "Steenbok", "Waterdraer", "Visse"),
    "th":  ("เมษ", "พฤษภ", "เมถุน", "กรกฎ", "สิงห์", "กันย์", "ตุลย์",
            "พิจิก", "ธนู", "มังกร", "กุมภ์", "มีน"),
    "ur":  ("حمل", "ثور", "جوزا", "سرطان", "اسد", "سنبلہ", "میزان",
            "عقرب", "قوس", "جدی", "دلو", "حوت"),
    "tr":  ("Koç", "Boğa", "İkizler", "Yengeç", "Aslan", "Başak", "Terazi",
            "Akrep", "Yay", "Oğlak", "Kova", "Balık"),
}

#: Languages whose readers get the letters in Devanagari rather than Roman.
NATIVE_LETTERS = {"hi"}

assert set(NAMES) == set(LANGUAGES), "every language needs a rashi-name row"
assert all(len(n) == len(RASHIS) for n in NAMES.values()), "twelve names per language"


def display_name(code: str, rashi: Rashi) -> str:
    return NAMES[code][rashi.number - 1]


def name_letters(code: str, rashi: Rashi) -> list[str]:
    return list(rashi.letters_native if code in NATIVE_LETTERS else rashi.letters_roman)
