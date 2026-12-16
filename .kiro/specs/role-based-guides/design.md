# Design Document

## Overview

This feature adds role-based Spanish documentation under `docs/` and replaces the two Legacy_Guides with short pointers. It changes no application code. The only code added is one test file, `tests/unit/test_docs.py` (the Guide_Check), which keeps the Guides consistent with the CLI, the Telegram bot and `deploy/jobnews.env.example`.

Key decisions:

| Decision | Choice | Reason |
|---|---|---|
| Split by role, not by topic | Developer_Guide and User_Guide, each with a Local and a Hybrid section | The reader picks one guide and one scenario, and never reads steps for another role |
| One reference for keys, tokens and accounts | Configuration_Guide | Each Secret is explained once. Role guides link to its row instead of repeating the text |
| Scenario labels on every step | `[Mac]` and `[VM]` prefixes in Hybrid sections | The most common mistake in the Legacy_Guides is running a step on the wrong machine |
| Legacy_Guides become pointers | Short notice plus links | One source of truth. Old links in chats or notes still lead somewhere |
| No property-based tests | Example-based doc checks | The behavior is documentation content. No input space needs generated cases |
| No code changes to `deploy/` scripts | Document current behavior | `update_cloud.sh` already supports the branch-testing flow below |

## Architecture

```mermaid
flowchart TD
    R[README.md] --> I[docs/README.md<br/>Guide_Index]
    I --> U[docs/GUIA_USUARIO.md]
    I --> D[docs/GUIA_DESARROLLADOR.md]
    I --> C[docs/GUIA_CONFIGURACION.md]
    U -->|keys, tokens, accounts| C
    D -->|keys, tokens, accounts| C
    D -->|user-visible behavior| U
    L1[GUIA_PUESTA_EN_MARCHA.md<br/>pointer] --> I
    L2[GUIA_NUBE_HIBRIDA.md<br/>pointer] --> I
    T[tests/unit/test_docs.py] -.checks.-> U
    T -.checks.-> D
    T -.checks.-> C
    T -.reads.-> CLI[src/jobnews/cli.py]
    T -.reads.-> TG[src/jobnews/telegram_bot.py]
    T -.reads.-> ENV[deploy/jobnews.env.example]
```

Cross-references go in one direction only: role guides link to the Configuration_Guide, and the Developer_Guide links to the User_Guide for behavior. The User_Guide never links to the Developer_Guide. This keeps a user from landing in developer content.

## Components and Interfaces

### Guide_Index (`docs/README.md`)

* A table with one row per reader: "Quiero usar el sistema" → User_Guide, "Quiero modificar el código" → Developer_Guide, "Necesito saber de dónde sale una clave o token" → Configuration_Guide.
* A second table, "Local o Híbrido": Local means everything runs on the Mac; Hybrid means a free VM runs the agents and the Mac runs only the Worker. It states the cost, extra accounts needed and when to choose each.

### Common conventions (all guides)

* Every procedure is an ordered list. One action per step. Expected output follows the command in a text block.
* Each command block is preceded by a line `Dónde:` giving the machine, directory and environment, for example `Dónde: [Mac] raíz del repo, venv activo`.
* Secrets appear only as placeholders (`AIza...`, `123456789:AAA...`, `<SYNC_TOKEN>`), each followed by a link to its Configuration_Guide row.
* Admonitions use a blockquote starting with `**Atención:**`.
* Hybrid steps start with `[Mac]` or `[VM]`.

### Configuration_Guide (`docs/GUIA_CONFIGURACION.md`)

Sections:

1. Cuentas necesarias: table (account, purpose, Local, Hybrid, link to sign-up page).
2. Claves, tokens y archivos: the main table. Columns: name, purpose, how to obtain, Local storage, Hybrid on VM, Hybrid on Mac, Secret (yes/no). One heading per row below the table with the step-by-step obtain procedure, so that links can target a specific value (for example `#gemini_api_key`).
3. `config.yaml`: the keys a reader edits (`timezone`, `agents.*.days`, `agents.*.times`, `agents.scout.min_score`, `agents.scout.gmail_alerts_query`, `agents.scout.rss_feeds`, `agents.tailor.max_daily_drafts`, `models`, `sync_url`, `backup_keep`, `enrichment_interval_minutes`, `enrichment_timeout_hours`, `apply_interval_minutes`, `cost_ceiling_usd`), each with meaning and default. Defaults are read from `src/jobnews/config.py` when the guide is written.
4. Archivos que nunca se commitean: list taken from `.gitignore`.
5. Rotación de secretos: one procedure per Secret, with a Local variant and a Hybrid variant.

