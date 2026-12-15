"""Secret redaction, secret file permissions and Google token handling (Requirements 4.1-4.7)."""
import logging
import os

import pytest
from hypothesis import given, settings, strategies as st

from jobnews import google_workspace as gw
from jobnews.db import TrackerDB
from jobnews.security import SecretRedactingFilter, check_secret_perms, redact_secrets

_SECRET = st.text(
    alphabet=st.characters(min_codepoint=33, max_codepoint=126), min_size=4, max_size=40
)
_TG_TOKEN = st.builds(
    lambda a, b: f"{a}:{b}",
    st.integers(min_value=10**7, max_value=10**10).map(str),
    st.text(alphabet="ABCDEFGabcdefg0123456789_-", min_size=30, max_size=40),
)


# Feature: cloud-hybrid-deployment, Property 6: Secrets never appear in log or notification text
# **Validates: Requirements 4.2**
@settings(max_examples=100)
@given(
    gemini=_SECRET, sync=_SECRET, token=_TG_TOKEN,
    prefix=st.text(max_size=20), suffix=st.text(max_size=20),
)
def test_redaction_removes_secrets_and_token_shapes(gemini, sync, token, prefix, suffix):
    env = {"GEMINI_API_KEY": gemini, "SYNC_TOKEN": sync, "TELEGRAM_BOT_TOKEN": token}
    text = f"{prefix}{gemini}|{token}|{sync}{suffix}"
    out = SecretRedactingFilter(environ=env).redact(text)
    for secret in (gemini, sync, token):
        assert secret not in out


def test_filter_redacts_message_args_and_traceback():
    env = {"GEMINI_API_KEY": "sekret-value"}
    try:
        raise ValueError("boom sekret-value")
    except ValueError:
        import sys
        exc_info = sys.exc_info()
    rec = logging.LogRecord("x", logging.ERROR, __file__, 1, "key=%s", ("sekret-value",), exc_info)
    assert SecretRedactingFilter(environ=env).filter(rec)
    rendered = logging.Formatter("%(message)s").format(rec)
    assert "sekret-value" not in rendered
    assert "boom ***" in rendered


def test_redact_reads_environment_at_call_time(monkeypatch):
    monkeypatch.setenv("SYNC_TOKEN", "abc12345")
    assert redact_secrets("t=abc12345") == "t=***"


def test_configure_logging_attaches_filter(monkeypatch):
    from jobnews.logging_setup import configure_logging

    configure_logging("demo", file_logging=False)
    try:
        handlers = logging.getLogger().handlers
        assert handlers and all(
            any(isinstance(f, SecretRedactingFilter) for f in h.filters) for h in handlers
        )
    finally:
        for h in list(logging.getLogger().handlers):
            logging.getLogger().removeHandler(h)


def test_check_secret_perms(tmp_path, caplog):
    f = tmp_path / "token.json"
    f.write_text("{}")
    os.chmod(f, 0o600)
    assert check_secret_perms(f)
    os.chmod(f, 0o400)
    assert check_secret_perms(f)
    os.chmod(f, 0o644)
    with caplog.at_level(logging.ERROR):
        assert not check_secret_perms(f)
    assert "0600" in caplog.text
    assert check_secret_perms(tmp_path / "missing.json")


# ------------------------------------------------------------- Google auth
class FakeCreds:
    def __init__(self, refresh_error=None):
        self.valid = False
        self.expired = True
        self.refresh_token = "r"
        self.refresh_error = refresh_error
        self.refreshes = 0

    def refresh(self, request):
        self.refreshes += 1
        if self.refresh_error:
            raise self.refresh_error
        self.valid, self.expired = True, False

    def to_json(self):
        return '{"token": "fresh"}'


@pytest.fixture
def bridge_env(tmp_path, monkeypatch):
    token = tmp_path / "token.json"
    token.write_text("{}")
    creds_file = tmp_path / "credentials.json"
    creds_file.write_text("{}")
    monkeypatch.setattr(gw, "GOOGLE_TOKEN_PATH", token)
    monkeypatch.setattr(gw, "GOOGLE_CREDS_PATH", creds_file)
    monkeypatch.setattr(gw, "GOOGLE_WORKSPACE_AVAILABLE", True)
    monkeypatch.setattr(gw, "Request", lambda: None, raising=False)
    monkeypatch.setattr(gw, "build", lambda *a, **k: object(), raising=False)
    holder = {}
    monkeypatch.setattr(
        gw, "Credentials",
        type("C", (), {"from_authorized_user_file": staticmethod(lambda *a, **k: holder["creds"])}),
        raising=False,
    )
    return token, holder, TrackerDB(tmp_path / "t.db")


def test_expired_token_is_refreshed_and_persisted(bridge_env):
    token, holder, db = bridge_env
    holder["creds"] = FakeCreds()
    gw.GoogleWorkspaceBridge("UTC", state=db)
    assert token.read_text() == '{"token": "fresh"}'
    assert token.stat().st_mode & 0o777 == 0o600
    assert db.get_state("google_auth_invalid") is None


def test_refresh_error_alerts_once_and_pauses_until_token_changes(bridge_env):
    token, holder, db = bridge_env
    holder["creds"] = FakeCreds(gw.RefreshError("revoked"))
    alerts = []
    b = gw.GoogleWorkspaceBridge("UTC", state=db, alert=alerts.append)
    assert db.get_state("google_auth_invalid") == str(token.stat().st_mtime_ns)
    assert len(alerts) == 1 and "token.json" in alerts[0]

    # Same token.json: no new attempts, no new message, Gmail/Calendar skipped.
    assert b.fetch_gmail_messages_by_query("q") == []
    b2 = gw.GoogleWorkspaceBridge("UTC", state=db, alert=alerts.append)
    assert holder["creds"].refreshes == 1 and len(alerts) == 1
    assert b2.gmail_service is None

    # Replacing token.json resumes work.
    holder["creds"] = FakeCreds()
    os.utime(token, ns=(1, token.stat().st_mtime_ns + 10**9))
    assert b._ensure_ready() is True
    assert b.gmail_service is not None


def test_non_interactive_without_token_marks_invalid(bridge_env):
    token, holder, db = bridge_env
    holder["creds"] = None
    alerts = []
    b = gw.GoogleWorkspaceBridge("UTC", state=db, alert=alerts.append, interactive=False)
    assert b.gmail_service is None and len(alerts) == 1
