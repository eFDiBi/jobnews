# Content inventory (task 1)

Checklist for Requirement 11. Tick each box when the item is present in the new guides. Task 6.2 runs only when every box is ticked.

Destinations: **U** = `docs/GUIA_USUARIO.md`, **D** = `docs/GUIA_DESARROLLADOR.md`, **C** = `docs/GUIA_CONFIGURACION.md`.
Sources: **PM** = `GUIA_PUESTA_EN_MARCHA.md`, **NH** = `GUIA_NUBE_HIBRIDA.md`.

## A. Procedures

### A1. Credentials and accounts (target: C, with U linking to C)

- [ ] A1.1 Create Telegram bot with `@BotFather` (`/newbot`), obtain `TELEGRAM_BOT_TOKEN`, press `/start` on the bot. (PM Parte 1, Paso 1) → **C** (heading), U links, D links
- [ ] A1.2 Obtain `TELEGRAM_CHAT_ID` with `@userinfobot`. Empty chat id makes the bot reject all chats. (PM Paso 1) → **C**
- [ ] A1.3 Obtain `GEMINI_API_KEY` at `https://aistudio.google.com/apikey` (starts with `AIza`). Free tier covers daily runs. (PM Paso 2) → **C**
- [ ] A1.4 Google Cloud project, enable Gmail API and Calendar API, OAuth consent screen (External, test user = own email), OAuth client "Desktop app", download as `credentials.json`. (PM Paso 3) → **C**
- [ ] A1.5 Define job alerts in LinkedIn, Get on Board or Indeed toward Gmail; add RSS feeds in `config.yaml`; target roles (EM, IT Manager, TPM, TPgM). (PM Paso 4) → **U** (first-run section, req 5.3)
- [ ] A1.6 Store values in a password manager, not in Telegram saved messages or unprotected notes. (PM Parte 1 intro) → **C**
- [ ] A1.7 Gemini prepaid credits must have balance, else HTTP 402. (NH Parte 1 paso 4, Parte 10) → **C** (Gemini row) and **U** troubleshooting
- [ ] A1.8 Security note: all values are placeholders, secrets never committed or pasted. (PM, NH headers) → all guides

### A2. Where to run commands (target: U and D)

- [ ] A2.1 Always run from repo root with venv active; never from `src/jobnews/`. (PM "¿Desde qué carpeta…") → **U** conventions, **D** setup
- [ ] A2.2 Repo layout tree (`pyproject.toml`, `config.yaml`, `cv_master.json`, `credentials.json`, `token.json`, `tracker.db`, `daemon.log`, `job_agents_phase2.py`, `.venv/`, `output_applications/`, `playwright_profile/`, `fonts/`, `tests/`, `src/jobnews/`) → **D** repo map (req 7.3), short form in **U**
- [ ] A2.3 Step-by-step: open terminal, `cd ~/ruta/a/jobnews` (drag folder from Finder), `pwd` and `ls` check, `source .venv/bin/activate`, check `(.venv)` prompt and `which python`. (PM) → **U** prerequisites/conventions
- [ ] A2.4 Table of what happens when run from other folders (`python -m jobnews` still works, `python job_agents_phase2.py` fails with relative path, `daemon.log` lands in the current folder, relative `--config` creates a default `config.yaml`). Reasons: editable install, files resolved from repo root. (PM) → **U** (short) and **D** (full reasoning)
- [ ] A2.5 Do not run `python cli.py` or `python __main__.py` from `src/jobnews/` (shadowing of `config.py`, `models.py`, `db.py`, `security.py`, `browser.py`). (PM) → **D**
- [ ] A2.6 `job_agents_phase2.py` shim works with absolute path from any folder. (PM) → **D** (and modes table in U)
- [ ] A2.7 Without venv: `No module named jobnews` / `ModuleNotFoundError: No module named 'pydantic'` means step 4 (activate venv) is missing. (PM) → **U** troubleshooting

### A3. Local installation (target: U 2.1; D 1 for the dev variant)

- [ ] A3.1 Prerequisites: Python 3.12+, `config.yaml`, `cv_master.json`, `credentials.json` in repo root. (PM Parte 2) → **U**
- [ ] A3.2 `python3 -m venv .venv`, `source .venv/bin/activate`. (PM) → **U**, **D**
- [ ] A3.3 `pip install -e .` and `playwright install chromium`. (PM) → **U**
- [ ] A3.4 `pip install -e ".[dev]"` and `python -m pytest tests -q`. (PM) → **D** 1 (req 7.1)
- [ ] A3.5 Environment variables per session: `export GEMINI_API_KEY`, `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID`. `GEMINI_API_KEY` is mandatory for `once` and `daemon` unless `--simulate`. Telegram vars only for `daemon`. (PM) → **U**, **D** (which secrets are needed, req 7.2)
- [ ] A3.6 Persistent variables (`~/.zshrc`, `~/.zprofile`, `.env`, plist): **gap in the legacy guides.** PM only mentions these files in the rotation section. Must be written new for req 3.4. → **U**
- [ ] A3.7 WeasyPrint error `cannot load library 'libgobject-2.0-0'`: `brew install pango`, add `DYLD_FALLBACK_LIBRARY_PATH="/opt/homebrew/lib:..."` to `~/.zshrc`, open new terminal. (NH Parte 1 paso 1, Parte 10) → **U** install section and troubleshooting
- [ ] A3.8 Prerequisite check commands (macOS, Python, Git, Homebrew): **gap**, new for req 3.1. → **U**

### A4. First run (target: U 3.1 and 3.2)

