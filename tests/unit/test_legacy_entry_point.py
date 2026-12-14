"""The legacy job_agents_phase2.py shim forwards to jobnews.cli."""

import subprocess
import sys
from pathlib import Path

SHIM = Path(__file__).resolve().parents[2] / "job_agents_phase2.py"


def test_shim_help_runs_from_foreign_cwd(tmp_path):
    result = subprocess.run(
        [sys.executable, str(SHIM), "--help"],
        cwd=tmp_path,
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert result.returncode == 0, result.stderr
    assert "--mode" in result.stdout
    assert "--dry-run" in result.stdout
