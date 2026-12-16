"""Property tests for the /agregar parse/format round trip.

Property 6: Telegram message round trip.

**Validates: Requirements 6.1, 6.4, 6.5**
"""
from hypothesis import given, settings, strategies as st

from jobnews.manual_entry import ManualJobInput, normalise_input
from jobnews.telegram_bot import format_agregar_message, parse_agregar_text

# No newlines or leading/trailing whitespace: the parser strips values and
# company/role are single-line.
_chars = "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789 .,-_/#áéíóúñ"
single_line = st.text(alphabet=_chars, min_size=1, max_size=30).filter(lambda s: s.strip() != "")

# Description lines may look like "key: value" pairs, including known keys.
key_value_line = st.builds(
    lambda k, v: f"{k}: {v}",
    st.sampled_from(["Empresa", "Rol", "URL", "Color", "Descripcion", "foo", "EMPRESA"]),
    st.text(alphabet=_chars, max_size=15),
)
desc_line = st.one_of(st.text(alphabet=_chars + ":", max_size=30), key_value_line)
description = (
    st.lists(desc_line, min_size=1, max_size=6)
    .map("\n".join)
    .filter(lambda s: s.strip() != "")
    .map(str.strip)
)

host = st.text(alphabet="abcdefghijklmnopqrstuvwxyz0123456789", min_size=1, max_size=12)
valid_url = st.one_of(
    st.just(""),
    st.builds(
        lambda scheme, h, p: f"{scheme}://{h}.com/{p}",
        st.sampled_from(["http", "https"]),
        host,
        st.text(alphabet="abcdefghijklmnopqrstuvwxyz0123456789/-_", max_size=15),
    ),
)
brand_color = st.one_of(st.just(""), st.from_regex(r"#[0-9a-fA-F]{6}", fullmatch=True))

inputs = st.builds(
    ManualJobInput,
    company=single_line,
    role_title=single_line,
    description=description,
    url=valid_url,
    brand_color=brand_color,
)

_SPELLINGS = {
    "Empresa": ["Empresa"],
    "Rol": ["Rol"],
    "URL": ["URL"],
    "Color": ["Color"],
    "Descripcion": ["Descripcion", "Descripción"],
}


@st.composite
def messages(draw):
    job = draw(inputs)
    lines = format_agregar_message(job).split("\n")
    desc_index = next(i for i, l in enumerate(lines) if l.startswith("Descripcion:"))
    out = []
    for i, line in enumerate(lines[: desc_index + 1]):
        key, rest = line.split(":", 1)
        spelled = draw(st.sampled_from(_SPELLINGS[key]))
        cased = draw(
            st.sampled_from(
                [spelled, spelled.lower(), spelled.upper()]
            )
        )
        out.append(f"{cased}:{rest}")
    out.extend(lines[desc_index + 1:])
    return job, "\n".join(out)


@settings(max_examples=200)
@given(data=messages())
def test_agregar_message_round_trip(data):
    job, message = data
    # The parser keeps the color as typed; normalise_input canonicalises it
    # (add_manual_job applies it right after parsing).
    assert normalise_input(parse_agregar_text(message)) == normalise_input(job)


@settings(max_examples=100)
@given(job=inputs)
def test_agregar_canonical_round_trip(job):
    parsed = parse_agregar_text(format_agregar_message(job))
    assert normalise_input(parsed) == normalise_input(job)
