"""Daemon schedule parity tests (task 16.9)."""
import asyncio
import logging
from types import SimpleNamespace

from jobnews import cli
from jobnews.config import AgentSchedule, AppConfig, ModelsConfig

DAYS = ["mon", "tue", "wed", "thu", "fri"]


def _config(extra_agents=None, **top):
    agents = {
        "scout": AgentSchedule(days=DAYS, times=["08:00"]),
        "tailor": AgentSchedule(days=DAYS, times=["08:30"]),
        "inbox": AgentSchedule(days=DAYS, times=["11:00", "17:30"]),
        "status": AgentSchedule(days=DAYS, times=["18:00"]),
    }
    agents.update(extra_agents or {})
    return AppConfig(
        timezone="America/Argentina/Buenos_Aires",
        agents=agents,
        models=ModelsConfig(fast="f", reasoning="r"),
        **top,
    )


class FakeAgent:
    def __init__(self, name, calls, delay=0.0, result=1):
        self.name, self.calls, self.delay, self.result = name, calls, delay, result
        self.active = 0
        self.max_active = 0

    async def run_safe(self):
        self.active += 1
        self.max_active = max(self.max_active, self.active)
        self.calls.append(self.name)
        await asyncio.sleep(self.delay)
        self.active -= 1
        return self.result


def _app(config, calls=None, **kw):
    calls = [] if calls is None else calls
    agents = {n: FakeAgent(n, calls, **kw) for n in cli.AGENT_ORDER}
    return SimpleNamespace(config=config, agents=agents), calls


def _jobs(scheduler):
    return {j.id: j for j in scheduler.get_jobs()}


def test_jobs_registered_without_standalone_tailor_or_prep():
    app, _ = _app(_config())
    jobs = _jobs(cli.build_scheduler(app))
    assert set(jobs) == {
        "scout@08:00", "inbox@11:00", "inbox@17:30", "status@18:00", "apply@interval",
    }


def test_apply_interval_default_and_custom():
    jobs = _jobs(cli.build_scheduler(_app(_config())[0]))
    assert jobs["apply@interval"].trigger.interval.total_seconds() == 15 * 60
    custom = _config(
        {"apply": AgentSchedule(days=DAYS, times=[], apply_interval_minutes=5)}
    )
    jobs = _jobs(cli.build_scheduler(_app(custom)[0]))
    assert jobs["apply@interval"].trigger.interval.total_seconds() == 5 * 60
    top = _config(apply_interval_minutes=7)
    jobs = _jobs(cli.build_scheduler(_app(top)[0]))
    assert jobs["apply@interval"].trigger.interval.total_seconds() == 7 * 60


def test_apply_disabled_not_scheduled():
    cfg = _config({"apply": AgentSchedule(enabled=False, days=DAYS, times=[])})
    assert "apply@interval" not in _jobs(cli.build_scheduler(_app(cfg)[0]))


def test_max_instances_and_coalesce():
    for job in cli.build_scheduler(_app(_config())[0]).get_jobs():
        assert job.max_instances == 1 and job.coalesce is True


def test_tailor_chained_after_scout_and_prep_after_inbox():
    app, calls = _app(_config())
    jobs = _jobs(cli.build_scheduler(app))
    asyncio.run(jobs["scout@08:00"].func())
    assert calls == ["scout", "tailor"]
    calls.clear()
    asyncio.run(jobs["inbox@11:00"].func())
    assert calls == ["inbox", "prep"]
    calls.clear()
    asyncio.run(jobs["status@18:00"].func())
    assert calls == ["status"]


def test_chained_child_skipped_when_parent_fails():
    app, calls = _app(_config())
    app.agents["scout"].result = None  # run_safe returns None on failure
    asyncio.run(_jobs(cli.build_scheduler(app))["scout@08:00"].func())
    assert calls == ["scout"]


def test_tailor_own_times_ignored_is_logged(caplog):
    with caplog.at_level(logging.INFO, logger=cli.logger.name):
        cli.build_scheduler(_app(_config())[0])
    assert any("tailor" in r.getMessage() and "ignored" in r.getMessage()
               and "scout" in r.getMessage() for r in caplog.records)


def test_lock_prevents_overlap_of_same_agent():
    app, calls = _app(_config(), delay=0.05)
    jobs = _jobs(cli.build_scheduler(app))

    async def go():
        await asyncio.gather(
            jobs["apply@interval"].func(), jobs["apply@interval"].func()
        )

    asyncio.run(go())
    assert app.agents["apply"].max_active == 1
    assert calls.count("apply") == 2


def test_lock_shared_between_chained_and_standalone_paths():
    app, _ = _app(_config(), delay=0.05)
    jobs = _jobs(cli.build_scheduler(app))

    async def go():
        await asyncio.gather(jobs["scout@08:00"].func(), jobs["scout@08:00"].func())

    asyncio.run(go())
    assert app.agents["scout"].max_active == 1
    assert app.agents["tailor"].max_active == 1


def test_log_schedule_lists_chained_and_apply_with_next_run(caplog):
    async def go():
        sched = cli.build_scheduler(_app(_config())[0])
        sched.start()
        try:
            with caplog.at_level(logging.INFO, logger=cli.logger.name):
                cli.log_schedule(_config(), cli.logger, sched)
        finally:
            sched.shutdown(wait=False)

    asyncio.run(go())
    text = [r.getMessage() for r in caplog.records if r.name == cli.logger.name and " scheduled: " in r.getMessage()]
    assert [t.split()[1] for t in text] == ["scout", "tailor", "apply", "inbox", "prep", "status"]
    by = {t.split()[1]: t for t in text}
    assert "tailor scheduled: after scout" in by["tailor"]
    assert "prep scheduled: after inbox" in by["prep"]
    assert "every 15 minutes" in by["apply"]
    assert all("next_run=" in t for t in text)