- [ ] A4.1 `python -m jobnews --mode once --dry-run`: runs on a temp copy of `tracker.db`, no writes to DB, Gmail or disk, no Telegram, no `daemon.log`, no `token.json`. Google parts fail with "no valid token", which is normal. (PM 3.1) → **U**
- [ ] A4.2 `--simulate` avoids Gemini quota. (PM 3.1) → **U**, **D**
- [ ] A4.3 `python -m jobnews --mode once`: opens browser once to authorize Gmail and Calendar, creates `token.json` in repo root, prints status report. (PM 3.2; NH Parte 1 paso 1) → **U**
- [ ] A4.4 `tracker.db` migration on first real run: dedup hashes rewritten once, backup `tracker.db.bak-v0-<timestamp>` made first, aborts if backup fails, `--dry-run` does not touch the real DB. (PM 3.2) → **U**
- [ ] A4.5 `python -m jobnews --mode login`: Chromium with persistent profile `playwright_profile/`, log in LinkedIn (and Get on Board / Indeed), close window to save session, no API key needed. (PM 3.3) → **U**
- [ ] A4.6 `python -m jobnews --mode daemon`: startup log must not show `Running daemon without Telegram`. (PM 3.4) → **U**
- [ ] A4.7 Edit `cv_master.json` and `config.yaml` before first real run: **gap** (no section in legacy guides, only file listing). New for req 5.4. → **U**
- [ ] A4.8 Hybrid first run order: start VM service, "Cloud daemon started (role=cloud)" in Telegram, Worker `--dry-run`, load launch agent. (NH 4.2, 4.3, Parte 5) → **U** 3.2

### A5. Modes and flags (target: U reference, D detail)

Modes in `cli.py` `MODES`: `once`, `daemon`, `demo`, `backtest`, `login`, `worker`, `backup`, `restore`, `add`. Default `--mode` is `demo`.

- [ ] A5.1 `once`: all agents once, in order Scout, Tailor, Apply, Inbox, Prep, Status, prints report. (PM) → **U**
- [ ] A5.2 `daemon`: scheduler plus Telegram bot. (PM) → **U**
- [ ] A5.3 `demo`: full pipeline once with 2 sample offers. Default mode. (PM) → **U**/**D**
- [ ] A5.4 `backtest`: reads historical Gmail alerts, scores, prints table (company, role, score, decision), read-only on `tracker.db`, needs `agents.scout.backtest_gmail_query`, saves Markdown report in `output_applications/` unless `--dry-run`. (PM) → **U**
- [ ] A5.5 `login`. (PM 3.3) → **U**
- [ ] A5.6 `add` (see A8). → **U**
- [ ] A5.7 `worker`, `backup`, `restore`: **missing from PM mode table**, documented only in NH. Add to mode table with `--role`, `--file`. (NH Partes 5, 7; `cli.py` `CLOUD_MODES`) → **U** Hybrid, **D**
- [ ] A5.8 Flags: `--dry-run`, `--simulate`, `--reset-db` (asks `y`/`yes`, deletes all data, then continues with mode), `--config RUTA`, `--max-emails N` (default 25), `--enrich-top N` (default 0), `--role {standalone,cloud,worker}` (**missing in PM**, overrides `JOBNEWS_ROLE` and `config.yaml`), `--file` (restore). (PM, `cli.py`) → **U** reference, **D**
- [ ] A5.9 `add` flags: `--company`, `--title` (required), `--description` or `--description-file` (`-` = stdin; exactly one), `--url` (http/https), `--brand-color HEX`, `--tailor-now`. (PM) → **U**
- [ ] A5.10 Examples: `--mode backtest --max-emails 40 --enrich-top 5`, `--mode demo --simulate`, `--mode once --simulate --dry-run`. (PM) → **U**/**D**
- [ ] A5.11 `job_agents_phase2.py` compatibility shim forwards to `jobnews.cli`; original script kept as `job_agents_phase2.py.bak`. (PM) → **D**

### A6. Daemon schedule (target: U 5 or maintenance; D for config)

- [ ] A6.1 Scout at its times, then Tailor right after (if Scout did not fail). Inbox at its times, then Prep (if Inbox did not fail). Status at its times. Apply every 15 min. (PM) → **U**
- [ ] A6.2 `tailor` or `prep` times in `config.yaml` are ignored (chained, log warns). `enabled: false` skips the agent; disabling `tailor` or `prep` cuts the chain. (PM) → **C** (config.yaml section), **D**
- [ ] A6.3 Apply interval via `apply_interval_minutes` (int ≥ 1) in the `apply` entry or top level. (PM; `config.py`, `cli.py` line 339) → **C**
- [ ] A6.4 Schedules use the `timezone` from `config.yaml`, not the VM zone. (NH 4.3) → **C**, **U**
- [ ] A6.5 Conflict to resolve: PM says Apply every 15 min (daemon). NH worker table says Apply every 5 min (worker loop). Both are in code paths of different roles. Write both, labelled Local and Hybrid. Verify the 5 min value in worker code before publishing.

### A7. Telegram (target: U 5.4; D 4.2)

Registered commands in `telegram_bot.py` lines 590-595: `status`, `revisar`, `postular`, `manual`, `entrevistas`, `agregar`.

- [ ] A7.1 Only `TELEGRAM_CHAT_ID` is served, other chats ignored. (PM) → **U**
- [ ] A7.2 `/status`: pipeline status report. (PM) → **U**
- [ ] A7.3 `/revisar`: up to 5 `drafted`, with score, why it fits, gaps. (PM) → **U**
- [ ] A7.4 `/postular`: up to 5 `ready_to_submit`, with screenshot if present. (PM) → **U**
- [ ] A7.5 `/entrevistas`: up to 5 `prep_ready` dossiers. (PM) → **U**
- [ ] A7.6 `/agregar`: manual add. (PM) → **U**
- [ ] A7.7 `/manual`: **registered in code, absent from PM table.** Needed for `needs_human` (req 6.2). Read `cmd_manual` before documenting. → **U**
- [ ] A7.8 Buttons: draft "Aprobar CV (-> approved)" and "Descartar" (`discarded`); pre-submit "OK Final — Marcar Enviada (applied)" and "Revisar Manual (needs_human)". Disallowed transitions reply "could not apply" and change nothing. (PM) → **U**
- [ ] A7.9 `/start` on the bot needed before it can write to you; BotFather-only commands (`/newbot`, `/mybots`, `/revoke`) go in the Guide_Check allowlist. (PM; design) → **C**, **D** (test)
- [ ] A7.10 Hybrid: only the VM serves the bot. A local `--mode daemon` at the same time causes polling conflicts and double processing. (NH Partes 4, 5) → **U** Hybrid, **D**

