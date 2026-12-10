"""One OpenAI-compatible caller, whichever provider is configured.

Gemini, NVIDIA NIM, Groq, Mistral and OpenRouter all speak the OpenAI
chat-completions protocol, so one code path serves all of them and switching
provider is a change of base_url / model / api_key alone. Anything a single
provider needs beyond the shared protocol lives in `extra_body` on its
ProviderConfig, never in a branch in this file.

This module retries TRANSPORT failures only — a timeout, a 429, a 5xx, a
reply with no content at all. Whether an answer is USABLE (right script, all
keys present) is not judged here; that is build_rashifal's check(), and the
retry for it lives there, because only the caller knows what the text was
supposed to be.

Secrets: a key enters this module only as a constructor argument and is never
logged, never put in a result object and never written to a CallResult. The
one place a key could leak is an exception string from the SDK, so errors are
scrubbed through _safe_error() before they go anywhere.
"""
from __future__ import annotations

import json
import re
import time
from dataclasses import dataclass, field
from typing import Any

from openai import OpenAI


@dataclass(frozen=True)
class ProviderConfig:
    key: str            # short id for this provider, used in log lines
    label: str          # human name for the run summary
    api_key: str
    base_url: str
    model: str
    #: Provider-specific body fields. For Nemotron this is where reasoning is
    #: switched off — see the comment on NVIDIA_EXTRA_BODY below.
    extra_body: dict[str, Any] = field(default_factory=dict)
    #: Generation settings travel with the provider so every call in a run is
    #: made the same way, and a caller cannot vary them by accident.
    temperature: float = 0.7
    max_tokens: int = 1200


#: Nemotron is a reasoning model and thinks before it answers, even when the
#: task is "write forty words". Measured on 2026-12-10 for one 40-word Aries
#: horoscope:
#:
#:   default behaviour ............ 1,333 reasoning + 69 answer tokens
#:   system "detailed thinking off"  1,227 reasoning + 64 answer tokens
#:   chat_template_kwargs off ......     0 reasoning + 63 answer tokens
#:
#: So the flag below is not a tuning preference — without it the model spends
#: roughly 22x the tokens to produce the same sentence, and a short max_tokens
#: makes it return NOTHING AT ALL because the budget is consumed while it is
#: still thinking (finish_reason "length", content null). Every sign would
#: then fail, and the build would read as a broken model rather than a
#: mis-configured one.
NVIDIA_EXTRA_BODY = {"chat_template_kwargs": {"thinking": False}}


@dataclass
class CallResult:
    """One model call. Every field the build needs to decide what to publish
    and what to report, and nothing that could carry a credential."""
    ok: bool
    provider: str
    model: str
    language: str
    sign: str
    #: Wall-clock seconds for the whole call including retries.
    elapsed_s: float = 0.0
    attempts: int = 1
    #: Token counts AS REPORTED BY THE PROVIDER. None means the provider did
    #: not report that field — never silently zero, because 0 and "not told"
    #: lead to different conclusions.
    prompt_tokens: int | None = None
    completion_tokens: int | None = None
    reasoning_tokens: int | None = None
    total_tokens: int | None = None
    usage_reported: bool = False
    raw_text: str = ""
    parsed: dict | None = None
    error: str = ""
    #: Each failed attempt, already scrubbed. Kept so the run summary can
    #: show whether a call needed retries rather than just whether it ended
    #: up succeeding.
    retry_errors: list[str] = field(default_factory=list)


def _safe_error(exc: Exception, api_key: str) -> str:
    """An exception message with any trace of the key removed. Belt and
    braces: the SDK does not normally echo keys, but a 'never log secrets'
    rule that depends on a third party's choices is not a rule."""
    text = f"{type(exc).__name__}: {exc}"
    if api_key:
        text = text.replace(api_key, "<redacted>")
        # Also catch a partially-echoed key (some servers truncate).
        if len(api_key) > 12:
            text = text.replace(api_key[:12], "<redacted>")
    return re.sub(r"(nvapi-|AIza|AQ\.)[A-Za-z0-9_\-.]{8,}", "<redacted>", text)[:500]


