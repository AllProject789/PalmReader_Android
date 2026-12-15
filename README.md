# Daily Vedic Rashifal

General daily Rashifal for all twelve **Vedic moon signs (Chandra Rashi)**, in
eighteen languages. Generated once a day and published here as static JSON.

No birth details are involved. Every reader of a given rashi sees the same
entry, exactly like a printed Indian newspaper Rashifal.

**The predictions are calculated, not invented.** Real planetary positions come
from the Swiss Ephemeris (sidereal, Lahiri ayanamsa); classical Gochara Phala
rules decide what those positions mean for each rashi; the language model is
only allowed to put that into readable words. It cannot decide any astrology.

**Building the app? Everything you need is in
[APP_INTEGRATION.md](APP_INTEGRATION.md).** This README covers how the
Rashifal is generated.

---

## How it works

```
  GitHub Actions (started by cron-job.org at 00:02 IST; retries at
                 04:30 and 14:30 IST fill in any language that failed)
                 [00:02, 04:30: cron-job.org · 01:02, 05:30, 14:30: GitHub]
        │
        ├─ Swiss Ephemeris: where the nine grahas actually are
        ├─ classical rules: what that means from each of the 12 rashis
        ├─ model writes the English column from that evidence
        ├─ model translates it into the other 17 languages
        └─ commits latest/ and archive/ back to this repo
                    │
          app fetches latest/<lang>.json once a day
```

Nothing needs to stay running. An external scheduler starts it, GitHub
generates it and commits it. There is no server and no API for the app to call.

### Scheduling

GitHub's own `schedule` trigger is best-effort: runs were observed starting
hours late, and on some nights not at all. So the two early runs are started
by **cron-job.org** calling GitHub's `workflow_dispatch` API, and GitHub's own
schedule backs them up and makes the final retry.

| IST | Trigger | Purpose |
|---|---|---|
| 00:02 | cron-job.org | first attempt for the new IST day |
| 01:02 | GitHub `schedule` | backup for the 00:02 attempt |
| 04:30 | cron-job.org | retry 1 |
| 05:30 | GitHub `schedule` | backup for the 04:30 retry |
| 14:30 | GitHub `schedule` | final retry, after Gemini's daily quota reset |

Every run builds the **current date in Asia/Kolkata** and reuses any language
already built for that date, so a retry calls the model only for missing or
failed languages, and a duplicate run makes no calls at all. Runs never
overlap (`concurrency: daily-rashifal`), and each one checks out the branch tip
so it sees what the previous run committed.

**cron-job.org job settings** (two jobs, 00:02 and 04:30 IST; the GitHub
`schedule` runs need no setup):

| Field | Value |
|---|---|
| URL | `https://api.github.com/repos/AllProject789/PalmReader_Android/actions/workflows/daily-rashifal.yml/dispatches` |
| Method | `POST` |
| Schedule | daily at 00:02 (job 1) or 04:30 (job 2), timezone `Asia/Kolkata` |
| Headers | `Authorization: Bearer <token>`<br>`Accept: application/vnd.github+json`<br>`X-GitHub-Api-Version: 2022-11-28`<br>`Content-Type: application/json` |
| Body | `{"ref":"main"}` |
| Success | HTTP `204` (turn on failure notifications) |

**The token** is a fine-grained personal access token limited to this one
repository with only **Actions: Read and write**. It can start and cancel
workflow runs, and nothing else: no code, no secrets. It lives only in
cron-job.org's job headers. Never commit it, paste it in an issue, or put it
in a workflow file. It expires (at most a year): renew it before then, or the
triggers start failing (cron-job.org emails you, and the GitHub schedule
keeps running). If it ever leaks, revoke it on GitHub and make a new one.

**If a night's generation fails, the previous day's file stays in place.** A
language file is all-or-nothing: either the complete new day or the previous
one, never a partial file. Its `date` field shows which.

---

## How the astrology is calculated

Everything is in `generate/vedic/`, and none of it calls a model or touches
the network. Same date in, same numbers out.