### A8. Manual add (target: U 5.3)

- [ ] A8.1 Result: state `found`, source `manual`, no Scout score, no enrichment. Tailor takes it before Scout offers and it does not count toward `max_daily_drafts`. Duplicate (same company, title, URL) creates nothing and reports id and state. (PM) → **U**
- [ ] A8.2 `/agregar` message format: `Empresa`, `Rol`, `URL`, `Color`, `Descripcion` (last, takes the remaining lines). Required: Empresa, Rol, Descripcion. Keys ignore case and accents. `/agregar` alone returns the template. Tailor starts in the background and the draft arrives. (PM) → **U**
- [ ] A8.3 CLI: three examples (`--description-file descripcion.txt`, stdin with `-`, `--description` plus `--tailor-now`). No `GEMINI_API_KEY` needed without `--tailor-now`. `--dry-run` validates and checks duplicates only. Exit 0 created; 1 on validation error, duplicate or DB unavailable. (PM) → **U**
- [ ] A8.4 Role `worker`: the offer goes to the Sync API and cloud Tailor processes it on its next run. `--tailor-now` only prints that Tailor runs in the cloud, exit 0. (PM) → **U** Hybrid

### A9. Secret rotation (target: C 5)

- [ ] A9.1 `TELEGRAM_BOT_TOKEN` Local: revoke in BotFather (`/mybots` → bot → API Token → Revoke, or `/revoke`), stop daemon, update every place (`~/.zshrc`, `~/.zprofile`, `.env`, plist) using `grep -n TELEGRAM_BOT_TOKEN ~/.zshrc ~/.zprofile ~/.bash_profile 2>/dev/null`, new terminal or `source`, restart daemon and check log and `/status`. `TELEGRAM_CHAT_ID` does not change. (PM) → **C**
- [ ] A9.2 Cleanup after rotation: `daemon.log*`, shell history (`history | grep TELEGRAM`, `~/.zsh_history`), screenshots, Telegram saved messages. (PM) → **C**
- [ ] A9.3 Prevention: `httpx`, `httpcore`, `telegram` loggers at `WARNING` so the token stays out of logs. (PM) → **C**
- [ ] A9.4 `GEMINI_API_KEY` Local: same procedure, reissue in AI Studio, update export, restart, clean history, logs and notes. (PM) → **C**
- [ ] A9.5 `SYNC_TOKEN` Local and Hybrid: **gap.** NH only says "generate new, same on VM and Mac". Write full steps (VM `/etc/jobnews/jobnews.env`, Mac plist and `config`/export, restart service, reload launch agent). → **C**
- [ ] A9.6 Hybrid variants for Telegram and Gemini: edit `/etc/jobnews/jobnews.env`, edit worker plist if `SYNC_TOKEN` or `GEMINI_API_KEY` changed, revoke old value, `sudo systemctl restart jobnews-daemon`. (NH Parte 6) → **C**
- [ ] A9.7 When to rotate: value exposed (chat, screenshot, log, commit), lost device or VM access, provider invalidates it, or when closing the cloud. `update_cloud.sh` never rotates. (NH Parte 6, Parte 9 paso 9) → **C**

### A10. Hybrid installation (target: U 2.2, all steps labelled `[Mac]` or `[VM]`)

How pieces connect (NH intro). → **U** 2.2 opening and **D** (architecture):
- [ ] A10.0 Roles table: `standalone` (Mac, everything), `cloud` (VM: Scout without enrichment, Tailor, Inbox, Prep, Status, Telegram bot, Sync API, backups), `worker` (Mac: enrichment, Apply, LinkedIn login).
- [ ] A10.0b `tracker.db` lives only on the VM. Mac talks to the Sync API on the Tailscale IP only, no public port, bearer `SYNC_TOKEN`.
- [ ] A10.0c Flow: Scout stores `pending` → Mac enriches → Tailor drafts → user approves → Mac downloads CV, fills form, uploads screenshot, leaves `ready_to_submit`.
- [ ] A10.0d Mac off: cloud keeps working. `pending` older than `enrichment_timeout_hours` (24) is processed by Tailor anyway.

Part 1, Mac preparation `[Mac]`:
- [ ] A10.1 Authorize Google on the Mac (needs a browser): `python -m jobnews --mode once`, creates `token.json`. → **U**
- [ ] A10.2 Install Tailscale on the Mac (`https://tailscale.com/`, Personal plan), sign in. → **U**, account in **C**
- [ ] A10.3 Generate `SYNC_TOKEN`: `python3 -c "import secrets; print(secrets.token_urlsafe(32))"`. → **U**, **C**
- [ ] A10.4 Have `GEMINI_API_KEY`, `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID` at hand. → **U**

