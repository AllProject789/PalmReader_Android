"""Where the generator gets its provider from.

Nothing about the provider is hard-coded. The model, the endpoint and the key
all arrive as environment variables, so switching from one provider to another
is a configuration change and never a code change — which is the whole point,
because the provider is the part most likely to change (a free tier closing,
a better model appearing, a rate limit biting).

Two sources, in this order:

1. The real environment. This is how GitHub Actions supplies them, from
   repository secrets — there is no file on the runner, and there must not be.
2. config/.env, for local development only. Git-ignored; see .gitignore.

The environment wins, so a local file can never override what CI is told to
use.
"""
from __future__ import annotations

import json
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ENV_FILE = ROOT / "config" / ".env"
PROMPTS = ROOT / "prompts"
LATEST = ROOT / "latest"
ARCHIVE = ROOT / "archive"


class ConfigError(RuntimeError):
    pass


def _file_values() -> dict[str, str]:
    """A minimal .env reader. Deliberately not python-dotenv: this is the only
    place the dependency would be needed, and a four-line parser is easier to
    trust in a repository that holds a credential."""
    values: dict[str, str] = {}
    if not ENV_FILE.exists():
        return values
    for line in ENV_FILE.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        values[key.strip()] = value.strip().strip('"').strip("'")
    return values


def _get(name: str, default: str = "") -> str:
    return os.environ.get(name) or _file_values().get(name) or default


#: Named provider blocks, so one config file can hold more than one provider
#: and switching between them is a single line. The comparison that chose
#: Gemini left both sets of credentials in config/.env under these names;
#: rather than make anyone duplicate them under the plain names, they are
#: read directly.
#:
#: Adding a third provider is one entry here and three lines in config/.env.
NAMED_PROVIDERS = {
    "gemini": "HOROSCOPE_GEMINI",
    "nvidia": "HOROSCOPE_NVIDIA",
}

#: Nemotron is a reasoning model and will spend its entire token budget
#: thinking before writing anything — returning NO content at all under a
#: normal max_tokens. The flag is not a tuning preference, so it is applied
#: automatically when NVIDIA is selected rather than left as a trap for
#: whoever switches provider. An explicit HOROSCOPE_EXTRA_BODY still wins.
NVIDIA_EXTRA_BODY = {"chat_template_kwargs": {"thinking": False}}


class Provider:
    """The model that writes the Rashifal.

    Resolved in this order:

    1. The plain HOROSCOPE_API_KEY / _BASE_URL / _MODEL. This is what GitHub
       Actions supplies from repository secrets, and it always wins, so CI
       behaviour cannot be changed by anything in a local file.
    2. Otherwise the provider named by HOROSCOPE_PROVIDER (default "gemini"),
       read from its HOROSCOPE_TEST_<NAME>_* block.

    Both paths end in the same three values; nothing downstream knows or
    cares which was used.
    """

    def __init__(self) -> None:
        self.name = (_get("HOROSCOPE_PROVIDER", "gemini").strip().lower()
                     or "gemini")
        if self.name not in NAMED_PROVIDERS:
            raise ConfigError(
                f"HOROSCOPE_PROVIDER is {self.name!r}; expected one of "
                f"{', '.join(NAMED_PROVIDERS)}."
            )

        self.api_key = _get("HOROSCOPE_API_KEY")
        self.base_url = _get("HOROSCOPE_BASE_URL")
        self.model = _get("HOROSCOPE_MODEL")
        self.source = "HOROSCOPE_API_KEY/_BASE_URL/_MODEL"

        if not (self.api_key and self.base_url and self.model):
            prefix = NAMED_PROVIDERS[self.name]
            self.api_key = self.api_key or _get(f"{prefix}_KEY")
            self.base_url = self.base_url or _get(f"{prefix}_BASE_URL")
            self.model = self.model or _get(f"{prefix}_MODEL")
            self.source = f"{prefix}_KEY/_BASE_URL/_MODEL"

        # Provider-specific body fields as JSON, e.g. NVIDIA Nemotron needs
        # {"chat_template_kwargs": {"thinking": false}} or it spends its whole
        # token budget reasoning and returns nothing. Empty for most providers.
        raw_extra = _get("HOROSCOPE_EXTRA_BODY", "").strip()
        try:
            self.extra_body = json.loads(raw_extra) if raw_extra else {}
        except json.JSONDecodeError as exc:
            raise ConfigError(f"HOROSCOPE_EXTRA_BODY is not valid JSON: {exc}") from exc
        if not self.extra_body and self.name == "nvidia":
            self.extra_body = dict(NVIDIA_EXTRA_BODY)

        self.temperature = float(_get("HOROSCOPE_TEMPERATURE", "0.7"))
        self.max_tokens = int(_get("HOROSCOPE_MAX_TOKENS", "1200"))

        missing = [n for n, v in (("API key", self.api_key),
                                  ("base URL", self.base_url),
                                  ("model", self.model)) if not v]
        if missing:
            prefix = NAMED_PROVIDERS[self.name]
            raise ConfigError(
                f"No {', '.join(missing)} for provider {self.name!r}.\n"
                f"Set either:\n"
                f"  HOROSCOPE_API_KEY / HOROSCOPE_BASE_URL / HOROSCOPE_MODEL\n"
                f"or, for the named provider:\n"
                f"  {prefix}_KEY / {prefix}_BASE_URL / {prefix}_MODEL\n"
                f"Locally those live in config/.env; in GitHub Actions they are "
                f"repository secrets."
            )

    @property
    def masked_key(self) -> str:
        """For logs. A CI log is public on a public repository, so the key
        must never be printed even partially-identifiably."""
        return f"{self.api_key[:4]}***" if len(self.api_key) > 8 else "***"
