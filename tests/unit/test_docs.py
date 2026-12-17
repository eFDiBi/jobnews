"""Guide_Check: keeps the Markdown guides consistent with the code.

Checks (Requirements 12.1-12.6):
  * relative links and heading anchors resolve
  * backticked repo paths exist (or are in GENERATED_OR_VM_ONLY)
  * ``--mode`` values and flags in ``python -m jobnews`` commands are accepted by ``jobnews.cli``
  * ``/commands`` are registered with ``CommandHandler(`` in ``telegram_bot.py``
  * no real Gemini key or Telegram bot token
  * every variable in ``deploy/jobnews.env.example`` has a row in the Configuration_Guide

Each check is a pure function that returns a list of failure strings
``"<file>:<line>: <message>: <text>"``. The repo-level test collects all failures and
fails once. Guide files that do not exist yet are skipped.
"""

from __future__ import annotations

import re
from pathlib import Path

from jobnews.cli import MODES, build_parser

ROOT = Path(__file__).resolve().parents[2]

GUIDE_FILES = (
    "docs/README.md",
    "docs/GUIA_USUARIO.md",
    "docs/GUIA_DESARROLLADOR.md",
    "docs/GUIA_CONFIGURACION.md",
    "GUIA_PUESTA_EN_MARCHA.md",
    "GUIA_NUBE_HIBRIDA.md",
)
CONFIG_GUIDE = "docs/GUIA_CONFIGURACION.md"
ENV_EXAMPLE = "deploy/jobnews.env.example"
TELEGRAM_BOT = "src/jobnews/telegram_bot.py"

# Backticked names that are not expected to exist in a fresh clone: generated at runtime,
# secrets that are never committed, or present only on the VM. Add new entries with a comment.
GENERATED_OR_VM_ONLY = {
    "tracker.db",
    "token.json",
    "credentials.json",
    "daemon.log",
    "worker.lock",
    "jobnews.env",
    "playwright_profile",
    "output_applications",
    "backups",
    "restore.db.gz",
    "tracker.db.bak-v0",
    "job_agents_phase2.py.bak",
    "descripcion.txt",
    # Listed in .gitignore as a never-commit folder; it is not created in the repo.
    "deploy/secrets",
}
VM_OR_HOME_PREFIXES = ("/", "~", "$", "./", "../")

# BotFather commands and filesystem roots that look like Telegram commands.
NON_BOT_COMMANDS = {
    "newbot", "mybots", "revoke", "start",
    "opt", "var", "etc", "tmp", "usr", "home", "bin", "Users", "Library",
}

PATH_PREFIXES = ("src/", "tests/", "deploy/", "docs/", ".kiro/")
PATH_SUFFIXES = (".py", ".yaml", ".yml", ".md", ".sh", ".plist", ".toml", ".json", ".txt")

GEMINI_KEY_RE = re.compile(r"AIza[0-9A-Za-z_-]{35}")
TELEGRAM_TOKEN_RE = re.compile(r"(?<!\d)\d{8,10}:[A-Za-z0-9_-]{35}")

FENCE_RE = re.compile(r"^\s*(```|~~~)")
INLINE_CODE_RE = re.compile(r"`([^`\n]+)`")
LINK_RE = re.compile(r"(?<!!)\[[^\]]*\]\(([^)\s]+)(?:\s+\"[^\"]*\")?\)")
HEADING_RE = re.compile(r"^(#{1,6})\s+(.*?)\s*#*\s*$")


def fail(name: str, line: int, msg: str, text: str) -> str:
    return f"{name}:{line}: {msg}: {text}"


# ---------------------------------------------------------------------------
# Markdown helpers
# ---------------------------------------------------------------------------

def iter_lines(text: str):
    """Yield (line_number, line, in_fence) for each line. Fence delimiters count as in_fence."""
    in_fence = False
    for n, line in enumerate(text.splitlines(), start=1):
        if FENCE_RE.match(line):
            yield n, line, True
            in_fence = not in_fence
            continue
        yield n, line, in_fence


