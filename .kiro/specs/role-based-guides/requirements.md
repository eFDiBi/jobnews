# Requirements Document

## Introduction

jobnews has two Spanish guides, `GUIA_PUESTA_EN_MARCHA.md` and `GUIA_NUBE_HIBRIDA.md`. Both mix user and developer content, so a reader must work out which parts apply to them. This feature replaces them with guides organized by reader role: a Developer guide, a User guide and one shared Configuration guide. Each role guide covers two scenarios: Local (everything on the Mac) and Hybrid (agents on a VM, Worker on the Mac).

All guides are written in Spanish, in step-by-step form. They name every key, token and account, say where each value is obtained, and say where it is stored.

## Glossary

- **Guides**: the set of Markdown documents under `docs/` described in this spec.
- **Developer_Guide**: `docs/GUIA_DESARROLLADOR.md`, for people who change the code.
- **User_Guide**: `docs/GUIA_USUARIO.md`, for people who run the system to find and apply to jobs.
- **Configuration_Guide**: `docs/GUIA_CONFIGURACION.md`, the single reference for every key, token, account, file and environment variable.
- **Guide_Index**: `docs/README.md`, the page that tells each reader which guide to open.
- **Legacy_Guides**: `GUIA_PUESTA_EN_MARCHA.md` and `GUIA_NUBE_HIBRIDA.md` in the repo root.
- **Local_Scenario**: all agents, the Telegram bot and the browser run on the user's Mac (role `standalone`).
- **Hybrid_Scenario**: agents, Telegram bot, Sync API and backups run on a VM (role `cloud`), and enrichment, Apply and LinkedIn login run on the Mac (role `worker`).
- **VM**: the Linux virtual machine used in the Hybrid_Scenario.
- **Pipeline**: the application states from `found` to `interview` (found, drafted, approved, ready_to_submit, applied, replied, interview, prep_ready) plus `needs_human`.
- **Secret**: any value that grants access: `GEMINI_API_KEY`, `TELEGRAM_BOT_TOKEN`, `SYNC_TOKEN`, `credentials.json`, `token.json` and `rclone` crypt passwords.
- **Guide_Check**: the automated test in `tests/unit/test_docs.py` that validates the Guides.

## Requirements

### Requirement 1: Guide structure and navigation

**User Story:** As a reader, I want to know immediately which guide is mine, so that I do not read steps that do not apply to me.

#### Acceptance Criteria

1. THE Guide_Index SHALL list the Developer_Guide, the User_Guide and the Configuration_Guide, each with a one-sentence description of who should read it.
2. THE Guide_Index SHALL state which scenario (Local_Scenario or Hybrid_Scenario) each section of each guide covers.
3. THE Developer_Guide and THE User_Guide SHALL each start with a table that links to the Local_Scenario section and the Hybrid_Scenario section.
4. THE Guides SHALL number every procedure as an ordered list of single actions.
5. WHEN a step requires a command, THE Guides SHALL state the directory and the environment (venv active, or VM shell) in which to run it.
6. WHEN a Guide refers to another section, THE Guide SHALL link to that section with one relative link and state in one sentence why the reader needs it.
7. THE Guides SHALL be written in Spanish.

### Requirement 2: Configuration reference

**User Story:** As a reader, I want one place that explains every key, token and account, so that I never guess where a value comes from or where it goes.

#### Acceptance Criteria

1. THE Configuration_Guide SHALL contain a table with one row for each of `GEMINI_API_KEY`, `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID`, `SYNC_TOKEN`, `SYNC_BIND`, `sync_url`, `JOBNEWS_ROLE`, `JOBNEWS_DATA_DIR`, `JOBNEWS_SECRETS_DIR`, `JOBNEWS_ENV_FILE`, `JOBNEWS_BACKUP_REMOTE`, `credentials.json` and `token.json`.
2. THE Configuration_Guide SHALL state, for each row, what the value is for, where to obtain it, where to store it in the Local_Scenario, where to store it on the VM and on the Mac in the Hybrid_Scenario, and whether it is a Secret.
3. THE Configuration_Guide SHALL list each account the system needs (Google account, Google Cloud project, Telegram, Gemini AI Studio, LinkedIn, VM provider, Tailscale, Google Drive) with its purpose and whether it is required in the Local_Scenario, the Hybrid_Scenario or both.
4. THE Configuration_Guide SHALL describe `config.yaml` keys that a reader is expected to edit, with their meaning and default.
5. THE Configuration_Guide SHALL list the files that must never be committed, and state that `.gitignore` excludes them.
6. THE Configuration_Guide SHALL describe how to rotate `TELEGRAM_BOT_TOKEN`, `GEMINI_API_KEY` and `SYNC_TOKEN`, separately for the Local_Scenario and the Hybrid_Scenario.
7. THE Guides SHALL use only placeholder values for Secrets.
8. WHEN a Guide mentions a Secret, THE Guide SHALL link to its row in the Configuration_Guide.

### Requirement 3: User guide, installation

**User Story:** As a user, I want to install the system step by step, so that it runs on my Mac without prior technical knowledge.