| Step | Where |
|---|---|
| Planetary positions | `ephemeris.py` — Swiss Ephemeris, **sidereal**, **Lahiri (Chitrapaksha)** ayanamsa, mean lunar node, Ketu exactly opposite Rahu |
| Panchang | `ephemeris.py` — weekday lord, Moon's nakshatra and pada, tithi and paksha (from the real Sun–Moon elongation) |
| The twelve rashis | `rashis.py` — names, lords, name letters, and the "Nth from" counting rule |
| Transit interpretation | `gochar.py` — classical Gochara Phala |

**The core method is Chandra Gochar.** In a general Rashifal nobody's birth
chart is known — there is no ascendant, no natal planet, no dasha. The one
frame that still works is to judge each transiting graha by the house it
occupies **counted from the moon sign**. That is exactly the frame a newspaper
column uses, and it is why one column can serve everyone of a rashi.

Each graha is favourable or not according to the classical table in
`gochar.py` (Brihat Samhita / Phaladeepika), written out in full so a reviewer
can check it against their own almanac:

| Graha | Favourable houses from the Moon |
|---|---|
| Sun | 3, 6, 10, 11 |
| Moon | 1, 3, 6, 7, 10, 11 |
| Mars | 3, 6, 11 |
| Mercury | 2, 4, 6, 8, 10, 11 |
| Jupiter | 2, 5, 7, 9, 11 |
| Venus | 1, 2, 3, 4, 5, 8, 9, 11, 12 |
| Saturn | 3, 6, 11 |
| Rahu / Ketu | 3, 6, 10, 11 |

On top of that: graha drishti (Mars 4/7/8, Jupiter 5/7/9, Saturn 3/7/10, all
7th), sign-level conjunctions, and the named Saturn conditions — **Sade Sati**
(Saturn in the 12th, 1st or 2nd from the rashi), **Kantaka Shani** (4th) and
**Ashtama Shani** (8th).

### Timezone and the daily reference instant

A column covers a whole day, but the sky moves during it — the Moon alone
crosses about 13°. So one instant has to stand for the day, and that choice is
a **convention, not a fact**:

> **06:00 IST (Asia/Kolkata)**, close to sunrise over India, which is where a
> traditional panchang day is reckoned from.

It is recorded in every published file. Any rashi the Moon enters during the
IST day is reported in `calculations.json` under `moon_sign_changes_today`, so
a reader near the boundary is never told something silently wrong.

---

## How the writing is kept honest

```
Swiss Ephemeris  ->  classical rules  ->  structured evidence  ->  model  ->  text
      Python              Python               Python           writes only words
```

The model receives a plain-English evidence block — every graha's house from
that rashi, its classical verdict, the aspects landing on the rashi, and the
life-areas those houses govern. The prompt (`prompts/rashifal_system.txt`)
forbids it from stating any position, house, aspect, conjunction, dasha,
nakshatra, yoga or remedy that is not in that block.

**Topics are not a checklist.** A life-area is offered to the writer only
because a graha actually sits in the house that governs it. That is what stops
every entry covering career, money, health, family and travel every day
regardless of the sky.

**English is written once; the other seventeen languages are translated from
it.** Not generated independently — translated. A translator cannot introduce a
planet the calculations never found, whereas eighteen separate generations
would each drift their own way. This is what makes the astrology identical in
all eighteen languages.

A full day is **12 generation calls + 12 × 17 translation calls = 216**.

---

## Running it yourself

```bash
python3 -m venv venv
venv/bin/pip install -r requirements.txt

cp config/.env.example config/.env     # then fill in your key
chmod 600 config/.env

venv/bin/python -m generate.build_rashifal                    # all 18 languages
venv/bin/python -m generate.build_rashifal --languages en,hi  # just these
venv/bin/python -m generate.build_rashifal --evidence-only    # the astrology, no model
venv/bin/python -m generate.build_rashifal --dry-run          # the prompt, no calls
venv/bin/python tests/test_vedic.py                           # 32 checks, no API key
```

| Flag | Meaning |
|---|---|
| `--languages` | Comma-separated codes. Default: all eighteen |
| `--date` | `YYYY-MM-DD`. Default: today |
| `--pace` | Seconds before each call. `4.5` keeps a 216-call run inside a 15 req/min free tier |
| `--force` | Rebuild languages already built for that date |
| `--evidence-only` | Print the calculated astrology and stop |
| `--dry-run` | Print the plan and the prompt, call nothing |

**`--evidence-only` needs no API key at all** — it is pure computation, and the
fastest way to check the engine against your own almanac.

