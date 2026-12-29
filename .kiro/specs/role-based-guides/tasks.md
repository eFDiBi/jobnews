# Implementation Plan: Role-Based Guides

## Overview

Write three Spanish guides under `docs/`, an index, and pointer stubs for the two Legacy_Guides. Add `tests/unit/test_docs.py` (Python, pytest) to keep the guides consistent with the CLI, the Telegram bot and `deploy/jobnews.env.example`. No application code changes.

## Tasks

- [x] 1. Build the content inventory
  - Read `GUIA_PUESTA_EN_MARCHA.md` and `GUIA_NUBE_HIBRIDA.md` in full, and list each procedure with the guide section that will receive it (User, Developer or Configuration)
  - Read defaults for the `config.yaml` keys in `src/jobnews/config.py` and the variables in `deploy/jobnews.env.example`
  - Keep the list in the task notes as the checklist for Requirement 11
  - _Requirements: 11.1, 11.4_

- [x] 2. Add the Guide_Check test
  - [x] 2.1 Create `tests/unit/test_docs.py` with the check helpers
    - Implement link and heading-slug resolution, backticked repo-path check with the `GENERATED_OR_VM_ONLY` allowlist, CLI mode and flag check using `jobnews.cli`, Telegram command check against `CommandHandler(` registrations, secret-pattern check, and env-example coverage check
    - Collect all failures with file, line and text, then fail once
    - Skip the repo-level check for guide files that do not exist yet
    - _Requirements: 12.1, 12.2, 12.3, 12.4, 12.5, 12.6_
  - [x] 2.2 Write unit tests for the checker with fixture strings
    - One passing fixture, and one failing fixture each for a broken link, an unknown path, an unknown flag, an unknown command, a fake secret and a missing env row
    - _Requirements: 12.1, 12.2, 12.3, 12.4, 12.5, 12.6_

- [x] 3. Write the Configuration_Guide
  - [x] 3.1 Create `docs/GUIA_CONFIGURACION.md` with the accounts table and the keys table
    - Include all 13 rows required by Requirement 2.1, each with purpose, how to obtain, Local storage, Hybrid VM storage, Hybrid Mac storage and Secret flag
    - Add one heading per row with step-by-step obtain instructions so other guides can link to it
    - Include Telegram bot, `TELEGRAM_CHAT_ID`, Gemini key, Google Cloud project and `credentials.json` procedures from the Legacy_Guides
    - _Requirements: 2.1, 2.2, 2.3, 2.7_
  - [x] 3.2 Add the `config.yaml` section and the never-commit file list
    - Document each editable key with meaning and default
    - List the ignored files from `.gitignore`
    - _Requirements: 2.4, 2.5_
  - [x] 3.3 Add the secret rotation section
    - One procedure each for `TELEGRAM_BOT_TOKEN`, `GEMINI_API_KEY` and `SYNC_TOKEN`, with a Local variant and a Hybrid variant
    - _Requirements: 2.6_

- [x] 4. Write the User_Guide
  - [x] 4.1 Create `docs/GUIA_USUARIO.md` with the scenario table, prerequisites and conventions
    - Scenario table linking to Local and Hybrid sections
    - Prerequisites with check commands (macOS, Python 3.12+, Git, Homebrew)
    - Add the `Dónde:` line convention and `[Mac]`/`[VM]` labels
    - Link each Secret mention to the Configuration_Guide
    - _Requirements: 1.3, 1.4, 1.5, 1.6, 1.7, 2.8, 3.1_
  - [x] 4.2 Write the Local installation section
    - Clone, venv, `pip install -e .`, `playwright install chromium`, WeasyPrint fix
    - Credentials in order: Telegram bot, chat id, Gemini key, `credentials.json`, each with a verification step
    - Environment variables per session and persistent, with expected output at the end
    - _Requirements: 3.2, 3.3, 3.4, 3.7_
  - [x] 4.3 Write the Hybrid installation section
    - Mac preparation, VM creation with billing alert, installer, Tailscale, `jobnews.env`, migration, Worker launch agent
    - Open the section with a table of which steps run on Mac and which on VM, and label each step
    - End with the verification checks (Telegram message, `curl` to the Sync API, restart test)
    - _Requirements: 3.5, 3.6, 3.7_
  - [x] 4.4 Write the first-run and update sections
    - First run: dry run, real run, LinkedIn login, daemon; what each writes; Gmail alerts; editing `cv_master.json` and `config.yaml`; Hybrid first run order
    - Update Local and Hybrid (VM with `deploy/update_cloud.sh`, Mac Worker), files not modified, `/opt/jobnews` note, failure and rollback
    - _Requirements: 4.1, 4.2, 4.3, 4.4, 4.5, 5.1, 5.2, 5.3, 5.4, 5.5_
  - [x] 4.5 Write the "de la alerta a la entrevista" section
    - State table from the design, step-by-step flow, `/agregar` and `--mode add`, Telegram commands and buttons table, Mac-off behavior in Hybrid, health checks
    - _Requirements: 6.1, 6.2, 6.3, 6.4, 6.5, 6.6_
  - [x] 4.6 Write maintenance and troubleshooting sections
    - Backups and restore with `rclone crypt`, return to Local, free limits and costs, troubleshooting table with exact error texts
    - _Requirements: 5.6, 11.1_