Part 2, create the VM:
- [ ] A10.5 Provider account (card for identity check). Oracle Cloud Always Free (main), Google Cloud e2-micro (alternative). Any Linux with systemd: Ubuntu 22.04/24.04, Debian 12/13. → **U**, **C** (account rows)
- [ ] A10.6 Billing alert before creating anything: Oracle Billing & Cost Management → Budgets (50 % and 100 %), GCP Billing → Budgets & alerts (50, 90, 100 %). Alerts warn, they do not stop spending. Set at the spend cap (1 USD if cap is 0, or the `cost_ceiling_usd` value). → **U**
- [ ] A10.7 Create instance. Oracle: Ubuntu 22.04/24.04, Always Free eligible shape (`VM.Standard.A1.Flex` 1–2 OCPU, 6–12 GB, or `VM.Standard.E2.1.Micro` 1 GB with 1 GB swap by installer), upload public SSH key, default disk. GCP: `e2-micro`, eligible region, standard disk up to 30 GB. → **U**
- [ ] A10.8 Network: open only port 22. → **U**
- [ ] A10.9 SSH in (`ssh ubuntu@IP_PUBLICA_DE_LA_VM`, or console SSH button on GCP). `whoami` gives `USUARIO_VM` (`ubuntu` on Oracle, Google account name on GCP). → **U**
- [ ] A10.10 `[Mac]` `cat ~/.ssh/id_ed25519.pub`, then `[VM]` as `USUARIO_VM` append to `~/.ssh/authorized_keys` (`mkdir -p ~/.ssh && chmod 700 ~/.ssh`, `chmod 600`). → **U**
- [ ] A10.11 `[VM]` passwordless sudo: test `sudo -n true`, else `/etc/sudoers.d/$USER` with `NOPASSWD:ALL`, `chmod 440`. GCP OS Login: grant role Compute OS Admin Login. → **U**

Part 3, daemon on the VM `[VM]`:
- [ ] A10.12 `sudo apt-get update && sudo apt-get install -y git`, `git clone URL_DE_TU_REPO ~/jobnews`, `cd ~/jobnews`. → **U**
- [ ] A10.13 `sudo deploy/install_cloud.sh`: installs packages (Python ≥ 3.12, `rclone`, Tailscale, PDF libs), creates system user `jobnews`, 1 GB swap on low RAM, copies code to `/opt/jobnews`, venv with `pip install -e ".[cloud]"`, registers `jobnews-daemon`. No Playwright. No Python 3.12: Ubuntu adds deadsnakes PPA, Debian 13 uses system 3.13. → **U**, **D**
- [ ] A10.14 `sudo tailscale up`, open link, same account as Mac, approve VM, `tailscale ip -4` gives `IP_TAILSCALE_DE_LA_VM` (starts with `100.`). Use it, not the public IP, from the Mac. → **U**
- [ ] A10.15 Edit `/etc/jobnews/jobnews.env` (`sudo nano`) with `JOBNEWS_ROLE=cloud`, `JOBNEWS_DATA_DIR=/var/lib/jobnews`, `JOBNEWS_SECRETS_DIR=/etc/jobnews`, `JOBNEWS_ENV_FILE=/etc/jobnews/jobnews.env`, `SYNC_BIND=IP:8765`, `SYNC_TOKEN`, `JOBNEWS_BACKUP_REMOTE=gdrive-crypt`, `GEMINI_API_KEY`, `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID`. Without `SYNC_BIND` or `SYNC_TOKEN` the Sync API is off. Missing Telegram vars start the daemon without Telegram. Send `/start` to the bot first. Backups fail until the rclone remote exists. → **U**, **C**
- [ ] A10.16 VM paths table: `/opt/jobnews` (code, `.venv`, `config.yaml`, `cv_master.json`, `fonts/`, `daemon.log`), `/var/lib/jobnews` (`tracker.db`, `output_applications/`, `backups/`), `/etc/jobnews` (`jobnews.env`, `token.json`, `credentials.json`). Permissions: `/etc/jobnews` `drwx------ jobnews jobnews`, `jobnews.env` `-rw------- root root` (check `sudo ls -ld /etc/jobnews /etc/jobnews/jobnews.env`). `daemon.log` rotates 10 MB, 3 backups. → **U** 2.2, **D** (req 10.6)
- [ ] A10.17 Warning: service runs `/opt/jobnews`, not `~/jobnews`; `git pull` does not update it, use `deploy/update_cloud.sh`. → **U** 4.2, **D**

Part 4, migrate and first start:
- [ ] A10.18 `[Mac]` `deploy/migrate_to_cloud.sh USUARIO_VM@IP_TAILSCALE_DE_LA_VM`. Stops local daemon and worker agent, local backup in `backups/`, copies per table: `tracker.db`, `output_applications/` → `/var/lib/jobnews/`; `cv_master.json`, `config.yaml`, `fonts/` → `/opt/jobnews/`; `token.json`, `credentials.json` → `/etc/jobnews/` (600, owner `jobnews`). Ends with `Done. On the VM: sudo systemctl start jobnews-daemon`. Stored CV paths resolve by file name. → **U**
- [ ] A10.19 `[VM]` `sudo systemctl start jobnews-daemon`, `journalctl -u jobnews-daemon -f`. No `Running daemon without Telegram`, no secret-file permission errors. → **U**
- [ ] A10.20 Verify: Telegram "Cloud daemon started (role=cloud)", `/status` shows last worker sync (empty at first). → **U**
- [ ] A10.21 Verify auto start and recovery: `systemctl is-enabled jobnews-daemon` (enabled), `sudo systemctl kill -s KILL jobnews-daemon` (returns in about 10 s), `systemctl status jobnews-daemon`. `Restart=always`, `RestartSec=10`. → **U**, **D**
- [ ] A10.22 Verify API from Mac: `curl -H "Authorization: Bearer <SYNC_TOKEN>" "http://IP_TAILSCALE_DE_LA_VM:8765/applications?status=approved"` returns JSON list; without header 401. → **U**, **D** (req 10.4)
- [ ] A10.23 Do not leave the Mac `--mode daemon` running while the cloud is active. → **U**