### Duplicate generation is prevented

A language already built for the requested date is **reused, with no calls
made**. This matters twice over: a re-run after a partial night does not pay
for work already done, and — more importantly — it cannot *replace* today's
published text with a different sample. Use `--force` to override.

---

## The review panel

### Online, read-only — the easy way to check a day

**https://allproject789.github.io/PalmReader_Android/**

Open it in any browser, phone included. It shows the latest published day in
all eighteen languages, read from the very files the app fetches, with the
evidence behind every card. A red banner lists any language that was not
generated that night. No buttons: it cannot generate or spend API quota.

It is rebuilt automatically after every nightly run
(`.github/workflows/pages.yml`, built by `panel/build_site.py`). One-time
setup: **Settings → Pages → Source: GitHub Actions**. The repository is
public, so the page is too; `noindex` keeps it out of search results.

### Local, with generation

A local page for reading the day's Rashifal and checking it against the
calculations that produced it.

```bash
venv/bin/python panel/serve.py
```

Then open **http://127.0.0.1:8900/** (it opens your browser for you). Bound to
`127.0.0.1` only — the Generate button spends real API credit, so nothing
outside your machine may reach it.

What it shows:

- **A date picker.** Opens on whatever date is published in `latest/`, not on
  your computer's date. The job builds the current IST date, which differs
  from a non-IST computer's date for part of the day, and before the 00:02 IST
  run today has nothing built yet.
- **All eighteen languages as chips**, each with a green dot when that language
  is already built for the chosen date.
- **All twelve rashis**, each showing the prediction in the selected language,
  its tone badge, and the name letters a reader uses to find their rashi.
  Devanagari, Thai, CJK and Arabic render in proper fonts; Urdu is
  right-aligned in Nastaliq.
- **"Why this says what it says"** on every card — expands to the full
  evidence: all nine grahas with their house from that rashi and classical
  verdict, retrograde and stationary flags, aspects landing on the rashi, Sade
  Sati / Guru Bal / Chandra Bal, and the day rank. This is where you check
  that "Jupiter supports your savings" really is Jupiter in the 2nd.
- **The day's panchang** across the top — weekday and its lord, tithi and
  paksha, the Moon's nakshatra, conjunctions, and any Moon sign change.

### Generating from the panel

**Generate Rashifal** builds the selected language; **Generate remaining N**
builds every language still missing. Progress streams into a log as it runs.

**A language that already exists is never regenerated.** The button reads
"Already generated ✓" and is disabled, and even the bulk button skips what is
already there — it runs the same `generate.build_rashifal` the scheduled job
runs, and that reuses any file already built for the date. There is
deliberately no force option in the panel: a published day's text should not
change under the reader. Use `--force` on the command line if you really mean
to replace it.

The panel needs the provider settings the generator needs — either in
`config/.env`, or exported in the shell you start the server from.

---

## Changing the model or provider

The generator is provider-independent — it speaks the OpenAI chat-completions
protocol, which Gemini, NVIDIA NIM, Groq, Mistral and OpenRouter all expose.

`config/.env` holds a named block per provider, so both sets of credentials
can live side by side and switching is **one line**:

```
HOROSCOPE_PROVIDER=gemini          # or nvidia

HOROSCOPE_GEMINI_KEY=...
HOROSCOPE_GEMINI_BASE_URL=https://generativelanguage.googleapis.com/v1beta/openai
HOROSCOPE_GEMINI_MODEL=gemini-3.5-flash-lite

HOROSCOPE_NVIDIA_KEY=nvapi-...
HOROSCOPE_NVIDIA_BASE_URL=https://integrate.api.nvidia.com/v1
HOROSCOPE_NVIDIA_MODEL=nvidia/nemotron-3-ultra-550b-a55b
```

Adding a third provider is one entry in `NAMED_PROVIDERS` in
`generate/settings.py` and three lines here.

**For the scheduled job** there is no `.env` on the runner, so CI supplies one
provider through the plain names as **repository secrets** (Settings → Secrets
and variables → Actions):

```
HOROSCOPE_API_KEY    the key
HOROSCOPE_BASE_URL   the endpoint
HOROSCOPE_MODEL      the model name
```

Those **win over the named blocks** when set, so CI behaviour can never be
changed by something in a local file.