#### Acceptance Criteria

1. THE User_Guide SHALL list prerequisites (macOS, Python 3.12 or newer, Git, Homebrew) with a command to check each one.
2. THE User_Guide SHALL describe the Local_Scenario installation: clone the repo, create the venv, install the package, install Chromium for Playwright and resolve the WeasyPrint library error on macOS.
3. THE User_Guide SHALL describe how to create the Telegram bot, obtain `TELEGRAM_CHAT_ID`, obtain `GEMINI_API_KEY` and generate `credentials.json`, in that order, with a verification step after each.
4. THE User_Guide SHALL describe how to set the environment variables for a terminal session and how to make them persistent.
5. WHERE the reader chooses the Hybrid_Scenario, THE User_Guide SHALL describe the Hybrid_Scenario installation: prepare the Mac, create the VM, install the daemon on the VM, install Tailscale, migrate data, and install the Worker launch agent.
6. THE User_Guide SHALL state at the start of the Hybrid_Scenario installation which steps run on the Mac and which on the VM, and SHALL label every step with `[Mac]` or `[VM]`.
7. THE User_Guide SHALL include a verification step at the end of each installation scenario with the expected output.

### Requirement 4: User guide, updating

**User Story:** As a user, I want to update to a new version without losing my data, so that I can get fixes safely.

#### Acceptance Criteria

1. THE User_Guide SHALL describe a Local_Scenario update: stop the daemon, back up `tracker.db`, pull the new code, reinstall the package, start the daemon and verify with `/status`.
2. THE User_Guide SHALL describe a Hybrid_Scenario update on the VM with `deploy/update_cloud.sh` and on the Mac for the Worker.
3. THE User_Guide SHALL list which files an update does not modify (`config.yaml`, `cv_master.json`, `tracker.db`, secrets).
4. THE User_Guide SHALL explain that the service on the VM runs the code in `/opt/jobnews` and does not change on a plain `git pull`.
5. IF an update fails, THEN THE User_Guide SHALL describe how to read the logs and how to return to the previous version.

### Requirement 5: User guide, first run

**User Story:** As a user, I want a safe first run, so that I know the system works before it acts on my accounts.

#### Acceptance Criteria

1. THE User_Guide SHALL describe the first run in this order: dry run, real run that authorizes Google, LinkedIn login, daemon start.
2. THE User_Guide SHALL state for each first-run command what it writes and what it does not write.
3. THE User_Guide SHALL describe how to create alerts in Gmail so that Scout receives job offers.
4. THE User_Guide SHALL describe how to edit `cv_master.json` and `config.yaml` before the first real run.
5. WHERE the reader chooses the Hybrid_Scenario, THE User_Guide SHALL describe the first run as: start the VM service, check the "Cloud daemon started" message in Telegram, run the Worker with `--dry-run`, then load the launch agent.
6. IF a first-run step fails, THEN THE User_Guide SHALL link to a troubleshooting table that maps each error message to a cause and a fix.

### Requirement 6: User guide, full workflow from alert to interview

**User Story:** As a user, I want to follow one flow from a job alert in my inbox to an interview, so that I know what to do at each state.

#### Acceptance Criteria

1. THE User_Guide SHALL contain a table of Pipeline states, with the agent or action that moves each state forward, who acts (system or user), and what the user sees in Telegram.
2. THE User_Guide SHALL describe, in order: receive an alert, Scout finds the job, review the draft with `/revisar`, approve or discard, Apply fills the form, confirm with `/postular`, handle `needs_human` with `/manual`, Inbox detects the reply, and view the interview dossier with `/entrevistas`.
3. THE User_Guide SHALL describe how to add a job by hand with `/agregar` and with `--mode add`.
4. THE User_Guide SHALL list the Telegram commands and buttons and what each does.
5. WHERE the reader chooses the Hybrid_Scenario, THE User_Guide SHALL state which steps require the Mac to be on (enrichment, Apply, LinkedIn login) and what happens when the Mac is off.
6. THE User_Guide SHALL describe how to check system health with `/status`, with the log, and with the daemon or Worker status command of the chosen scenario.

### Requirement 7: Developer guide, first-time setup

**User Story:** As a developer, I want to go from clone to a passing test suite, so that I can start working with confidence.

#### Acceptance Criteria

1. THE Developer_Guide SHALL describe, in order: clone, venv, `pip install -e ".[dev]"`, run the full test suite with `python -m pytest tests -q`, and run `python -m jobnews --mode once --simulate --dry-run`.
2. THE Developer_Guide SHALL state which Secrets are needed for development and which are not, by distinguishing runs that use `--simulate` from runs that call Gemini.
3. THE Developer_Guide SHALL describe the repo layout (`src/jobnews/`, `tests/unit/`, `tests/property/`, `deploy/`, `.kiro/specs/`) in one table with the purpose of each directory.
4. THE Developer_Guide SHALL warn that real `tracker.db`, `token.json` and `playwright_profile/` are in the repo root, and SHALL describe how to avoid using real data in development.
5. THE Developer_Guide SHALL describe the opt-in coverage command and its 80 percent threshold for `db.py` and `llm_client.py`.