_FENCE = re.compile(r"^\s*```(?:json)?\s*|\s*```\s*$", re.MULTILINE)


def extract_json(text: str) -> dict | None:
    """The JSON object out of a model reply.

    Gemini wraps its JSON in ```json fences despite being told not to, and a
    model under a language instruction will sometimes add a line of its own
    before the object. Both are presentation faults, not content faults, so
    they are repaired here rather than counted as failures — a perfectly good
    horoscope should not cost a retry over a pair of backticks.
    """
    if not text:
        return None
    cleaned = _FENCE.sub("", text).strip()
    try:
        value = json.loads(cleaned)
        return value if isinstance(value, dict) else None
    except json.JSONDecodeError:
        pass
    # Fall back to the outermost {...} in the reply.
    start, end = cleaned.find("{"), cleaned.rfind("}")
    if start == -1 or end <= start:
        return None
    try:
        value = json.loads(cleaned[start:end + 1])
        return value if isinstance(value, dict) else None
    except json.JSONDecodeError:
        return None


class HoroscopeClient:
    """Calls the configured provider. One instance per run, shared by every
    language and sign, so every call in a build is made identically."""

    def __init__(self, config: ProviderConfig, *, timeout: float = 120.0,
                 max_attempts: int = 3) -> None:
        self.config = config
        self.max_attempts = max_attempts
        self._client = OpenAI(api_key=config.api_key, base_url=config.base_url,
                              timeout=timeout, max_retries=0)  # retries handled here, to count them

    def generate(self, *, system_prompt: str, user_prompt: str, sign: str,
                 language: str) -> CallResult:
        result = CallResult(ok=False, provider=self.config.key, model=self.config.model,
                            language=language, sign=sign)
        started = time.monotonic()

        for attempt in range(1, self.max_attempts + 1):
            result.attempts = attempt
            try:
                response = self._client.chat.completions.create(
                    model=self.config.model,
                    messages=[{"role": "system", "content": system_prompt},
                              {"role": "user", "content": user_prompt}],
                    temperature=self.config.temperature,
                    max_tokens=self.config.max_tokens,
                    extra_body=self.config.extra_body or None,
                )
                self._read_usage(response, result)
                message = response.choices[0].message
                text = (message.content or "").strip()

                if not text:
                    # A reasoning model that spent its whole budget thinking
                    # lands here. Worth naming precisely: "empty" would send
                    # the reader looking for a network fault.
                    finish = getattr(response.choices[0], "finish_reason", "?")
                    reasoning = getattr(message, "reasoning_content", None)
                    raise RuntimeError(
                        f"model returned no content (finish_reason={finish}, "
                        f"reasoning_tokens={result.reasoning_tokens}, "
                        f"reasoning_text_present={bool(reasoning)})"
                    )

                result.raw_text = text
                result.parsed = extract_json(text)
                result.ok = True
                break

            except Exception as exc:  # noqa: BLE001 — any failure is worth retrying
                message = _safe_error(exc, self.config.api_key)
                result.error = message
                if attempt < self.max_attempts:
                    result.retry_errors.append(f"attempt {attempt}: {message}")
                    time.sleep(min(2 ** attempt, 8))

        result.elapsed_s = round(time.monotonic() - started, 3)
        return result

    @staticmethod
    def _read_usage(response, result: CallResult) -> None:
        """Provider-reported usage only. A field the provider omits stays
        None so a log line can say "not reported" instead of implying zero."""
        usage = getattr(response, "usage", None)
        if usage is None:
            return
        result.usage_reported = True
        result.prompt_tokens = getattr(usage, "prompt_tokens", None)
        result.completion_tokens = getattr(usage, "completion_tokens", None)
        result.total_tokens = getattr(usage, "total_tokens", None)
        details = getattr(usage, "completion_tokens_details", None)
        if details is not None:
            reasoning = getattr(details, "reasoning_tokens", None)
            if reasoning is None and isinstance(details, dict):
                reasoning = details.get("reasoning_tokens")
            result.reasoning_tokens = reasoning
