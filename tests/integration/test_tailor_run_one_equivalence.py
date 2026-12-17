"""Property test: TailorAgent.run_one and the batch run() agree for the same input."""
import asyncio
import json
import tempfile
from pathlib import Path
from unittest import mock

from hypothesis import HealthCheck, given, settings, strategies as st

import jobnews.agents.tailor as tailor_mod
import jobnews.renderer as renderer_mod
from jobnews.agents.tailor import TailorAgent
from jobnews.config import AppConfig, ModelsConfig
from jobnews.db import TrackerDB
from jobnews.llm_client import StubGeminiBrain
from jobnews.models import ScoutEvaluation

CV_MASTER_PATH = Path(__file__).resolve().parents[2] / "cv_master.json"
CV_MASTER = json.loads(CV_MASTER_PATH.read_text(encoding="utf-8"))
VETO_PHRASES = CV_MASTER["veto_phrases"]

MODES = ["ok", "veto_once", "veto_always", "none", "none_quota", "raises", "raises_quota"]


class _ScenarioBrain(StubGeminiBrain):
    """Deterministic brain whose behavior depends only on `mode` and `phrase`."""

    def __init__(self, config, mode: str, phrase: str):
        super().__init__(config)
        self.mode = mode
        self.phrase = phrase
        self.calls = 0
        self.quota_errors = 0

    def tailor_cv(self, cv_master, job_row, max_pages=2):
        self.calls += 1
        if self.mode == "none":
            return None
        if self.mode == "none_quota":
            self.quota_errors += 1
            return None
        if self.mode == "raises":
            raise RuntimeError("boom")
        if self.mode == "raises_quota":
            raise RuntimeError("429 RESOURCE_EXHAUSTED")
        out = super().tailor_cv(cv_master, job_row, max_pages=max_pages)
        bad = self.mode == "veto_always" or (self.mode == "veto_once" and self.calls == 1)
        if bad:
            out = out.model_copy(update={"cover_letter": out.cover_letter + f"\nCon {self.phrase}."})
        return out


_text = st.text(
    alphabet=st.characters(whitelist_categories=("Ll", "Lu", "Nd")), min_size=3, max_size=20
)


def _snapshot(db: TrackerDB, app_id: int, out_dir: Path) -> dict:
    row = db.get_by_id(app_id)
    keys = ("status", "notes", "tailor_json", "brand_color", "enrichment_state")
    snap = {k: row.get(k) for k in keys}
    for k in ("pdf_path", "html_path", "gaps_report_path"):
        val = row.get(k)
        snap[k] = Path(val).name if val else val
    snap["files"] = sorted(p.name for p in out_dir.iterdir())
    return snap


def _make_env(tmp: Path, name: str, company: str, role: str):
    out_dir = tmp / name / "out"
    out_dir.mkdir(parents=True)
    config = AppConfig(timezone="UTC", agents={}, models=ModelsConfig(fast="f", reasoning="r"))
    db = TrackerDB(tmp / name / "tracker.db")
    app_id = db.insert_scouted_job(
        company=company,
        role_title=role,
        url="https://example.com/job/1",
        source="test",
        raw_description="Lead engineering teams.",
        evaluation=ScoutEvaluation(
            score=85,
            detected_language="en",
            location_modality_details="Remote",
            job_key_extract="EM role",
            match_reasons=["a", "b", "c"],
            red_flags=[],
            decision="found",
        ),
    )
    return db, config, app_id, out_dir


# Feature: telegram-on-demand-documents, Property 5
# **Validates: Requirements 2.6, 10.2**
@settings(
    max_examples=100,
    deadline=None,
    suppress_health_check=[HealthCheck.too_slow, HealthCheck.function_scoped_fixture],
)
@given(
    mode=st.sampled_from(MODES),
    phrase=st.sampled_from(VETO_PHRASES),
    company=_text,
    role=_text,
)
def test_run_one_and_batch_run_agree(mode, phrase, company, role):
    with tempfile.TemporaryDirectory() as tmp_str:
        tmp = Path(tmp_str)
        snaps = {}
        results = {}
        calls = {}
        for name in ("batch", "single"):
            db, config, app_id, out_dir = _make_env(tmp, name, company, role)
            brain = _ScenarioBrain(config, mode, phrase)
            agent = TailorAgent(db, brain, CV_MASTER, config)
            with mock.patch.object(tailor_mod, "OUTPUT_DIR", out_dir), mock.patch.object(
                renderer_mod, "OUTPUT_DIR", out_dir
            ):
                if name == "batch":
                    drafted = asyncio.run(agent.run())
                    results[name] = (app_id in drafted)
                else:
                    res = asyncio.run(agent.run_one(app_id))
                    results[name] = res.success
            snaps[name] = _snapshot(db, app_id, out_dir)
            calls[name] = brain.calls

        assert results["batch"] == results["single"]
        assert calls["batch"] == calls["single"]
        assert snaps["batch"] == snaps["single"]
        assert results["single"] == (mode in ("ok", "veto_once"))
        assert snaps["single"]["status"] == ("drafted" if results["single"] else "needs_human")
