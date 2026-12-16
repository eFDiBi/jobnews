"""Property tests for manual_entry.add_manual_job rejecting invalid input.

Property 2: Invalid input is rejected and leaves the DB unchanged.

**Validates: Requirements 2.1, 2.2, 2.3, 2.4**
"""
import re
import tempfile
from pathlib import Path

import pytest
from hypothesis import HealthCheck, given, settings, strategies as st

from jobnews.db import TrackerDB
from jobnews.manual_entry import ManualEntryError, ManualJobInput, add_manual_job

blank = st.text(alphabet=" \t\n\r\x0b\x0c\u00a0\u2003", max_size=8)
non_blank = st.text(max_size=30).filter(lambda s: s.strip() != "")
host = st.text(alphabet="abcdefghijklmnopqrstuvwxyz0123456789", min_size=1, max_size=12)
valid_url = st.one_of(
    st.just(""),
    st.builds(
        lambda scheme, h: f"{scheme}://{h}.com/x",
        st.sampled_from(["http", "https"]),
        host,
    ),
)
valid_color = st.one_of(
    st.just(""),
    st.from_regex(r"#[0-9a-fA-F]{6}", fullmatch=True),
    st.from_regex(r"#[0-9a-fA-F]{3}", fullmatch=True),
)

_URL_OK = re.compile(r"https?://[^/\s?#]+", re.IGNORECASE)
invalid_url = st.one_of(
    st.builds(
        lambda scheme, h: f"{scheme}://{h}.com",
        st.sampled_from(["ftp", "file", "ws", "mailto", "javascript"]),
        host,
    ),
    st.builds(lambda h: f"{h}.com/path", host),
    st.sampled_from(["http://", "https://", "http:///path", "//example.com"]),
    st.text(max_size=30).filter(
        lambda s: s.strip() != "" and not _URL_OK.match(s.strip())
    ),
)
_COLOR_OK = re.compile(r"#[0-9a-fA-F]{3}|#[0-9a-fA-F]{6}")
invalid_color = st.one_of(
    st.sampled_from(["red", "#12", "#12345", "#1234567", "#GGGGGG", "112233", "#11223G"]),
    st.text(max_size=12).filter(
        lambda s: s.strip() != "" and not _COLOR_OK.fullmatch(s.strip())
    ),
)


@st.composite
def invalid_inputs(draw):
    """Return (input, offending_field) with exactly one invalid field."""
    field = draw(st.sampled_from(["company", "role_title", "description", "url", "brand_color"]))
    values = {
        "company": draw(non_blank),
        "role_title": draw(non_blank),
        "description": draw(non_blank),
        "url": draw(valid_url),
        "brand_color": draw(valid_color),
    }
    if field in ("company", "role_title", "description"):
        values[field] = draw(blank)
    elif field == "url":
        values[field] = draw(blank.flatmap(lambda p: invalid_url.map(lambda u: p + u + p)))
    else:
        values[field] = draw(invalid_color)
    return ManualJobInput(**values), field


def _snapshot(db):
    with db._connect() as conn:
        apps = [tuple(r) for r in conn.execute("SELECT * FROM applications ORDER BY id")]
        hist = [tuple(r) for r in conn.execute("SELECT * FROM status_history ORDER BY id")]
    return apps, hist


@settings(max_examples=200, suppress_health_check=[HealthCheck.too_slow])
@given(case=invalid_inputs(), seeded=st.booleans())
def test_property_2_invalid_input_rejected_and_db_unchanged(case, seeded):
    raw, field = case
    with tempfile.TemporaryDirectory() as tmp:
        db = TrackerDB(Path(tmp) / "tracker.db")
        if seeded:
            add_manual_job(db, ManualJobInput("Seed", "Role", "desc", "https://seed.com/1"))
        before = _snapshot(db)

        with pytest.raises(ManualEntryError) as exc:
            add_manual_job(db, raw)

        assert exc.value.field == field
        assert _snapshot(db) == before
