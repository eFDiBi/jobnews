"""Property tests for manual_entry.add_manual_job on an empty DB.

Property 1: Created application has the manual shape.

**Validates: Requirements 1.1, 1.2, 1.3, 1.4, 1.5, 1.6, 1.7**
"""
import sqlite3
import tempfile
from pathlib import Path

from hypothesis import given, settings, strategies as st

from jobnews.db import TrackerDB
from jobnews.manual_entry import ManualJobInput, add_manual_job
from jobnews.security import _normalize_hex_color

_text = st.text(alphabet=st.characters(blacklist_categories=("Cs",)), max_size=30)
padding = st.text(alphabet=" \t\n\r", max_size=4)
non_blank = _text.filter(lambda s: s.strip() != "")
host = st.text(alphabet="abcdefghijklmnopqrstuvwxyz0123456789", min_size=1, max_size=12)
path = st.text(alphabet="abcdefghijklmnopqrstuvwxyz0123456789/-_", max_size=15)
valid_url = st.one_of(
    st.just(""),
    st.builds(
        lambda scheme, h, p: f"{scheme}://{h}.com/{p}",
        st.sampled_from(["http", "https"]),
        host,
        path,
    ),
)
brand_color = st.one_of(
    st.just(""),
    st.from_regex(r"#[0-9a-fA-F]{6}", fullmatch=True),
    st.from_regex(r"#[0-9a-fA-F]{3}", fullmatch=True),
)


@st.composite
def valid_inputs(draw):
    return ManualJobInput(
        company=draw(padding) + draw(non_blank) + draw(padding),
        role_title=draw(padding) + draw(non_blank) + draw(padding),
        description=draw(non_blank),
        url=draw(padding) + draw(valid_url) + draw(padding),
        brand_color=draw(brand_color),
    )


@settings(max_examples=100, deadline=None)
@given(raw=valid_inputs())
def test_property_1_created_application_has_manual_shape(raw):
    """**Validates: Requirements 1.1, 1.2, 1.3, 1.4, 1.5, 1.6, 1.7**"""
    with tempfile.TemporaryDirectory() as tmp:
        db_path = Path(tmp) / "tracker.db"
        db = TrackerDB(db_path)

        result = add_manual_job(db, raw)

        assert result.created is True
        assert isinstance(result.app_id, int)
        assert result.existing_status is None

        row = db.get_by_id(result.app_id)
        assert row is not None
        assert row["status"] == "found"
        assert row["source"] == "manual"
        assert row["enrichment_state"] is None
        assert row["company"] == raw.company.strip()
        assert row["role_title"] == raw.role_title.strip()
        assert row["url"] == raw.url.strip()
        assert row["raw_description"] == raw.description
        if raw.brand_color:
            assert row["brand_color"] == _normalize_hex_color(raw.brand_color, fallback="")
        else:
            assert not row["brand_color"]

        conn = sqlite3.connect(db_path)
        try:
            history = conn.execute(
                "SELECT from_status, to_status FROM status_history WHERE app_id = ?",
                (result.app_id,),
            ).fetchall()
            total = conn.execute("SELECT COUNT(*) FROM applications").fetchone()[0]
        finally:
            conn.close()
        assert total == 1
        assert history == [("", "found")]
