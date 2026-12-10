# Daily Rashifal — app integration guide

Everything the Palm app needs to show the daily Rashifal. You don't need to
read anything else in this repository.

## In short

- One file per language, one fetch per day.
- Each file holds **all 12 rashis**. Every user of that language sees the same
  text, like a newspaper column.
- There is no API, no login and no key. These are plain static JSON files.
- New files are published **every day around 05:00–05:30 IST**,
  automatically.

---

## 1. Where to fetch

```
https://raw.githubusercontent.com/AllProject789/PalmReader_Android/main/latest/<code>.json
```

`<code>` is the language code from the [table below](#7-languages), e.g.
`latest/en.json`, `latest/hi.json`.

> **Keep the base URL configurable** (remote config or a build constant).
> Hosting will move to GitHub Pages
> (`https://allproject789.github.io/PalmReader_Android/latest/<code>.json`)
> because `raw.githubusercontent.com` is rate-limited. The files and JSON
> stay the same; only the host changes.

Optional helper file in the same folder:

| File | Use |
|---|---|
| `latest/index.json` | Which languages exist and whether each is current (`languages[].current`). Useful to check freshness without downloading a full language file. Not required. |

`latest/calculations.json` is also there. **Don't use it in the app.** It is an
internal audit file: English only and astrology jargon.

---

## 2. The file

```json
{
  "schema_version": 3,
  "date": "2026-12-11",
  "language": "hi",
  "language_name": "Hindi",
  "rtl": false,
  "generated_at": "2026-12-11T00:14:02Z",
  "rashis": [
    {
      "id": "mesh",
      "number": 1,
      "name": "मेष",
      "name_en": "Mesh",
      "western_equivalent": "Aries",
      "letters": ["अ", "ल", "ई"],
      "prediction": "करियर के मामलों और पढ़ाई के लिए आज का दिन ..."
    }
  ]
}
```

The file has a few more top-level fields (`system`, `zodiac`, `ayanamsa`,
`reference_time`, `translated_from`). Ignore them; they are informational.

| Field | Meaning |
|---|---|
| `schema_version` | Currently `3`. **If it is not a version you support, don't parse the file.** Keep showing your cached copy. |
| `date` | The day this Rashifal is for (`YYYY-MM-DD`, an Indian/IST date). |
| `rtl` | `true` for Arabic (`ar`) and Urdu (`ur`). Lay those screens out right-to-left. |
| `rashis` | **Always exactly 12**, always in order Mesh (1) → Meen (12). |
| `rashis[].id` | Stable key: `mesh`, `vrishabh`, `mithun`, `kark`, `simha`, `kanya`, `tula`, `vrishchik`, `dhanu`, `makar`, `kumbh`, `meen`. Same in every language. **Use this for icons, saved preferences and logic. Never key on `name`.** |
| `rashis[].number` | 1–12. |
| `rashis[].name` | **The name to display**, already in the file's language: `Aries` (en), `मेष` (hi), `Bélier` (fr), `양자리` (ko). |
| `rashis[].letters` | Name initials that tell a reader which rashi is theirs, e.g. `A, L, E` for Mesh. Devanagari in Hindi, Roman letters in every other language. |
| `rashis[].prediction` | Today's text, about 40–60 words. |
| `name_en`, `western_equivalent` | For mapping only (e.g. if your icon assets are named `aries`). **Don't display them.** |

---

## 3. What to show

Per rashi, show **only** these:

```
 [icon from id]   Aries
                  Find your rashi: A, L, E
                  Career matters and studies hold strong support today…
```

1. **Icon**, chosen by `id`. `mesh` is the ram, `vrishabh` the bull, and so
   on: the same 12 symbols as Western zodiac icons, in the same order. Existing
   Aries…Pisces artwork can be reused.
2. **`name`**
3. **`letters`**, joined with `", "`, under a label such as "Find your
   rashi". Translate that label in the app's own strings; it is not in the
   JSON.
4. **`prediction`**
5. Optionally, the **`date`** once at the top of the screen ("Rashifal for
   11 Dec").

There is nothing else: no lucky number, colour, love/career sections, scores
or ratings.

### Do not show date ranges and do not auto-detect the rashi

These are **moon signs (rashi)**, not sun signs. A moon sign cannot be worked
out from a birth date, so `Mar 21 – Apr 20` style ranges would be wrong for
most users. Let the user **pick their rashi** from the 12, with `letters` as
the hint, the way a newspaper does. Save their choice by `id`.

---

## 4. When to fetch and caching

- Files update **once a day**. The job starts at 04:30 IST and files are
  normally live by **05:00–05:30 IST** (GitHub occasionally starts it late).
  If a language misses that run, automatic retries at **06:30 IST** and
  **14:00 IST** fill it in, so a language can occasionally arrive later in
  the day. The rule below picks that up by itself.
- **On app open / screen open:** if there is no cached copy for the user's
  language, or the cached `date` is earlier than **today's date in
  Asia/Kolkata**, fetch. Otherwise use the cache.
- Don't fetch more often than that. Repeated fetches return the same file.
- Cache the whole file per language. When the user switches language, fetch
  that language's file the same way.

Use the **IST date** (`Asia/Kolkata`) for the comparison, not the device's
local date. For a user in the US, the Indian day (and the new file) starts
the previous evening.

---

## 5. When things go wrong

The backend never publishes a broken or partial file. Each language file is
either the new day's complete 12 rashis or left untouched at the previous day.

| Situation | What you receive | What the app should do |
|---|---|---|
| Normal day | File with today's IST `date` | Show it. |
| Generation failed for a language (or before ~05:30 IST) | The **previous** day's file, older `date` | **Show it anyway.** Optionally show "Updated for 10 Dec". Never show an error for this. |
| No network | Fetch fails | Show the cached copy; if none, a friendly "Couldn't load today's Rashifal" with retry. |
| Unknown `schema_version` | A newer format | Don't parse. Keep showing cache; ask the user to update the app if needed. |
| HTTP 404 for a language | That language has never been published | Fall back to `en.json`. |

The app will never receive a file with fewer than 12 rashis or with a missing
field.

---

## 6. Text and layout notes

- **RTL:** when `rtl` is `true` (Arabic, Urdu), set the layout direction to
  RTL for the Rashifal screen.
- **Fonts:** the text includes Devanagari (Hindi), Thai, Arabic/Urdu,
  Chinese, Japanese and Korean. Make sure the app's fonts render these. Urdu
  reads best in a Nastaliq font such as Noto Nastaliq Urdu.
- Text length varies by language (Filipino is longest, up to about 480
  characters), so let the prediction view grow in height rather than
  truncating it.
- The text is plain: no HTML, no markdown.

---

## 7. Languages

| Code | Language | | Code | Language | | Code | Language |
|---|---|---|---|---|---|---|---|
| `en` | English | | `ru` | Russian | | `es` | Spanish |
| `hi` | Hindi | | `ko` | Korean | | `af` | Afrikaans |
| `ha` | Hausa | | `zh` | Chinese (Simplified) | | `th` | Thai |
| `fr` | French | | `ar` | Arabic (RTL) | | `ur` | Urdu (RTL) |
| `pt` | Portuguese | | `ja` | Japanese | | `tr` | Turkish |
| `it` | Italian | | `da` | Danish | | `fil` | Filipino |

Map the app's own language setting to one of these codes; use `en` for any
other language.

---

## 8. Integration checklist

- [ ] Base URL is configurable
- [ ] Fetch `latest/<code>.json` for the user's language; fall back to `en`
- [ ] Check `schema_version == 3`
- [ ] Cache per language; refetch only when the cached `date` is before
      today's IST date
- [ ] Show per rashi: icon (by `id`), `name`, `letters`, `prediction`
- [ ] User picks their rashi; save it by `id`; no date ranges, no
      auto-detect from birth date
- [ ] An older `date` is shown normally, never as an error
- [ ] RTL for `ar` and `ur`; fonts render all 18 languages
- [ ] Offline: show the cache, or a retry message when there is none

---

## Archive (optional)

Every past day is kept at
`archive/YYYY/MM/DD/<code>.json`, in the same format, if a "previous days"
feature is ever wanted.