def slugify(heading: str) -> str:
    """GitHub-style heading slug (before duplicate suffixes)."""
    s = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", heading)  # links -> text
    s = s.strip().lower()
    s = re.sub(r"[^\w\- ]", "", s, flags=re.UNICODE)
    return s.replace(" ", "-")


def heading_slugs(text: str) -> set[str]:
    slugs: set[str] = set()
    seen: dict[str, int] = {}
    for _, line, in_fence in iter_lines(text):
        if in_fence:
            continue
        m = HEADING_RE.match(line)
        if not m:
            continue
        base = slugify(m.group(2))
        count = seen.get(base, 0)
        seen[base] = count + 1
        slugs.add(base if count == 0 else f"{base}-{count}")
    return slugs


def inline_code_spans(line: str) -> list[str]:
    return INLINE_CODE_RE.findall(line)


# ---------------------------------------------------------------------------
# 12.1 links
# ---------------------------------------------------------------------------

def check_links(name: str, text: str, root: Path = ROOT) -> list[str]:
    failures: list[str] = []
    base_dir = (root / name).parent
    own_slugs = heading_slugs(text)
    for n, line, in_fence in iter_lines(text):
        if in_fence:
            continue
        line_no_code = INLINE_CODE_RE.sub("", line)
        for target in LINK_RE.findall(line_no_code):
            if re.match(r"^[a-zA-Z][a-zA-Z0-9+.-]*:", target):  # http:, mailto:, ...
                continue
            path_part, _, anchor = target.partition("#")
            if not path_part:
                if anchor and anchor not in own_slugs:
                    failures.append(fail(name, n, "heading not found in this file", target))
                continue
            dest = (base_dir / path_part).resolve()
            if not dest.exists():
                failures.append(fail(name, n, "link target does not exist", target))
                continue
            if anchor and dest.is_file() and dest.suffix == ".md":
                slugs = heading_slugs(dest.read_text(encoding="utf-8"))
                if anchor not in slugs:
                    failures.append(fail(name, n, "heading not found in target", target))
    return failures


# ---------------------------------------------------------------------------
# 12.2 repo paths
# ---------------------------------------------------------------------------

_BASENAME_CACHE: dict[Path, set[str]] = {}
_SKIP_DIRS = {".git", ".venv", "node_modules", "__pycache__", ".hypothesis", ".pytest_cache"}


def _repo_names(root: Path) -> set[str]:
    if root not in _BASENAME_CACHE:
        names: set[str] = set()
        for p in root.rglob("*"):
            if _SKIP_DIRS.intersection(p.relative_to(root).parts):
                continue
            names.add(p.name)
        _BASENAME_CACHE[root] = names
    return _BASENAME_CACHE[root]


def _looks_like_repo_path(token: str) -> bool:
    if any(c in token for c in " <>*${}()=|,;:\"'"):
        return False
    if token.startswith(VM_OR_HOME_PREFIXES) or token.startswith("-"):
        return False
    if token.startswith(PATH_PREFIXES):
        return True
    return token.endswith(PATH_SUFFIXES)


def check_paths(name: str, text: str, root: Path = ROOT) -> list[str]:
    failures: list[str] = []
    for n, line, in_fence in iter_lines(text):
        if in_fence:
            continue
        for token in inline_code_spans(line):
            token = token.strip()
            if not _looks_like_repo_path(token):
                continue
            clean = token.rstrip("/")
            if clean in GENERATED_OR_VM_ONLY or Path(clean).name in GENERATED_OR_VM_ONLY:
                continue
            if (root / clean).exists():
                continue
            if "/" not in clean and clean in _repo_names(root):
                continue
            failures.append(fail(name, n, "repo path does not exist", token))
    return failures


# ---------------------------------------------------------------------------
# 12.3 CLI modes and flags
# ---------------------------------------------------------------------------