### Requirement 8: Developer guide, feature work

**User Story:** As a developer, I want separate procedures for updating an existing feature and adding a new one, so that I follow the right steps for each.

#### Acceptance Criteria

1. THE Developer_Guide SHALL describe a procedure for modifying an existing feature: create a branch, find the code and its tests, write or change a test first, change the code, run the tests, test manually, commit.
2. THE Developer_Guide SHALL describe a procedure for adding a new feature: create a branch, write or update the spec in `.kiro/specs/`, add the code module, add unit tests and, where the behavior is a universal rule, property tests with Hypothesis, wire the feature into `cli.py`, `telegram_bot.py` or the worker as needed, update the guides, run the tests, commit.
3. THE Developer_Guide SHALL describe how to add a CLI mode, how to add a Telegram command and how to add a `config.yaml` key, each as a separate checklist of files to touch.
4. THE Developer_Guide SHALL describe the application state graph and state that changes to it are made in `TRANSITION_GRAPH` in `db.py`.
5. THE Developer_Guide SHALL describe the rule that a change to user-visible behavior or configuration updates the User_Guide or the Configuration_Guide in the same commit.
6. THE Developer_Guide SHALL describe the commit and push steps, and state that Secrets and personal data files must not be staged.

### Requirement 9: Developer guide, local testing

**User Story:** As a developer, I want to test a change on my machine without risking my real data or accounts, so that I can iterate quickly.

#### Acceptance Criteria

1. THE Developer_Guide SHALL describe how to test locally with `--dry-run`, with `--simulate`, with both flags, and with a separate data directory through `JOBNEWS_DATA_DIR`, and SHALL state what each option protects.
2. THE Developer_Guide SHALL describe how to test a Telegram command with a separate test bot.
3. THE Developer_Guide SHALL describe how to run one test file, one test, and the property tests.
4. THE Developer_Guide SHALL describe how to run the Local_Scenario daemon with `--mode daemon` and how to read `daemon.log`.
5. IF a test touches the real `tracker.db`, THEN THE Developer_Guide SHALL describe how to restore it from the `backups/` directory.

### Requirement 10: Developer guide, remote testing on the VM

**User Story:** As a developer, I want to test my branch on the VM, so that I can check the Hybrid_Scenario before merging.

#### Acceptance Criteria

1. THE Developer_Guide SHALL describe how to deploy a feature branch to a VM: push the branch, check it out in the VM clone, run `sudo deploy/update_cloud.sh`, and verify with `journalctl`.
2. THE Developer_Guide SHALL recommend a separate test VM or a separate test bot and `SYNC_TOKEN`, so that tests do not affect the production data.
3. THE Developer_Guide SHALL describe how to test the Worker on the Mac against the VM with `python -m jobnews --mode worker --role worker --dry-run`.
4. THE Developer_Guide SHALL describe how to test the Sync API with `curl` and the bearer token.
5. THE Developer_Guide SHALL describe how to roll the VM back to the `main` branch after a test.
6. THE Developer_Guide SHALL describe the three code locations on the VM (`~/jobnews`, `/opt/jobnews`, `/var/lib/jobnews`) and which one the service runs.
7. IF the remote test fails, THEN THE Developer_Guide SHALL describe how to read `journalctl -u jobnews-daemon` and how to restart or stop the service.

### Requirement 11: Replacing the Legacy_Guides

**User Story:** As a maintainer, I want one source of truth, so that guides do not contradict each other.

#### Acceptance Criteria

1. THE Guides SHALL include all procedures that exist in the Legacy_Guides: credentials, installation, first run, modes and flags, daemon schedule, Telegram commands, manual add, token rotation, hybrid installation, migration, Worker launch agent, maintenance, backups and restore, free limits and costs, return to Local_Scenario, and troubleshooting.
2. WHEN the Guides are complete, THE Legacy_Guides SHALL each contain only a short notice and a link to the section that replaced them.
3. THE `README.md` SHALL link to the Guide_Index.
4. THE Guides SHALL keep the facts and commands of the Legacy_Guides that remain correct for the current code.

### Requirement 12: Guide accuracy checks

**User Story:** As a maintainer, I want automated checks, so that guides do not drift from the code.

#### Acceptance Criteria

1. IF a relative link in a Guide or the Guide_Index points to a file or heading that does not exist, THEN THE Guide_Check SHALL fail.
2. IF a backticked repo path in a Guide does not exist in the repo and is not listed as generated or VM-only, THEN THE Guide_Check SHALL fail.
3. IF a `--mode` value or flag in a Guide is not accepted by `jobnews.cli`, THEN THE Guide_Check SHALL fail.
4. IF a Telegram command in a Guide is not registered in `telegram_bot.py`, THEN THE Guide_Check SHALL fail.
5. IF a Guide contains a Gemini key or Telegram bot token with a non-placeholder value, THEN THE Guide_Check SHALL fail.
6. IF the Configuration_Guide table lacks a row for a variable listed in `deploy/jobnews.env.example`, THEN THE Guide_Check SHALL fail.