Part 5, Worker on the Mac `[Mac]`:
- [ ] A10.24 Worker loop (60 s) and task table: heartbeat 60 s, Apply 5 min, enrichment 15 min (`enrichment_interval_minutes`, also at start; no browser if nothing `pending`). Time-based, so after wake it catches up. `worker.lock` prevents two workers or two enrichments. → **U** 5.5
- [ ] A10.25 Mac environment (venv, `pip install -e .`, `playwright install chromium`), `python -m jobnews --mode login`, close window. → **U**
- [ ] A10.26 `sync_url: "http://100.x.y.z:8765"` at top level of Mac `config.yaml`. `SYNC_TOKEN` and `GEMINI_API_KEY` as env vars, never in `config.yaml`. → **U**, **C** (`sync_url` row)
- [ ] A10.27 Manual test: export `SYNC_TOKEN`, `GEMINI_API_KEY`, then `python -m jobnews --mode worker --role worker --dry-run` (one pass, writes nothing). Missing `sync_url` or `SYNC_TOKEN` gives an explanatory error. → **U**, **D** (req 10.3)
- [ ] A10.28 Launch agent: copy `deploy/com.jobnews.worker.plist` to `~/Library/LaunchAgents/`, replace `/Users/YOURUSER` (`ProgramArguments`, `WorkingDirectory`), fill `SYNC_TOKEN` and `GEMINI_API_KEY`, `chmod 600`, `launchctl bootstrap gui/$(id -u) ...` (old macOS: `launchctl load`), verify `launchctl list | grep jobnews` and `tail -f /tmp/jobnews-worker.log`, `/status` shows last sync. `RunAtLoad` and `KeepAlive`. → **U**
- [ ] A10.29 Worker behavior: starts at login and enriches pending at once; resumes after wake within about 60 s; Mac off → cloud continues, `/status` warns after 48 h without sync with `approved` waiting; LinkedIn session expired → offer stays `pending`, Telegram notice, stop worker (`launchctl bootout gui/$(id -u)/com.jobnews.worker`), `--mode login`, `launchctl bootstrap` again; VM unreachable → task aborted, no state change, retry next loop; Telegram bot never runs on the Mac in Hybrid. → **U** 5.5, 6

### A11. Maintenance (target: U 4 and 6)

- [ ] A11.1 Local update: stop daemon, back up `tracker.db`, pull, reinstall, start, verify `/status`. **Gap** (no Local update in legacy guides; req 4.1). → **U** 4.1
- [ ] A11.2 Hybrid update VM: `cd ~/jobnews && git pull && sudo deploy/update_cloud.sh` (first pull brings the newest script; later `sudo deploy/update_cloud.sh`). Script runs `git pull` in the clone, copies `src/`, `pyproject.toml`, `deploy/` to `/opt/jobnews`, updates deps, restarts service. Does not touch `config.yaml`, `cv_master.json`, `tracker.db`, `jobnews.env`, secrets. (NH Parte 6) → **U** 4.2, **D** 6
- [ ] A11.3 Hybrid update Mac (Worker): **gap** (pull, reinstall, restart launch agent). → **U** 4.2
- [ ] A11.4 Changed `config.yaml` or `cv_master.json` (not in git): copy to `/opt/jobnews/` by hand or with `deploy/migrate_to_cloud.sh`, restart service. → **U** 4.2
- [ ] A11.5 Update failure: read logs (`journalctl -u jobnews-daemon`) and return to previous version: **gap** (req 4.5). → **U** 4.2
- [ ] A11.6 Re-authorize Google when revoked (daemon alerts "re-autorizá"): delete `token.json` on Mac, `--mode once`, `scp` to VM `/tmp/token.json`, `ssh -t ... "sudo install -o jobnews -g jobnews -m 600 /tmp/token.json /etc/jobnews/token.json && rm /tmp/token.json"`. No restart: daemon picks up the new mtime. Valid token is auto-renewed and saved to `/etc/jobnews/token.json`. → **U** 6 (Hybrid), **C** (`token.json` row)

### A12. Backups and restore (target: U 6; D for test)

- [ ] A12.1 Cloud daemon backup daily 03:30, compressed, uploaded encrypted off the VM, keeps last `backup_keep` (14). Failure logs and sends `BACKUP FALLIDO` on Telegram. → **U**
- [ ] A12.2 rclone crypt setup: `brew install rclone` on Mac; `sudo -u jobnews -H rclone config`; remote 1 `gdrive` (type `drive`, empty client id and secret, scope `drive.file`, auto config `n`, run `rclone authorize "drive" ...` on Mac and paste); remote 2 `gdrive-crypt` (type `crypt`, `remote` = `gdrive:jobnews-crypt`, filename encryption `standard`, generated password and salt `password2`); save password and salt in password manager; verify `sudo -u jobnews -H rclone lsd gdrive-crypt:`; `rclone config show gdrive-crypt` output is a secret. → **U** 6, **C** (`JOBNEWS_BACKUP_REMOTE` row, rclone secrets)
- [ ] A12.3 Manual backup: `sudo -u jobnews -H env JOBNEWS_DATA_DIR=/var/lib/jobnews JOBNEWS_BACKUP_REMOTE=gdrive-crypt /opt/jobnews/.venv/bin/python -m jobnews --mode backup` prints `Backup written: ...`. Variables passed by hand because `jobnews` cannot read `jobnews.env`. Check `rclone lsf gdrive-crypt:jobnews-backups/`. Names `tracker-AAAAMMDDTHHMMSSZ.db.gz`. → **U**
- [ ] A12.4 Restore: list, `rclone copyto` to `/var/lib/jobnews/backups/restore.db.gz`, `sudo systemctl stop jobnews-daemon` (restore refuses while it runs), `sudo -u jobnews env JOBNEWS_DATA_DIR=/var/lib/jobnews /opt/jobnews/.venv/bin/python -m jobnews --mode restore --file /var/lib/jobnews/backups/restore.db.gz` (decompress to temp, integrity check, atomic replace, drop old `-wal` and `-shm`, untouched if corrupt), start, check `/status`. → **U**
- [ ] A12.5 `output_applications/` is not in the DB backup: regenerate CVs, or recover from the Mac worker copy, or `scp -r` / `rclone` periodically. → **U**
- [ ] A12.6 Local restore from `backups/` directory after a test touched real `tracker.db`: **gap** (req 9.5; `tracker.db.bak-v0-*` and `backups/` exist). Read `backup.py` first. → **D** 5
- [ ] A12.7 Local `--mode backup` / `restore` use (`DB_PATH` from `JOBNEWS_DATA_DIR`). → **D**, **U** 4.1

### A13. Free limits and costs (target: U 6)