### User_Guide (`docs/GUIA_USUARIO.md`)

```text
0. Elegí tu escenario (Local / Híbrido)         table with links
1. Antes de empezar: requisitos y cuentas       check commands
2. Instalación
   2.1 Local
   2.2 Híbrido  (Mac prep, VM, Tailscale, migrate, worker launch agent)
3. Primera ejecución
   3.1 Local
   3.2 Híbrido
4. Actualización
   4.1 Local
   4.2 Híbrido (VM y Mac)
5. Cómo usarlo: de la alerta a la entrevista
   5.1 Mapa de estados (table)
   5.2 Paso a paso (alerta → Scout → /revisar → Apply → /postular → Inbox → /entrevistas)
   5.3 Agregar una oferta a mano
   5.4 Comandos y botones de Telegram
   5.5 Qué pasa si la Mac está apagada (Híbrido)
6. Mantenimiento: backups, restaurar, volver a Local (Híbrido)
7. Problemas frecuentes (table: síntoma, causa, solución)
```

State table (section 5.1), derived from `TRANSITION_GRAPH` in `db.py`:

| State | Who moves it | User action | Telegram |
|---|---|---|---|
| `found` | Scout (or user, manual add) | none | none |
| `drafted` | Tailor | `/revisar`, then Approve or Discard | draft card |
| `approved` | user | none, Apply takes over | none |
| `ready_to_submit` | Apply | check the screenshot, `/postular`, then "OK Final" or "Revisar Manual" | pre-submit card |
| `needs_human` | Apply or user | apply by hand, `/manual` | manual card |
| `applied` | user | none | none |
| `replied` | Inbox | none | alert |
| `interview` | Inbox | none | alert |
| `prep_ready` | Prep | `/entrevistas` | dossier |

Section 5.5 depends on the facts in the hybrid flow: enrichment and Apply need the Mac, a `pending` enrichment older than `enrichment_timeout_hours` is processed anyway, and `/status` warns after 48 hours without a Worker sync with `approved` applications waiting.

### Developer_Guide (`docs/GUIA_DESARROLLADOR.md`)

```text
0. Elegí tu situación                           table: primera vez / modificar / agregar; local / VM
1. Primera vez: de clone a tests en verde
2. Mapa del repo (table) y del flujo de estados
3. Modificar una funcionalidad existente (checklist)
4. Agregar una funcionalidad nueva (checklist)
   4.1 Nuevo modo de CLI
   4.2 Nuevo comando de Telegram
   4.3 Nueva clave de config.yaml
   4.4 Nuevo estado o transición
5. Probar en local
6. Probar en la VM (rama de feature)
7. Antes de hacer merge (checklist: tests, docs, sin secretos)
8. Problemas frecuentes
```

Section 6, remote branch test, as the guide describes it. The commands match `deploy/update_cloud.sh`, which runs `git pull --ff-only` on the branch checked out in the clone, then copies `src/` to `/opt/jobnews` and restarts the service:

1. `[Mac]` `git push -u origin mi-rama`.
2. `[VM]` `cd ~/jobnews && git fetch && git checkout mi-rama`.
3. `[VM]` `sudo deploy/update_cloud.sh`.
4. `[VM]` `journalctl -u jobnews-daemon -f` and check Telegram.
5. `[Mac]` test the Worker with `--dry-run` and the Sync API with `curl`.
6. Return: `[VM]` `git checkout main && sudo deploy/update_cloud.sh`.

The guide marks the first run of this flow as something the author must verify on a real VM before publishing (task 8.3), because this design has not run it.

### Legacy_Guides

