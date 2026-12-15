import asyncio
import gzip
import sqlite3
import subprocess
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from hypothesis import given, settings, strategies as st

from jobnews import backup, cli


def _dump(path: Path):
    conn = sqlite3.connect(path)
    try:
        tables = sorted(r[0] for r in conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'"))
        return {t: sorted(conn.execute(f"SELECT * FROM {t}").fetchall()) for t in tables}
    finally:
        conn.close()


NOW = datetime(2026, 1, 2, 3, 30, tzinfo=timezone.utc)


# Feature: cloud-hybrid-deployment, Property 9: Backup and restore round trip
# **Validates: Requirements 6.1, 6.4**
@settings(max_examples=100, deadline=None)
@given(rows=st.lists(st.tuples(st.text(max_size=20), st.integers(-2**62, 2**62), st.binary(max_size=20)), max_size=15))
def test_backup_restore_round_trip(tmp_path_factory, rows):
    tmp = tmp_path_factory.mktemp("rt")
    src = tmp / "a.db"
    conn = sqlite3.connect(src)
    conn.execute("CREATE TABLE t (a TEXT, b INTEGER, c BLOB)")
    conn.execute("CREATE TABLE u (x INTEGER)")
    conn.executemany("INSERT INTO t VALUES (?,?,?)", rows)
    conn.commit()
    conn.close()
    gz = backup.make_backup(src, tmp / "bk", NOW)
    dst = tmp / "new" / "b.db"
    backup.restore_backup(gz, dst)
    assert _dump(dst) == _dump(src)
    assert backup._integrity_ok(dst)


# Feature: cloud-hybrid-deployment, Property 10: Retention keeps exactly the newest backups
# **Validates: Requirements 6.3**
@settings(max_examples=100)
@given(
    offsets=st.lists(st.integers(0, 10_000), min_size=0, max_size=30, unique=True),
    keep=st.integers(1, 40),
)
def test_retention_keeps_newest(offsets, keep):
    base = datetime(2026, 1, 1, tzinfo=timezone.utc)
    names = [backup.backup_name(base + timedelta(minutes=o)) for o in offsets]
    doomed = backup.select_backups_to_delete(names, keep)
    remaining = [n for n in names if n not in doomed]
    assert sorted(remaining) == sorted(names)[len(names) - min(keep, len(names)):]
    assert len(remaining) == min(keep, len(names))


def test_unparsable_names_never_deleted():
    assert backup.select_backups_to_delete(["notes.txt"], 1) == []


def test_restore_bad_backup_leaves_db_untouched(tmp_path):
    db = tmp_path / "t.db"
    db.write_bytes(b"original")
    bad = tmp_path / "bad.db.gz"
    with gzip.open(bad, "wb") as f:
        f.write(b"this is not sqlite" * 50)
    with pytest.raises(backup.BackupError):
        backup.restore_backup(bad, db)
    assert db.read_bytes() == b"original"
    assert len(list(tmp_path.iterdir())) == 2  # no leftover temp file


class FakeRclone:
    def __init__(self, listing="", fail=False):
        self.calls, self.listing, self.fail = [], listing, fail

    def __call__(self, cmd, **kw):
        self.calls.append(cmd)
        rc = 1 if self.fail else 0
        return subprocess.CompletedProcess(cmd, rc, stdout=self.listing, stderr="boom")


def _make_db(path):
    conn = sqlite3.connect(path)
    conn.execute("CREATE TABLE t (a)")
    conn.execute("INSERT INTO t VALUES (1)")
    conn.commit()
    conn.close()


def test_run_backup_uploads_and_prunes_remote(tmp_path):
    db = tmp_path / "t.db"
    _make_db(db)
    old = [backup.backup_name(NOW - timedelta(days=d)) for d in (1, 2, 3)]
    runner = FakeRclone("\n".join([backup.backup_name(NOW), *old]) + "\n")  # remote lists the new upload too
    path = backup.run_backup(db, 2, dest_dir=tmp_path / "bk", remote="crypt", now=NOW, runner=runner)
    assert runner.calls[0] == ["rclone", "copyto", str(path), f"crypt:jobnews-backups/{path.name}"]
    deleted = [c[2] for c in runner.calls if c[1] == "deletefile"]
    assert deleted == [f"crypt:jobnews-backups/{old[1]}", f"crypt:jobnews-backups/{old[2]}"]


def test_run_backup_without_remote_fails_but_keeps_local(tmp_path, monkeypatch):
    monkeypatch.delenv(backup.REMOTE_ENV_VAR, raising=False)
    db = tmp_path / "t.db"
    _make_db(db)
    with pytest.raises(backup.BackupError):
        backup.run_backup(db, 2, dest_dir=tmp_path / "bk", now=NOW)
    assert len(list((tmp_path / "bk").iterdir())) == 1


def test_failed_job_logs_and_sends_telegram(tmp_path, caplog):
    db = tmp_path / "t.db"
    _make_db(db)
    sent = []

    async def send(text):
        sent.append(text)

    result = asyncio.run(backup.run_backup_job(
        db, 2, lambda: send, dest_dir=tmp_path / "bk", remote="crypt", runner=FakeRclone(fail=True)))
    assert result is None
    assert len(sent) == 1 and "BACKUP" in sent[0]
    assert "Backup failed" in caplog.text


def test_restore_refused_while_daemon_active(tmp_path):
    f = tmp_path / "x.db.gz"
    f.write_bytes(b"")
    active = lambda cmd, **kw: subprocess.CompletedProcess(cmd, 0)
    assert backup.run_restore_cli(f, tmp_path / "t.db", runner=active) == 1
    assert not (tmp_path / "t.db").exists()


def test_restore_cli_requires_file(tmp_path):
    assert backup.run_restore_cli(None, tmp_path / "t.db") == 2


def test_cli_restore_mode_restores_when_inactive(tmp_path, monkeypatch):
    db = tmp_path / "t.db"
    _make_db(db)
    gz = backup.make_backup(db, tmp_path / "bk", NOW)
    db.unlink()
    monkeypatch.setattr(cli.config_module, "DB_PATH", db)
    monkeypatch.setattr(backup, "daemon_is_active", lambda runner=None: False)
    args = cli.build_parser().parse_args(["--mode", "restore", "--file", str(gz)])
    assert asyncio.run(cli._dispatch(args)) == 0
    assert _dump(db) == {"t": [(1,)]}