- [x] 5. Write the Developer_Guide
  - [x] 5.1 Create `docs/GUIA_DESARROLLADOR.md` with the situation table, first-time setup and repo map
    - Situation table (first time, modify, add; local, VM)
    - Clone, venv, `pip install -e ".[dev]"`, `python -m pytest tests -q`, `--simulate --dry-run`; which Secrets are needed
    - Repo layout table, warning about real data in the repo root, coverage command and the 80 percent threshold
    - _Requirements: 1.3, 1.4, 1.5, 7.1, 7.2, 7.3, 7.4, 7.5_
  - [x] 5.2 Write the modify and add feature procedures
    - Checklist for modifying; checklist for adding (spec, module, tests, wiring, docs)
    - Separate checklists for a new CLI mode, a Telegram command, a `config.yaml` key and a state or transition in `TRANSITION_GRAPH`
    - Docs-in-same-commit rule, commit and push steps, no secrets staged
    - _Requirements: 8.1, 8.2, 8.3, 8.4, 8.5, 8.6_
  - [x] 5.3 Write the local testing section
    - `--dry-run`, `--simulate`, both, and `JOBNEWS_DATA_DIR`, with what each protects
    - Test bot setup, running one file, one test and property tests, local daemon and `daemon.log`, restore from `backups/`
    - _Requirements: 9.1, 9.2, 9.3, 9.4, 9.5_
  - [x] 5.4 Write the VM testing, pre-merge and troubleshooting sections
    - Branch deploy flow with `deploy/update_cloud.sh`, test VM or test bot and `SYNC_TOKEN` recommendation, Worker `--dry-run`, Sync API `curl`, rollback to `main`, the three VM code locations, `journalctl` and restart or stop
    - Pre-merge checklist and troubleshooting table
    - _Requirements: 10.1, 10.2, 10.3, 10.4, 10.5, 10.6, 10.7_

- [x] 6. Add the index and replace the Legacy_Guides
  - [x] 6.1 Create `docs/README.md` and link it from `README.md`
    - Reader table, Local versus Hybrid table with cost and accounts, scenario coverage of each section
    - _Requirements: 1.1, 1.2, 11.3_
  - [x] 6.2 Reduce `GUIA_PUESTA_EN_MARCHA.md` and `GUIA_NUBE_HIBRIDA.md` to pointers
    - Title, notice, and a table mapping old section names to new sections
    - Run only after every item in the task 1 inventory is present in the new guides
    - _Requirements: 11.1, 11.2_

- [x] 7. Checkpoint: run the Guide_Check and the full test suite
  - Run `python -m pytest tests -q`, fix every guide or checker failure, and confirm all tests pass
  - Ask the user if questions arise.

- [x]* 8. Walkthroughs
  - [x]* 8.1 Follow the User_Guide Local installation and first run on a clean macOS user account, and fix unclear steps
    - _Requirements: 3.2, 3.7, 5.1_
  - [x]* 8.2 Follow the Developer_Guide first-time setup in a fresh clone, and fix unclear steps
    - _Requirements: 7.1_
  - [x]* 8.3 Run the Hybrid install, the branch deploy and the rollback on a real VM, and fix unclear steps
    - _Requirements: 3.5, 10.1, 10.5_

- [x] 9. Final checkpoint
  - Run `python -m pytest tests -q` and confirm all tests pass
  - Ask the user if questions arise.

## Notes

- Tasks marked with `*` are optional manual walkthroughs.
- Task 6.2 must run last among the writing tasks, because it removes content from the Legacy_Guides.
- Guides use placeholder values only. Never paste real keys or tokens.

## Task Dependency Graph

```json
{
"waves": [
  { "id": 0, "tasks": ["1"] },
  { "id": 1, "tasks": ["2.1", "3.1", "4.1", "5.1"] },
  { "id": 2, "tasks": ["2.2", "3.2", "4.2", "5.2"] },
  { "id": 3, "tasks": ["3.3", "4.3", "5.3"] },
  { "id": 4, "tasks": ["4.4", "5.4"] },
  { "id": 5, "tasks": ["4.5"] },
  { "id": 6, "tasks": ["4.6"] },
  { "id": 7, "tasks": ["6.1", "6.2"] },
  { "id": 8, "tasks": ["7"] },
  { "id": 9, "tasks": ["8.1", "8.2", "8.3"] },
  { "id": 10, "tasks": ["9"] }
]
}
```