- [ ] A13.1 Warning: limits change; re-check provider pages before creating the VM. Links: `https://www.oracle.com/cloud/free/`, `https://cloud.google.com/free/docs/free-cloud-features`, `https://tailscale.com/pricing`, `https://one.google.com/about/plans`, `https://ai.google.dev/pricing`. → **U**
- [ ] A13.2 Limits table: Oracle compute (A1 quota reduced in 2026 to 2 OCPU and 12 GB per public sources, verify), Oracle storage (about 200 GB total), Oracle inactive accounts (30 days, Pay As You Go keeps Always Free resources), GCP e2-micro (one instance, eligible US regions, 30 GB standard disk, no spare static IP, no snapshots over quota), Tailscale Personal, Google Drive 15 GB shared, Gemini free tier (quota error skips work, retries next run, Telegram alert after 3 consecutive quota-error runs, lower `max_drafts` (config key is `max_daily_drafts`, fix when copying) or space schedules), swap and disk (`daemon.log` 10 MB × 4 files). → **U**
- [ ] A13.3 Habits to stay at 0 USD: check billing console weekly first, then monthly; no forgotten test resources; track promo credit expiry; keep `cost_ceiling_usd: 0`. → **U**
- [ ] A13.4 Monthly cost table: VM 0, Tailscale 0, rclone to Drive 0, Gemini free tier 0, total 0 USD. → **U**

### A14. Return to Local (target: U 6)

- [ ] A14.1 `[Mac]` stop and remove worker agent: `launchctl bootout gui/$(id -u)/com.jobnews.worker`, `rm ~/Library/LaunchAgents/com.jobnews.worker.plist`. → **U**
- [ ] A14.2 `[VM]` fresh backup (A12.3 command), `sudo systemctl stop jobnews-daemon`, `sudo systemctl disable jobnews-daemon`. → **U**
- [ ] A14.3 `[Mac]` bring data back: `ssh -t ... "sudo cp /var/lib/jobnews/tracker.db /tmp/tracker.db && sudo cp /etc/jobnews/token.json /tmp/token.json && sudo chmod 644 ..."`, three `scp` calls (`tracker.db`, `token.json`, `output_applications/.`), remove temp files, `chmod 600 token.json`. Copy the old Mac `tracker.db` first. Alternative: `--mode restore --file <.db.gz>`. → **U**
- [ ] A14.4 Remove cloud config from the Mac: delete `sync_url` from `config.yaml`; make sure `JOBNEWS_ROLE`, `JOBNEWS_DATA_DIR`, `JOBNEWS_SECRETS_DIR` are unset in terminal and `~/.zshrc`. No role means `standalone`. → **U**
- [ ] A14.5 `python -m jobnews --mode daemon` from repo root with venv. Scout enriches and scores in one run, Apply local. → **U**
- [ ] A14.6 `pending` offers wait `enrichment_timeout_hours` (24) then Tailor processes them; lower the value to skip the wait. → **U**
- [ ] A14.7 VM must be stopped so there are not two bot consumers. → **U**
- [ ] A14.8 Close the cloud: delete instance and volumes in provider console, remove VM in Tailscale admin (Remove), revoke or delete `jobnews-backups/` in Drive (save the `rclone crypt` password and salt first if keeping backups). → **U**
- [ ] A14.9 Rotate `TELEGRAM_BOT_TOKEN` and `GEMINI_API_KEY` that were on the VM; revoke app access at `https://myaccount.google.com/permissions` if generating a new `token.json`. → **U**, links to **C** rotation

### A15. Troubleshooting (target: U 7 and D 8, exact error texts)

- [ ] A15.1 `E: Unable to locate package software-properties-common` (Debian): use current `deploy/install_cloud.sh`. (NH)
- [ ] A15.2 `cannot load library 'libgobject-2.0-0'` on Mac: see A3.7. (NH)
- [ ] A15.3 `Permission denied (publickey)` when migrating: wrong user or key missing in `~/.ssh/authorized_keys` of that user. (NH)
- [ ] A15.4 Migration script waits at `[sudo] password for ...`: no passwordless sudo; Ctrl+C, fix, files stay in `/tmp/jobnews-migrate`, script can be repeated. (NH)
- [ ] A15.5 `HTTP 402 ... prepayment credits are depleted`: Gemini credits gone; recharge at `https://aistudio.google.com/projects`; daemon skips and retries, nothing lost. (NH)
- [ ] A15.6 `Telegram bot failed to start (BadRequest)`: check `TELEGRAM_CHAT_ID` numeric, no quotes or spaces, `/start` the bot. (NH)
- [ ] A15.7 Updated with `git pull` but service unchanged: service runs `/opt/jobnews`, use `sudo deploy/update_cloud.sh`. (NH)
- [ ] A15.8 `git pull` fails in `/opt/jobnews` with `Permission denied (publickey)`: no Git credentials there; pull in `~/jobnews`. (NH)
- [ ] A15.9 `Running daemon without Telegram`: missing `TELEGRAM_BOT_TOKEN` or `TELEGRAM_CHAT_ID`. (PM)
- [ ] A15.10 `No module named jobnews`, `ModuleNotFoundError: No module named 'pydantic'`: venv not active. (PM)
- [ ] A15.11 `can't open file '.../job_agents_phase2.py': [Errno 2] No such file or directory`: wrong folder. (PM)
- [ ] A15.12 First dry run reports no valid Google token: expected before authorizing. (PM)
- [ ] A15.13 Bot ignores every chat: empty `TELEGRAM_CHAT_ID`. (PM)
- [ ] A15.14 Worker error for missing `sync_url` or `SYNC_TOKEN`. (NH)
- [ ] A15.15 Sync API returns 401 without bearer header. (NH)
- [ ] A15.16 Google revoked access, daemon warns "re-autorizá": see A11.6. (NH)
- [ ] A15.17 Quota errors from Gemini and 3-run Telegram alert: see A13.2. (NH)
- [ ] A15.18 `BACKUP FALLIDO`: `JOBNEWS_BACKUP_REMOTE` unset or rclone remote broken. (NH)
- [ ] A15.19 Restore refuses to run while the daemon is active. (NH)