def cli_options() -> set[str]:
    opts: set[str] = set()
    for action in build_parser()._actions:
        opts.update(o for o in action.option_strings if o.startswith("--"))
    return opts


INVOCATION_RE = re.compile(r"(?:python3?\s+-m\s+jobnews|python3?\s+\S*job_agents_phase2\.py|jobnews)\b(.*)")


def _command_strings(text: str):
    """Yield (line_number, command) for jobnews invocations in fenced blocks and inline code."""
    pending: tuple[int, str] | None = None
    for n, line, in_fence in iter_lines(text):
        if in_fence and not FENCE_RE.match(line):
            stripped = line.rstrip()
            if pending is not None:
                start, acc = pending
                acc += " " + stripped.strip()
            else:
                start, acc = n, stripped
            if stripped.endswith("\\"):
                pending = (start, acc[:-1])
                continue
            pending = None
            yield start, acc
        elif not in_fence:
            for span in inline_code_spans(line):
                yield n, span


def check_cli(name: str, text: str) -> list[str]:
    failures: list[str] = []
    valid = cli_options() | {"-h"}
    for n, cmd in _command_strings(text):
        if not re.search(r"python3?\s+-m\s+jobnews\b|job_agents_phase2\.py", cmd):
            continue
        m = INVOCATION_RE.search(cmd)
        if not m:
            continue
        args = re.split(r"&&|\|\||[|;]", m.group(1))[0]
        tokens = args.split()
        for i, tok in enumerate(tokens):
            if not tok.startswith("--"):
                continue
            flag, _, value = tok.partition("=")
            if flag not in valid:
                failures.append(fail(name, n, "unknown CLI flag", tok))
                continue
            if flag == "--mode":
                if not value and i + 1 < len(tokens):
                    value = tokens[i + 1]
                value = value.strip("\"'")
                if value and not value.startswith(("<", "-", "$")) and value not in MODES:
                    failures.append(fail(name, n, "unknown --mode value", value))
    return failures


# ---------------------------------------------------------------------------
# 12.4 Telegram commands
# ---------------------------------------------------------------------------

def registered_commands(root: Path = ROOT) -> set[str]:
    src = (root / TELEGRAM_BOT).read_text(encoding="utf-8")
    return set(re.findall(r"CommandHandler\(\s*[\"']([A-Za-z0-9_]+)[\"']", src))


def check_telegram(name: str, text: str, root: Path = ROOT) -> list[str]:
    failures: list[str] = []
    known = registered_commands(root) | NON_BOT_COMMANDS
    for n, line, in_fence in iter_lines(text):
        if in_fence:
            continue
        for span in inline_code_spans(line):
            m = re.match(r"^/([A-Za-z_][A-Za-z0-9_]*)(?:\s.*)?$", span.strip())
            if m and m.group(1) not in known:
                failures.append(fail(name, n, "Telegram command not registered", span))
    return failures


# ---------------------------------------------------------------------------
# 12.5 secrets
# ---------------------------------------------------------------------------

def check_secrets(name: str, text: str) -> list[str]:
    failures: list[str] = []
    for n, line in enumerate(text.splitlines(), start=1):
        for rx, what in ((GEMINI_KEY_RE, "Gemini key"), (TELEGRAM_TOKEN_RE, "Telegram bot token")):
            for m in rx.finditer(line):
                failures.append(fail(name, n, f"possible real {what}", m.group(0)[:8] + "..."))
    return failures


# ---------------------------------------------------------------------------
# 12.6 env example coverage
# ---------------------------------------------------------------------------

def env_variables(env_text: str) -> list[str]:
    return re.findall(r"^([A-Z][A-Z0-9_]*)=", env_text, flags=re.MULTILINE)


def check_env_coverage(name: str, config_text: str, env_text: str) -> list[str]:
    rows = [ln for ln in config_text.splitlines() if ln.lstrip().startswith("|")]
    failures: list[str] = []
    for var in env_variables(env_text):
        pattern = re.compile(rf"(?<![A-Za-z0-9_]){re.escape(var)}(?![A-Za-z0-9_])")
        if not any(pattern.search(r) for r in rows):
            failures.append(fail(name, 1, "no table row for variable in env example", var))
    return failures


