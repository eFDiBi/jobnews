"""CLI `--mode regenerate`."""
import asyncio
from types import SimpleNamespace

from jobnews import cli
from jobnews.telegram_bot import MAX_FEEDBACK_CHARS


class _Tailor:
    def __init__(self, success=True):
        self.success = success
        self.calls = []

    async def run_one(self, app_id, regenerate=False, feedback=""):
        self.calls.append((app_id, regenerate, feedback))
        return SimpleNamespace(success=self.success, failure_kind="quota", failure_reason="sin cuota")


def run(argv, tailor=None):
    args = cli.build_parser().parse_args(["--mode", "regenerate", *argv])
    app = SimpleNamespace(agents={"tailor": tailor} if tailor else {})
    return asyncio.run(cli.run_regenerate_mode(app, args))


def test_regenerate_calls_tailor_with_feedback(capsys):
    tailor = _Tailor()
    assert run(["--id", "7", "--feedback", " más liderazgo "], tailor) == 0
    assert tailor.calls == [(7, True, "más liderazgo")]
    assert "Application 7 regenerated." in capsys.readouterr().out


def test_regenerate_requires_id(capsys):
    tailor = _Tailor()
    assert run([], tailor) == 1
    assert tailor.calls == []
    assert "--id is required" in capsys.readouterr().err


def test_regenerate_rejects_long_feedback():
    tailor = _Tailor()
    assert run(["--id", "7", "--feedback", "x" * (MAX_FEEDBACK_CHARS + 1)], tailor) == 1
    assert tailor.calls == []


def test_regenerate_reports_failure(capsys):
    assert run(["--id", "7"], _Tailor(success=False)) == 1
    assert "quota" in capsys.readouterr().err


def test_regenerate_without_tailor_agent():
    assert run(["--id", "7"]) == 1