Each of `GUIA_PUESTA_EN_MARCHA.md` and `GUIA_NUBE_HIBRIDA.md` is reduced to a title, a notice that the content moved, and a table mapping its old section names to the new sections. Anchors that other documents use stay valid through that table.

### Guide_Check (`tests/unit/test_docs.py`)

Plain pytest, no new dependencies. Reads the Markdown files with `pathlib` and `re`.

| Check | Method |
|---|---|
| Relative links resolve | Regex for `](path#anchor)`; assert file exists and heading slug exists in target |
| Backticked repo paths exist | Regex for backticked tokens that start with `src/`, `tests/`, `deploy/`, `docs/`, `.kiro/`, or end in `.py`, `.yaml`, `.md`, `.sh`, `.plist`; skip an allowlist (`GENERATED_OR_VM_ONLY`: `tracker.db`, `token.json`, `credentials.json`, `daemon.log`, `/opt/...`, `/var/...`, `/etc/...`, `~/...`) |
| CLI modes and flags exist | Build the parser from `jobnews.cli`, collect `--` options and `--mode` choices, compare with those found in fenced `bash` blocks that invoke `python -m jobnews` |
| Telegram commands exist | Parse `CommandHandler("name"` from `telegram_bot.py`, compare with `/name` tokens in guides, excluding an allowlist of BotFather commands (`/newbot`, `/mybots`, `/revoke`, `/start`) |
| No real secrets | Regex `AIza[0-9A-Za-z_-]{35}` and `\d{8,10}:[A-Za-z0-9_-]{35}`; placeholders end in `...` and do not match |
| Env example coverage | Parse variable names from `deploy/jobnews.env.example`, assert each appears as a row in the Configuration_Guide table |

## Data Models

There is no runtime data model. The documents use these structures:

* Heading anchors: GitHub slug rules (lowercase, spaces to hyphens, punctuation removed). The Guide_Check computes slugs with the same rules.
* `GENERATED_OR_VM_ONLY`: a Python set in `test_docs.py`.
* Config reference table row: `name | para qué sirve | cómo obtenerlo | Local | Híbrido VM | Híbrido Mac | secreto`.

## Error Handling

* The Guide_Check reports each failure with file, line and the offending text, and collects all failures before it fails, so a reader fixes them in one pass.
* An unknown path in a guide fails the check. The author either fixes the path or adds it to `GENERATED_OR_VM_ONLY` with a comment.
* The documents themselves handle reader errors with a troubleshooting table in each role guide. Each row maps the exact error text from the log or terminal to a cause and a fix. Rows carry over from Part 10 of `GUIA_NUBE_HIBRIDA.md` and from the first-run notes in `GUIA_PUESTA_EN_MARCHA.md`.
* Destructive steps (`--reset-db`, restore, delete VM) are preceded by a backup step and an **Atención** note.

## Testing Strategy

Property-based testing does not fit: the output is documentation, and the checks run over a fixed set of files, not a generated input space. The strategy uses:

* **Example-based unit tests** for the Guide_Check itself, with small fixture strings: a valid doc passes, and a doc with a broken link, an unknown flag, an unknown command, or a fake secret fails. This verifies that each check can fail.
* **Repo-level check**: the Guide_Check run over the real `docs/` files and the two pointers, as part of `python -m pytest tests -q`.
* **Manual walkthrough** (not automated, recorded in the task list): one person follows the User_Guide Local installation on a clean macOS user account, and the Developer_Guide first-time setup in a fresh clone. The Hybrid sections are verified on a real VM where available. Findings update the guides.

Requirement coverage:

| Requirement | Verified by |
|---|---|
| 1 (structure, navigation) | Guide_Check link check; manual review |
| 2 (configuration reference) | Env example coverage check; manual review |
| 3, 4, 5, 6 (user guide) | Link, path, flag and command checks; Local walkthrough |
| 7, 8, 9, 10 (developer guide) | Link, path and flag checks; fresh-clone walkthrough; VM walkthrough |
| 11 (legacy replacement) | Link check on pointers; manual comparison against the content inventory in task 1 |
| 12 (accuracy checks) | Unit tests for the Guide_Check |