# ---------------------------------------------------------------------------
# Aggregate
# ---------------------------------------------------------------------------

def check_guide(name: str, text: str, root: Path = ROOT) -> list[str]:
    return (
        check_links(name, text, root)
        + check_paths(name, text, root)
        + check_cli(name, text)
        + check_telegram(name, text, root)
        + check_secrets(name, text)
    )


def run_repo_checks(root: Path = ROOT) -> list[str]:
    failures: list[str] = []
    for rel in GUIDE_FILES:
        path = root / rel
        if not path.exists():
            continue  # guide not written yet
        failures += check_guide(rel, path.read_text(encoding="utf-8"), root)
    config_path = root / CONFIG_GUIDE
    if config_path.exists():
        env_text = (root / ENV_EXAMPLE).read_text(encoding="utf-8")
        failures += check_env_coverage(CONFIG_GUIDE, config_path.read_text(encoding="utf-8"), env_text)
    return failures


def test_guides_are_consistent_with_the_repo():
    failures = run_repo_checks()
    assert not failures, "Guide_Check failures:\n" + "\n".join(failures)


# ---------------------------------------------------------------------------
# Checker unit tests with fixture strings (Requirements 12.1-12.6)
# ---------------------------------------------------------------------------

FAKE_GEMINI_KEY = "AIza" + "A" * 35
FAKE_TELEGRAM_TOKEN = "123456789:" + "a" * 35

GOOD_GUIDE = """# Guía

## Sección uno

Ver [la sección](#sección-uno) y [el README](README.md).
Archivo `src/jobnews/cli.py`, comando `/status`, y `tracker.db`.

```bash
python -m jobnews --mode once
```
"""


def _guide_root(tmp_path: Path) -> Path:
    (tmp_path / "docs").mkdir()
    (tmp_path / "docs" / "README.md").write_text("# Readme\n", encoding="utf-8")
    return tmp_path


def test_passing_fixture_has_no_failures():
    # Uses the real repo root; links point at a guide that already exists.
    assert check_links("docs/X.md", "# A\n\n[a](#a)\n[r](GUIA_USUARIO.md)\n", ROOT) == []
    assert check_paths("docs/X.md", "`src/jobnews/cli.py`, `tracker.db`", ROOT) == []
    assert check_cli("docs/X.md", "```\npython -m jobnews --mode once\n```") == []
    assert check_telegram("docs/X.md", "`/status`") == []
    assert check_secrets("docs/X.md", "GEMINI_API_KEY=tu_clave_aqui") == []
    assert check_env_coverage("c.md", "| `FOO` | x |\n", "FOO=1\n") == []


def test_passing_guide_in_tmp_root(tmp_path):
    root = _guide_root(tmp_path)
    (root / "src/jobnews").mkdir(parents=True)
    (root / "src/jobnews/cli.py").write_text("", encoding="utf-8")
    (root / "src/jobnews/telegram_bot.py").write_text('CommandHandler("status", f)', encoding="utf-8")
    assert check_guide("docs/GUIA.md", GOOD_GUIDE, root) == []


def test_broken_link_and_anchor_fail(tmp_path):
    root = _guide_root(tmp_path)
    out = check_links("docs/GUIA.md", "[x](missing.md)\n", root)
    assert len(out) == 1 and "link target does not exist" in out[0] and "missing.md" in out[0]
    out = check_links("docs/GUIA.md", "# A\n[x](#nope)\n", root)
    assert len(out) == 1 and "heading not found" in out[0]
    out = check_links("docs/GUIA.md", "[x](README.md#nope)\n", root)
    assert len(out) == 1 and "heading not found in target" in out[0]


