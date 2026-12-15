"""artifact_path resolves stored paths under OUTPUT_DIR (Requirements 3.2, 3.5)."""
from pathlib import Path

from jobnews import config


def test_absolute_mac_path_resolves_to_output_dir(monkeypatch, tmp_path):
    monkeypatch.setattr(config, "OUTPUT_DIR", tmp_path)
    got = config.artifact_path("/Users/fedebazan/repo/output_applications/shot_1.png")
    assert got == tmp_path / "shot_1.png"


def test_bare_name_and_traversal(monkeypatch, tmp_path):
    monkeypatch.setattr(config, "OUTPUT_DIR", tmp_path)
    assert config.artifact_path("cv.pdf") == tmp_path / "cv.pdf"
    assert config.artifact_path("../../etc/x.png") == tmp_path / "x.png"
