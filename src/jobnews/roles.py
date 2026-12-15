"""Deployment roles and role resolution."""
from __future__ import annotations

from enum import Enum
from typing import Mapping, Optional

from jobnews.models import ConfigurationError

ROLE_ENV_VAR = "JOBNEWS_ROLE"


class Role(str, Enum):
    STANDALONE = "standalone"
    CLOUD = "cloud"
    WORKER = "worker"


class BrowserNotAllowedError(RuntimeError):
    """Raised when the persistent LinkedIn browser profile is requested in the cloud role."""


_active_role: Role = Role.STANDALONE


def set_active_role(role: Role) -> None:
    """Record the role of this process; browser launch sites consult it."""
    global _active_role
    _active_role = role


def get_active_role() -> Role:
    return _active_role


def browser_allowed(role: Optional[Role] = None) -> bool:
    """The cloud role must never open the persistent LinkedIn profile (Requirement 2.1)."""
    return (role if role is not None else _active_role) is not Role.CLOUD


def ensure_browser_allowed(site: str = "browser") -> None:
    if not browser_allowed():
        raise BrowserNotAllowedError(
            f"{site}: launching the persistent browser profile is not allowed in the cloud role"
        )


def agents_for_role(role: Role, names: "tuple[str, ...]") -> "list[str]":
    """Filter agent names to those the role runs (cloud has no Apply)."""
    return [n for n in names if not (role is Role.CLOUD and n == "apply")]


def _parse(value: str, source: str) -> Role:
    try:
        return Role(value.strip().lower())
    except ValueError:
        valid = ", ".join(r.value for r in Role)
        raise ConfigurationError([f"{source}: invalid role {value!r} (expected one of: {valid})"])


def resolve_role(
    cli_flag: Optional[str],
    env: Mapping[str, str],
    cfg_role: Optional[str],
) -> Role:
    """Pick the role: --role flag, then JOBNEWS_ROLE, then config.yaml, then standalone.

    Empty or whitespace-only values count as unset.
    """
    candidates = (
        (cli_flag, "--role"),
        (env.get(ROLE_ENV_VAR), ROLE_ENV_VAR),
        (cfg_role, "config.yaml role"),
    )
    for value, source in candidates:
        if value is not None and str(value).strip():
            return _parse(str(value), source)
    return Role.STANDALONE
