"""Rendering must recreate OUTPUT_DIR when it is missing (e.g. after a data reset on the VM)."""
import json
from pathlib import Path

from jobnews import renderer
from jobnews.agents import tailor as tailor_mod
from jobnews.config import load_config
from jobnews.llm_client import StubGeminiBrain

CV_MASTER_PATH = Path(__file__).resolve().parents[2] / "cv_master.json"


def _tailored():
    brain = StubGeminiBrain(load_config())
    cv = json.loads(CV_MASTER_PATH.read_text(encoding="utf-8"))
    job = {"id": 1, "company": "Acme", "role_title": "Engineer", "description": "x"}
    return cv, brain.tailor_cv(cv, job)


def test_render_creates_missing_output_dir(tmp_path, monkeypatch):
    out = tmp_path / "missing" / "output_applications"
    monkeypatch.setattr(renderer, "OUTPUT_DIR", out)
    cv, tailored = _tailored()
    html_path, _pdf = renderer.render_executive_cv_pdf(1, "Acme", cv, tailored)
    assert html_path.parent == out and html_path.exists()


def test_gaps_report_creates_missing_output_dir(tmp_path, monkeypatch):
    out = tmp_path / "missing" / "output_applications"
    monkeypatch.setattr(tailor_mod, "OUTPUT_DIR", out)
    _cv, tailored = _tailored()
    report = tailor_mod.save_gaps_and_cover_report(1, "Acme", "Engineer", tailored)
    assert report.parent == out and report.exists()