### If you switch to NVIDIA Nemotron

Just set `HOROSCOPE_PROVIDER=nvidia`. The generator applies
`chat_template_kwargs: {"thinking": false}` automatically for it — that flag
is not a tuning preference but the thing that makes Nemotron answer at all.
It is a reasoning model and will otherwise spend its whole token budget
thinking before writing anything (measured at **1,333 reasoning tokens for a
40-word entry**, versus 0 with the flag), and under a normal `max_tokens` it
returns **no content at all**. `HOROSCOPE_EXTRA_BODY` still overrides it if
you ever need something different.

**On the choice of provider:** a 108-call comparison across all eighteen
languages found both providers equally reliable (100% success each), with
Gemini about **6× faster on average and 14× faster at the tail** (1.12s vs
6.95s average; 1.8s vs 25.0s slowest). Gemini is the default for that reason;
NVIDIA is a working fallback.

## Editing how the Rashifal reads

The writing instructions are in `prompts/`, deliberately separate from the
Python:

- `rashifal_system.txt` — house style, and the rule forbidding invented astrology
- `rashifal_user.txt` — the per-rashi template the evidence is poured into
- `rashifal_translate_system.txt` / `_user.txt` — translation, which may not add claims

Changing how a Rashifal reads should never mean touching the generator, and
can never change the astrology.

---

## Limitations worth knowing

1. **A general Rashifal has far less to work with than a personal one.** No
   ascendant, no natal chart, no dasha — only today's transits counted from
   twelve moon signs. That is the honest ceiling of the newspaper format, and
   the same ceiling the printed columns work under.
2. **One instant stands for the whole day** (06:00 IST). Correct for a daily
   column, but the Moon can change rashi hours later; `calculations.json`
   reports when.
3. **The favourable-house table is tradition, not physics.** Different almanacs
   vary slightly — particularly on Rahu/Ketu. The table is written out in
   `gochar.py` precisely so it can be argued with and changed in one place.
4. **`overall_tone` is a comparison, not a verdict.** Counted absolutely, the
   classical table puts most rashis in "unfavourable" most days — on 11 Dec
   2026, eight of twelve. That is a property of the table, not a reading of the
   day. The twelve are therefore ranked against each other, which is the spread
   a real column has. Raw counts stay in the evidence.
5. **Nine of the eighteen languages cannot be checked automatically.** For
   Hindi, Thai, Urdu, Arabic, Russian, Chinese, Japanese and Korean the
   generator verifies the text is in that language's own script and retries if
   not — that check is objective. It proves nothing for `fr, pt, it, es, da,
   ha, fil, af, tr`, which all use the Latin alphabet: a model that silently
   answered in English would pass every check. **Those nine need a native
   speaker before launch.** The run summary says so each time.
6. **No remedies.** No mantra, gemstone, fast or temple visit is ever
   generated, because none of it is calculated. If the product wants remedies,
   they need their own classical rules in Python first.

---

## Repository layout

```
APP_INTEGRATION.md                      the guide for the mobile app developer
.github/workflows/daily-rashifal.yml    the scheduled job
config/.env.example                     copy to config/.env (git-ignored)
prompts/rashifal_*.txt                  how the Rashifal is written + translated
generate/build_rashifal.py              the generator
generate/vedic/                         the calculation engine (no LLM, no network)
  ephemeris.py                            Swiss Ephemeris, sidereal/Lahiri
  rashis.py                               the twelve rashis, "Nth from" counting
  gochar.py                               classical Gochara Phala rules
tests/test_vedic.py                     32 checks on the calculations, no API key
panel/serve.py                          local review panel (127.0.0.1 only)
panel/panel.html                        its UI
panel/build_site.py                     builds the read-only online panel
.github/workflows/pages.yml             publishes it to GitHub Pages
latest/<code>.json                      what the app fetches
latest/index.json                       rashis + languages + current date
latest/calculations.json                the day's full audit trail
archive/YYYY/MM/DD/<code>.json          every past day
```

## This repository is public

Anything committed here is visible to everyone, and git history keeps it even
after a later deletion. The API key must never reach a commit — `.gitignore`
covers `config/.env`, and the scheduled job uses repository secrets. CI logs on
a public repository are world-readable, which is why the generator prints only
a masked key.
