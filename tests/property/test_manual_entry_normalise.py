"""Property tests for manual_entry.normalise_input.

Property 3: Normalisation trims and is idempotent.
"""
from hypothesis import given, settings, strategies as st

from jobnews.manual_entry import ManualJobInput, normalise_input

padding = st.text(alphabet=" \t\n\r\x0b\x0c\u00a0\u2003", max_size=6)
non_blank = st.text(max_size=30).filter(lambda s: s.strip() != "")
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
)


@st.composite
def padded_inputs(draw):
    return ManualJobInput(
        company=draw(padding) + draw(non_blank) + draw(padding),
        role_title=draw(padding) + draw(non_blank) + draw(padding),
        description=draw(non_blank),
        url=draw(padding) + draw(valid_url) + draw(padding),
        brand_color=draw(brand_color),
    )


@settings(max_examples=200)
@given(raw=padded_inputs())
def test_property_3_normalisation_trims_and_is_idempotent(raw):
    """**Validates: Requirements 2.5**"""
    result = normalise_input(raw)

    assert result.company == raw.company.strip()
    assert result.role_title == raw.role_title.strip()
    assert result.url == raw.url.strip()

    assert normalise_input(result) == result