def test_unknown_path_fails(tmp_path):
    out = check_paths("docs/GUIA.md", "Ver `src/jobnews/does_not_exist.py`.\n", tmp_path)
    assert len(out) == 1 and "repo path does not exist" in out[0]
    assert "does_not_exist.py" in out[0] and out[0].startswith("docs/GUIA.md:1:")


def test_unknown_flag_and_mode_fail():
    out = check_cli("g.md", "```bash\npython -m jobnews --bogus-flag\n```\n")
    assert len(out) == 1 and "unknown CLI flag" in out[0] and "--bogus-flag" in out[0]
    out = check_cli("g.md", "```bash\npython -m jobnews --mode nonsense\n```\n")
    assert len(out) == 1 and "unknown --mode value" in out[0]


def test_unknown_telegram_command_fails():
    out = check_telegram("g.md", "Usa `/comandoinexistente` para algo.\n")
    assert len(out) == 1 and "Telegram command not registered" in out[0]


def test_fake_secrets_fail():
    out = check_secrets("g.md", f"clave: {FAKE_GEMINI_KEY}\ntoken: {FAKE_TELEGRAM_TOKEN}\n")
    assert len(out) == 2
    assert "Gemini key" in out[0] and "Telegram bot token" in out[1]
    assert FAKE_GEMINI_KEY not in out[0]  # the secret is truncated in the report


def test_missing_env_row_fails():
    out = check_env_coverage("c.md", "| `FOO` | x |\n", "FOO=1\nBAR_BAZ=2\n")
    assert len(out) == 1 and "BAR_BAZ" in out[0]
    # A mention outside a table row does not count.
    out = check_env_coverage("c.md", "BAR_BAZ is described here\n", "BAR_BAZ=2\n")
    assert len(out) == 1


# ---------------------------------------------------------------------------
# On-demand documents: /reintentar, cooldown and log messages (Requirements 12.1-12.3)
# ---------------------------------------------------------------------------
USER_GUIDE = "docs/GUIA_USUARIO.md"
LOG_MESSAGES = (
    "Solicitud de documentos #",
    "Documentos #42: decisión no_encontrada",
    "Documentos #42: decisión enviar_existentes",
    "Documentos #42: decisión generación_no_disponible",
    "Documentos #42: decisión estado_no_permitido",
    "Documentos #42: decisión en_progreso",
    "Documentos #42: decisión cooldown",
    "Documentos #42: decisión iniciar_generación",
    "Documentos #42: generación exitosa",
    "Documentos #42: generación fallida",
    "Documentos #42: documento enviado",
)


def test_guides_document_reintentar_cooldown_and_logs():
    user = (ROOT / USER_GUIDE).read_text(encoding="utf-8")
    config = (ROOT / CONFIG_GUIDE).read_text(encoding="utf-8")
    assert "/reintentar" in user
    assert "generation_cooldown_seconds" in user and "generation_cooldown_seconds" in config
    assert "600" in user and "600" in config
    for message in LOG_MESSAGES:
        assert message in user, f"{USER_GUIDE} does not mention log message {message!r}"


def test_documented_request_log_matches_telegram_bot():
    user = (ROOT / USER_GUIDE).read_text(encoding="utf-8")
    bot = (ROOT / TELEGRAM_BOT).read_text(encoding="utf-8")
    assert "Solicitud de documentos #%s (origen: %s, chat: %s, estado: %s)" in bot
    assert "Solicitud de documentos #42 (origen: viewdocs, chat: " in user
    assert "estado: " in user
    for source in ("viewdocs", "reintentar"):
        assert f'source="{source}"' in bot and source in user


def test_documented_default_cooldown_matches_code():
    from jobnews.config import AppConfig

    default = AppConfig.model_fields["generation_cooldown_seconds"].default
    assert default == 600
    config = (ROOT / CONFIG_GUIDE).read_text(encoding="utf-8")
    row = next(line for line in config.splitlines() if line.startswith("| `generation_cooldown_seconds`"))
    assert f"`{default}`" in row
