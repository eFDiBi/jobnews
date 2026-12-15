import importlib
import types

import pytest
from hypothesis import given, settings, strategies as st

from jobnews import cli, config
from jobnews.models import ConfigurationError
from jobnews.roles import Role, resolve_role

ROLES = [r.value for r in Role]
opt_role = st.one_of(st.none(), st.sampled_from(ROLES))


@settings(max_examples=100)
@given(flag=opt_role, env=opt_role, cfg=opt_role)
def test_resolve_role_precedence(flag, env, cfg):
    env_map = {} if env is None else {"JOBNEWS_ROLE": env}
    expected = flag or env or cfg or "standalone"
    assert resolve_role(flag, env_map, cfg) is Role(expected)


def test_resolve_role_blank_values_are_unset():
    assert resolve_role("", {"JOBNEWS_ROLE": "  "}, None) is Role.STANDALONE


def test_resolve_role_invalid_raises():
    with pytest.raises(ConfigurationError):
        resolve_role("bogus", {}, None)


def test_parser_accepts_new_modes_and_role():
    p = cli.build_parser()
    for mode in ("worker", "backup", "restore"):
        assert p.parse_args(["--mode", mode, "--role", "worker"]).mode == mode
    assert p.parse_args([]).role is None


def test_setup_telegram_never_built_for_worker(monkeypatch):
    def boom(*a, **k):
        raise AssertionError("TelegramControlPlane must not be built")

    monkeypatch.setattr(cli.telegram_bot, "TelegramControlPlane", boom)
    app = types.SimpleNamespace(dry_run=False, role=Role.WORKER)
    env = {"TELEGRAM_BOT_TOKEN": "t", "TELEGRAM_CHAT_ID": "1"}
    assert cli.setup_telegram(app, None, environ=env) is None


def test_env_dir_overrides(monkeypatch, tmp_path):
    monkeypatch.setenv("JOBNEWS_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("JOBNEWS_SECRETS_DIR", str(tmp_path / "sec"))
    try:
        mod = importlib.reload(config)
        assert mod.DB_PATH == tmp_path / "data" / "tracker.db"
        assert mod.OUTPUT_DIR == tmp_path / "data" / "output_applications"
        assert mod.GOOGLE_TOKEN_PATH == tmp_path / "sec" / "token.json"
        assert mod.GOOGLE_CREDS_PATH == tmp_path / "sec" / "credentials.json"
    finally:
        monkeypatch.undo()
        importlib.reload(config)
    assert config.DB_PATH == config.BASE_DIR / "tracker.db"
    assert config.GOOGLE_TOKEN_PATH == config.BASE_DIR / "token.json"