### A16. Quick reference table (NH "Referencia rápida") → **U** (VM/Mac commands) and **D**

- [ ] A16.1 `systemctl status jobnews-daemon`; `journalctl -u jobnews-daemon -f`; `sudo systemctl restart jobnews-daemon`; `cd ~/jobnews && git pull && sudo deploy/update_cloud.sh`; `tail -f /tmp/jobnews-worker.log`; `launchctl bootout/bootstrap ...`; `python -m jobnews --mode login`; manual backup (A12.3); restore (A12.4).
- [ ] A16.2 Files that grant access and must not be shared or committed: `credentials.json`, `token.json`, `jobnews.env`, worker plist with `SYNC_TOKEN`, `playwright_profile/`, rclone config. → **C** never-commit list (compare with `.gitignore` when writing)

### A17. Files the system generates (PM) → **U** 3 and **C**

- [ ] A17.1 `tracker.db` (+ `tracker.db.bak-v0-<timestamp>`), `token.json`, `playwright_profile/`, `output_applications/` (CVs, cover letters, dossiers, backtest reports), `daemon.log` (rotating, up to 3 backups, all modes except `--dry-run`, created in the current folder).
- [ ] A17.2 `credentials.json`, `token.json`, `playwright_profile/` give account access: never share or upload.

### A18. Procedures required by the requirements but absent from both legacy guides (write new)

- [ ] A18.1 Prerequisite check commands (req 3.1).
- [ ] A18.2 Persistent env vars (req 3.4).
- [ ] A18.3 Local update and update rollback (req 4.1, 4.5).
- [ ] A18.4 Mac Worker update (req 4.2).
- [ ] A18.5 Edit `cv_master.json` and `config.yaml` before first real run (req 5.4).
- [ ] A18.6 State table and alert-to-interview flow (req 6.1, 6.2), `/manual`.
- [ ] A18.7 Health checks with `/status`, `daemon.log`, `systemctl`/`launchctl` (req 6.6).
- [ ] A18.8 Whole Developer_Guide (req 7–10), except the pieces mapped in this inventory.
- [ ] A18.9 `SYNC_TOKEN` rotation (A9.5).
- [ ] A18.10 Local restore from `backups/` (A12.6).

## B. Environment variables in `deploy/jobnews.env.example`

File header: copy to `/etc/jobnews/jobnews.env`, `chmod 640`, owner `root:jobnews`. NH describes `-rw------- root root`. **Conflict:** the example says 640 `root:jobnews`; NH Parte 3 and 7.2 say 600 `root:root`. Check `deploy/install_cloud.sh` before writing the permission in C.

Each variable needs a row in the C table (the Guide_Check enforces this for every name here).

| Variable | Example value in file | Purpose | Secret | Config.py default |
|---|---|---|---|---|
| `JOBNEWS_ROLE` | `cloud` | `cloud`, `worker` or `standalone` | no | `--role` > env > `config.yaml` `role` > `standalone` (`AppConfig.role` is `None`) |
| `JOBNEWS_DATA_DIR` | `/var/lib/jobnews` | DB, `output_applications/`, backups | no | `BASE_DIR` (repo root). Gives `DB_PATH`, `OUTPUT_DIR` |
| `JOBNEWS_SECRETS_DIR` | `/etc/jobnews` | `token.json`, `credentials.json` | no (holds secrets) | `BASE_DIR`. Gives `GOOGLE_CREDS_PATH`, `GOOGLE_TOKEN_PATH` |
| `JOBNEWS_ENV_FILE` | `/etc/jobnews/jobnews.env` | Path of the env file, permissions checked at startup | no | unset |
| `SYNC_BIND` | `100.x.y.z:8765` | Sync API bind (Tailscale IP, `host` or `host:port`) | no | unset: API disabled |
| `SYNC_TOKEN` | `change-me-long-random-string` | Shared bearer token | **yes** | unset: API disabled, worker cannot connect |
| `JOBNEWS_BACKUP_REMOTE` | `gdrive-crypt` | rclone remote for encrypted backups | no (rclone crypt password and salt are secrets) | unset: backup task fails and warns |
| `GEMINI_API_KEY` | empty | Gemini | **yes** | unset: required for `once`, `daemon`, `worker` unless `--simulate` (`cli.py` line 961) |
| `TELEGRAM_BOT_TOKEN` | empty | Bot token | **yes** | unset: daemon runs without Telegram |
| `TELEGRAM_CHAT_ID` | empty | Allowed chat | no (private) | unset: bot rejects all chats |

Rows in req 2.1 that are not in the env example and still need a row: `sync_url` (config.yaml key, default `None`), `credentials.json` (`SECRETS_DIR/credentials.json`, Secret), `token.json` (`SECRETS_DIR/token.json`, Secret). Note: the Guide_Check's env coverage looks only at the ten variables above.

## C. `config.yaml` keys and defaults (from `src/jobnews/config.py` and agent code)

Validated model `AppConfig` (top level):

