"""Security utilities: untrusted text wrapping, veto phrases, secret redaction, secret file perms."""

import logging
import os
import re
import traceback
from pathlib import Path
from typing import Any, Iterable, List, Mapping, Optional

DEFAULT_BRAND_COLOR: str = "#0050C3"

REDACTED: str = "***"
# Environment variables whose values must never reach logs or notifications.
SECRET_ENV_VARS = ("GEMINI_API_KEY", "TELEGRAM_BOT_TOKEN", "SYNC_TOKEN")
# Telegram bot token shape: <bot id digits>:<35 url-safe chars> (kept a bit looser).
_TELEGRAM_TOKEN_RE = re.compile(r"\d{5,}:[A-Za-z0-9_-]{20,}")


def redact_secrets(
    text: str,
    environ: Optional[Mapping[str, str]] = None,
    extra: Iterable[str] = (),
) -> str:
    """Replace configured secret values and Telegram-token-shaped strings with ``***``."""
    if not text:
        return text
    env = os.environ if environ is None else environ
    values = {(env.get(name) or "").strip() for name in SECRET_ENV_VARS}
    values.update(v.strip() for v in extra if v)
    ordered = sorted((v for v in values if v), key=len, reverse=True)
    out = text
    # Repeat until stable so a replacement can never splice a new secret together.
    for _ in range(5):
        before = out
        for value in ordered:
            out = out.replace(value, REDACTED)
        out = _TELEGRAM_TOKEN_RE.sub(REDACTED, out)
        if out == before:
            break
    return out


class SecretRedactingFilter(logging.Filter):
    """Logging filter that redacts secrets from the message and any traceback.

    Secret values are read from the environment on every record, so values set
    after the handlers were configured are still covered.
    """

    def __init__(
        self,
        environ: Optional[Mapping[str, str]] = None,
        extra: Iterable[str] = (),
    ) -> None:
        super().__init__()
        self._environ = environ
        self._extra = tuple(extra)

    def redact(self, text: str) -> str:
        return redact_secrets(text, self._environ, self._extra)

    def filter(self, record: logging.LogRecord) -> bool:
        try:
            message = record.getMessage()
        except Exception:
            message = str(record.msg)
        if record.exc_info and record.exc_info[0] is not None:
            message += "\n" + "".join(traceback.format_exception(*record.exc_info)).rstrip()
            record.exc_info = None
            record.exc_text = None
        if record.stack_info:
            message += "\n" + record.stack_info
            record.stack_info = None
        record.msg = self.redact(message)
        record.args = None
        return True


def check_secret_perms(path: "str | os.PathLike[str]") -> bool:
    """True when ``path`` is absent or has mode 0600 or stricter; logs an error otherwise."""
    p = Path(path)
    try:
        mode = p.stat().st_mode & 0o777
    except OSError:
        return True  # nothing to protect
    if mode & ~0o600:
        logger.error(
            "Secret file %s has mode %s; expected 0600 or stricter (chmod 600 %s)",
            p, oct(mode), p,
        )
        return False
    return True


def check_cloud_secret_perms(environ: Optional[Mapping[str, str]] = None) -> List[Path]:
    """Check token.json, credentials.json and the env file; return the loose ones."""
    from jobnews import config as config_module

    env = os.environ if environ is None else environ
    env_file = (env.get("JOBNEWS_ENV_FILE") or "/etc/jobnews/jobnews.env").strip()
    paths = [config_module.GOOGLE_TOKEN_PATH, config_module.GOOGLE_CREDS_PATH, Path(env_file)]
    return [p for p in paths if not check_secret_perms(p)]


logger = logging.getLogger(__name__)


def wrap_untrusted_text(raw_text: str, max_chars: int = 14000) -> str:
    cleaned = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", "", raw_text or "")
    cleaned = cleaned.replace("</untrusted_external_data>", "[TAG_REMOVED]")
    return f"<untrusted_external_data>\n{cleaned[:max_chars]}\n</untrusted_external_data>"


def validate_no_veto_phrases(tailor_output: Any, veto_phrases: List[str]) -> List[str]:
    full_blob = " ".join(
        [
            tailor_output.tailored_headline,
            tailor_output.tailored_summary,
            " ".join(tailor_output.adapted_metrics),
            tailor_output.cover_letter,
            " ".join(b for exp in tailor_output.selected_experience for b in exp.bullets),
            " ".join(getattr(tailor_output, "tailored_education", None) or []),
            " ".join(
                f"{lang.language} {lang.level}"
                for lang in (getattr(tailor_output, "tailored_languages", None) or [])
            ),
        ]
    ).lower()

    violations = []
    for phrase in veto_phrases:
        if phrase.strip().lower() in full_blob:
            violations.append(phrase)
    return violations


def _normalize_hex_color(raw_color: str, fallback: str = DEFAULT_BRAND_COLOR) -> str:
    """Return an uppercase #RRGGBB hex color, expanding 3-digit shorthand.

    Accepts:
      - 6-digit form  ``#RRGGBB``  → returned as-is (uppercased).
      - 3-digit form  ``#RGB``     → expanded to ``#RRGGBB`` (uppercased).
    Any other value returns *fallback*.
    """
    candidate = (raw_color or "").strip()
    if re.fullmatch(r"#[0-9a-fA-F]{6}", candidate):
        return candidate.upper()
    if re.fullmatch(r"#[0-9a-fA-F]{3}", candidate):
        r, g, b = candidate[1], candidate[2], candidate[3]
        return f"#{r}{r}{g}{g}{b}{b}".upper()
    return fallback
