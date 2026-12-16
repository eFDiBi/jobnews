"""Property tests for duplicate handling in manual_entry.add_manual_job.

Property 4: Duplicates are detected and change nothing.

Variants share the Dedup Hash because TrackerDB.compute_hash lowercases
company, role and URL, strips the URL query string and trailing slashes.
"""
import sqlite3
import tempfile
from pathlib import Path

from hypothesis import given, settings, strategies as st

from jobnews.db import TrackerDB
from jobnews.manual_entry import ManualJobInput, add_manual_job

word = st.text(alphabet="abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789 ", min_size=1, max_size=20).filter(
    lambda s: s.strip() != ""
)
host = st.text(alphabet="abcdefghijklmnopqrstuvwxyz0123456789", min_size=1, max_size=12)
path = st.text(alphabet="abcdefghijklmnopqrstuvwxyz0123456789-_", max_size=10)
valid_url = st.one_of(
    st.just(""),
    st.builds(
        lambda scheme, h, p: f"{scheme}://{h}.com/{p}",
        st.sampled_from(["http", "https"]),
        host,
        path,
    ),
)
query = st.text(alphabet="abcdefghijklmnopqrstuvwxyz0123456789=&", max_size=15)
description = st.text(max_size=40).filter(lambda s: s.strip() != "")
padding = st.text(alphabet=" \t", max_size=3)


def _row_count(db_path, table):
    conn = sqlite3.connect(db_path)
    try:
        return conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
    finally:
        conn.close()


@st.composite
def original_and_variant(draw):
    company = draw(word)
    role = draw(word)
    url = draw(valid_url)
    desc = draw(description)

    var_url = url
    if url:
        var_url = draw(st.sampled_from([url, url.upper()]))
        var_url += draw(st.sampled_from(["", "/", "//"]))
        if draw(st.booleans()):
            var_url += "?" + draw(query)
    var_url = draw(padding) + var_url + draw(padding)

    original = ManualJobInput(company=company, role_title=role, description=desc, url=url)
    variant = ManualJobInput(
        company=draw(padding) + draw(st.sampled_from([company, company.upper(), company.lower(), company.swapcase()])) + draw(padding),
        role_title=draw(padding) + draw(st.sampled_from([role, role.upper(), role.lower(), role.swapcase()])) + draw(padding),
        description=draw(description),
        url=var_url,
    )
    return original, variant


@settings(max_examples=200, deadline=None)
@given(pair=original_and_variant())
def test_property_4_duplicates_are_detected_and_change_nothing(pair):
    """**Validates: Requirements 3.1, 3.2, 3.3**"""
    original, variant = pair
    with tempfile.TemporaryDirectory() as tmp:
        db_path = Path(tmp) / "tracker.db"
        db = TrackerDB(db_path)

        first = add_manual_job(db, original)
        assert first.created is True
        row_before = db.get_by_id(first.app_id)
        history_before = db.get_status_history(first.app_id) if hasattr(db, "get_status_history") else None
        apps_before = _row_count(db_path, "applications")
        hist_rows_before = _row_count(db_path, "status_history")

        # Exact resubmission and the same-hash variant are both duplicates.
        for candidate in (original, variant):
            result = add_manual_job(db, candidate)
            assert result.created is False
            assert result.app_id == first.app_id
            assert result.existing_status == row_before["status"] == "found"

            assert _row_count(db_path, "applications") == apps_before
            assert _row_count(db_path, "status_history") == hist_rows_before
            assert db.get_by_id(first.app_id) == row_before
            if history_before is not None:
                assert db.get_status_history(first.app_id) == history_before