| Key | Default | Rule / meaning | Source |
|---|---|---|---|
| `timezone` | none, required | IANA name, all schedules use it. Default config written by `load_config` is `UTC` | `config.py` |
| `agents` | none, required | map of agent name to schedule | `config.py` |
| `agents.<name>.enabled` | `true` | `false` removes the agent from the schedule | `AgentSchedule` |
| `agents.<name>.days` | required | `mon`..`sun` | `AgentSchedule` |
| `agents.<name>.times` | required | list of `HH:MM` | `AgentSchedule` |
| `models.fast` | required | non-empty | `ModelsConfig` |
| `models.reasoning` | required | non-empty | `ModelsConfig` |
| `models.fallback` | `gemini-3.8-flash` | fallback model | `ModelsConfig` |
| `models.min_seconds_between_calls` | `4.5` | rate limiting | `ModelsConfig` |
| `min_score` | `70` | range 0–100, global. The `agents.scout.min_score` value overrides it (`scout.py` line 491). The repo `config.yaml` sets 75 under scout | `AppConfig` |
| `agent_timeout_seconds` | `120` | per-agent timeout | `AppConfig` |
| `apply_interval_minutes` | `None` (effective 15 in daemon) | int ≥ 1. The `agents.apply.apply_interval_minutes` entry wins | `AppConfig`, `cli.py` 339 |
| `role` | `None` (effective `standalone`) | `standalone`, `cloud`, `worker` | `AppConfig` |
| `enrichment_timeout_hours` | `24` | ≥ 0 | `AppConfig` |
| `enrichment_interval_minutes` | `15` | int ≥ 1 | `AppConfig` |
| `enrichment_max_per_run` | `10` | int ≥ 1. **Not in the design's key list; add to C** | `AppConfig` |
| `backup_keep` | `14` | int ≥ 1 | `AppConfig` |
| `sync_url` | `None` | Worker only, `http://<tailscale-ip>:8765` | `AppConfig` |
| `cost_ceiling_usd` | `0` | ≥ 0 | `AppConfig` |

Extra keys read from the agent entries (`extra="allow"`), not validated by pydantic:

| Key | Default | Where read |
|---|---|---|
| `agents.scout.min_score` | falls back to top-level `min_score` (70) | `scout.py` 491 |
| `agents.scout.gmail_alerts_query` | `""` (no Gmail alerts are read) | `scout.py` 529 |
| `agents.scout.backtest_gmail_query` | `""` (backtest fails if empty) | `cli.py` 662 |
| `agents.scout.rss_feeds` | `[]` | `scout.py` 556 |
| `agents.tailor.max_daily_drafts` | `5` | `tailor.py` 82 |
| `agents.tailor.max_pages` | `2` | `tailor.py` 83. **Not in the design list** |
| `agents.inbox.work_hours_start` | `9` | `inbox.py` 109 |
| `agents.inbox.work_hours_end` | `18` | `inbox.py` 110 |
| `agents.status.stale_days` | `Status.DEFAULT_STALE_DAYS` (read the constant) | `status.py` 68 |
| `agents.apply.max_per_run` | `Apply.DEFAULT_BATCH_LIMIT` (read the constant) | `apply.py` 104 |
| `agents.prep.max_per_run` | `Prep.DEFAULT_BATCH_LIMIT` (read the constant) | `prep.py` 63 |
| `agents.apply.apply_interval_minutes` | 15 | `cli.py` 340 |

Design-list keys not found in code: none. Design-list keys to confirm against code when writing C: `agents.scout.min_score` (found), `max_daily_drafts` (found), `models` (found), `enrichment_*` (found), `cost_ceiling_usd` (found). Extra keys to add beyond the design list: `enrichment_max_per_run`, `agents.tailor.max_pages`, `agents.inbox.work_hours_start`/`work_hours_end`, `stale_days`, `max_per_run`, `agent_timeout_seconds`, `min_score` (top-level), `role`, `enabled`. Decide in task 3.2 whether to list them or limit to the design's list.

Path constants (not keys): `CONFIG_PATH` and `CV_MASTER_PATH` always use the repo root (`BASE_DIR`), not `JOBNEWS_DATA_DIR`. `BROWSER_PROFILE_DIR` and `FONTS_DIR` also in the repo root. This matches NH, where `config.yaml`, `cv_master.json` and `fonts/` live in `/opt/jobnews`.

## D. Inconsistencies and gaps found while reading (to resolve while writing)

1. NH Parte 8 mentions `max_drafts`; the real key is `max_daily_drafts` under `agents.tailor`.
2. PM mode table lacks `worker`, `backup`, `restore` and the `--role` and `--file` flags. They exist in `cli.py`.
3. PM Telegram table lacks `/manual`, which is registered in `telegram_bot.py` line 593.
4. Apply interval: daemon 15 min (PM) vs worker 5 min (NH). Confirm in worker code.
5. `jobnews.env` permission: example file says 640 `root:jobnews`; NH says 600 `root:root`. Check `deploy/install_cloud.sh`.
6. NH Parte 5, "Cómo se comporta", and the NH note "`git pull`;: para eso" has a typo (`;:`). Do not copy it.
7. NH repeats the `---` separator twice before Partes 6, 7, 8, 9. Do not copy.
8. NH refers to "Paso 3.2 de `GUIA_PUESTA_EN_MARCHA.md`" and "Parte 2 de `GUIA_PUESTA_EN_MARCHA.md`". Replace with links to the new sections.
9. `config.yaml` in the repo root contains a `sync_url` with a real-looking Tailscale IP (`100.74.37.87`). Use `100.x.y.z` in the guides.
10. NH 4.3 says the Hybrid verification expects `/status` to show the last worker sync. PM does not mention this field. Keep it in the Hybrid section only.
11. The design's key list for C omits several keys found in code (section C).
12. The legacy guides never mention `.gitignore` entries. Read `.gitignore` for task 3.2.

## E. Section target summary

| Destination | Inventory items |
|---|---|
| **C** `docs/GUIA_CONFIGURACION.md` | A1, A6.2–A6.4, A7.9, A9, A12.2 (rclone secrets), A16.2, A17.2, B, C |
| **U** `docs/GUIA_USUARIO.md` | A2.1–A2.4, A2.7, A3, A4, A5.1–A5.10, A6.1, A7, A8, A10, A11, A12, A13, A14, A15, A16.1, A17.1, A18 (except A18.8) |
| **D** `docs/GUIA_DESARROLLADOR.md` | A2.2, A2.4–A2.6, A3.2, A3.4, A3.5, A5.3, A5.7, A5.11, A10.0, A10.13, A10.16, A10.17, A10.21, A10.22, A10.27, A11.2, A12.6, A12.7, A15 (dev rows), A16, A18.8 |
