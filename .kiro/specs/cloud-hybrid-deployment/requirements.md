# Requirements Document

## Introduction

The Job Agent System (jobnews) currently runs entirely on the user's Mac. It consists of the Scout, Tailor, Apply, Inbox, Prep and Status agents, a Telegram bot, a SQLite Tracker_DB, Gemini calls, Google OAuth for Gmail and Calendar, and a persistent Playwright browser profile logged in to LinkedIn.

This feature moves the system to a hybrid setup at no cost or very low cost. The always-on, non-interactive parts run on a free-tier Cloud_Host. The browser-driven parts that need the user's logged-in LinkedIn session (login, Apply, and web enrichment) stay on the user's Mac as a Local_Worker. Both sides share one source of truth for application state and files.

Out of scope: moving the Playwright LinkedIn session to the cloud, paid managed services beyond the stated budget, and changes to agent business logic (scoring, tailoring, and the application state machine).

## Glossary

- **Job_Agent_System**: The existing jobnews Python application (`python -m jobnews`) including its agents, scheduler and Telegram bot.
- **Cloud_Host**: A free-tier or no-cost cloud environment (for example an always-free VM) that runs the Cloud_Daemon.
- **Cloud_Daemon**: The Job_Agent_System process running on the Cloud_Host in daemon mode with the Scout, Tailor, Inbox, Prep and Status agents and the Telegram bot.
- **Local_Worker**: The Job_Agent_System process running on the user's Mac that executes browser-driven work (LinkedIn login, Apply, and Playwright enrichment).
- **Tracker_DB**: The database holding job applications and their statuses (currently `tracker.db`).
- **Shared_State**: The Tracker_DB together with the Artifact_Store, as seen consistently by both the Cloud_Daemon and the Local_Worker.
- **Artifact_Store**: The set of generated files (tailored CV PDFs and HTML, cover letters, dossiers, screenshots, reports) currently in `output_applications/`.
- **Sync_Service**: The mechanism that gives the Cloud_Daemon and the Local_Worker access to the same Shared_State.
- **Secret_Store**: The protected location on the Cloud_Host where secrets are held outside the repository (environment variables, a secrets file with restricted permissions, or the provider's free secrets service).
- **Secrets**: `GEMINI_API_KEY`, `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID`, `credentials.json` and `token.json`.
- **Monthly_Cost**: The total recurring charge in USD for all cloud resources used by this feature.
- **Cost_Ceiling**: The maximum Monthly_Cost the user accepts. Its value is 0 USD by default and may be raised by the user in configuration.
- **Enrichment**: The step that opens a job URL with the logged-in browser profile to read the full description and hiring team, and then rescores the job.
- **Enrichment_State**: A per-application marker with the values `pending`, `done` or `skipped`, kept separate from Application_Status.
- **Enrichment_Timeout**: The maximum time a `pending` application waits for Enrichment before Tailor processes it anyway. Its default is 24 hours and it is configurable.
- **Application_Status**: The state of an application, for example `found`, `drafted`, `approved`, `ready_to_submit`, `applied`, `interview`, `prep_ready`, `needs_human`, `discarded`.

## Requirements

### Requirement 1: Free-tier cloud runtime

**User Story:** As the user, I want the always-on agents to run on a free-tier cloud host, so that they keep working while my Mac is off or asleep.

#### Acceptance Criteria

1. THE Cloud_Daemon SHALL run the Scout, Tailor, Inbox, Prep and Status agents on their schedules defined in `config.yaml`.
2. THE Cloud_Daemon SHALL run the Telegram bot.
3. WHEN the Cloud_Host reboots, THE Cloud_Daemon SHALL start automatically without manual action.
4. IF the Cloud_Daemon process exits unexpectedly, THEN THE Cloud_Host SHALL restart the Cloud_Daemon within 60 seconds.
5. THE Cloud_Daemon SHALL write logs with rotation so that log storage stays within a configured size limit.
6. THE Cloud_Daemon SHALL keep every Monthly_Cost-bearing resource within the Cost_Ceiling.

### Requirement 2: Scope split between cloud and local

**User Story:** As the user, I want browser-driven steps to stay on my Mac, so that LinkedIn does not block my account for logging in from a datacenter IP.

#### Acceptance Criteria

1. THE Cloud_Daemon SHALL NOT launch a Playwright browser using the persistent LinkedIn profile.
2. THE Local_Worker SHALL run the Apply agent.
3. WHEN the user runs login mode on the Local_Worker, THE Local_Worker SHALL open the persistent browser profile for manual LinkedIn login.
4. WHILE the Scout agent runs in the cloud role, THE Scout agent SHALL ingest jobs from Gmail alerts and RSS feeds and score them without web enrichment.
5. WHEN the Scout agent skips web enrichment in the cloud role, THE Scout agent SHALL log that enrichment was deferred to the Local_Worker.
6. THE Job_Agent_System SHALL allow a role (cloud or local) to be selected by configuration or a command-line flag so that the same codebase runs in both places.
7. WHERE the Local_Worker role is selected, THE Job_Agent_System SHALL NOT start the Telegram bot.

### Requirement 3: Shared state between cloud and Mac

**User Story:** As the user, I want the cloud and my Mac to see the same applications and files, so that a job approved from Telegram is applied by my Mac and reported back.

#### Acceptance Criteria

1. THE Sync_Service SHALL make the Tracker_DB readable and writable by both the Cloud_Daemon and the Local_Worker.
2. THE Sync_Service SHALL make the Artifact_Store files readable by the Local_Worker and the Cloud_Daemon.
3. WHEN the Cloud_Daemon moves an application to `approved`, THE Local_Worker SHALL be able to retrieve that application and its CV file within 5 minutes.
4. WHEN the Local_Worker moves an application to `ready_to_submit` or `needs_human`, THE Cloud_Daemon SHALL see the new Application_Status within 5 minutes.
5. WHEN the Local_Worker produces a screenshot for an application, THE Sync_Service SHALL make the screenshot available to the Cloud_Daemon so that the Telegram bot can send it.
6. IF the Cloud_Daemon and the Local_Worker change the same application concurrently, THEN THE Sync_Service SHALL keep the transition permitted by the existing state machine and SHALL NOT silently lose either change.
7. IF the Sync_Service is unreachable, THEN THE Local_Worker SHALL stop its Apply run without modifying any Application_Status and SHALL log the failure.
8. THE Sync_Service SHALL operate within the Cost_Ceiling.

### Requirement 4: Secrets and credentials in the cloud

**User Story:** As the user, I want my API keys and Google authorization to be safe in the cloud, so that moving off my Mac does not expose my accounts.

#### Acceptance Criteria

1. THE Cloud_Daemon SHALL read Secrets only from the Secret_Store.
2. THE Job_Agent_System SHALL NOT include Secrets in the git repository, in logs, or in Telegram messages.
3. THE Secret_Store SHALL restrict read access to the account running the Cloud_Daemon.
4. WHEN the user authorizes Google on the Local_Worker, THE Job_Agent_System SHALL provide a documented procedure to transfer `token.json` to the Secret_Store.
5. WHILE the Google access token is expired and a valid refresh token exists, THE Cloud_Daemon SHALL refresh the access token and persist the updated `token.json` in the Secret_Store.
6. IF the Google refresh token is invalid or revoked, THEN THE Cloud_Daemon SHALL send a Telegram message asking the user to re-authorize and SHALL skip Gmail and Calendar work until a valid `token.json` is present.
7. IF `TELEGRAM_BOT_TOKEN` or `TELEGRAM_CHAT_ID` is missing, THEN THE Cloud_Daemon SHALL log that it runs without Telegram, consistent with current behavior.
8. THE `.gitignore` SHALL exclude `credentials.json`, `token.json`, `tracker.db`, `playwright_profile/` and any Secret_Store file.

### Requirement 5: Single Telegram consumer

**User Story:** As the user, I want only one process answering my Telegram bot, so that commands are not duplicated or rejected.

#### Acceptance Criteria

1. WHILE the Cloud_Daemon is running, THE Cloud_Daemon SHALL be the only process polling the Telegram bot.
2. IF Telegram reports a polling conflict from another instance, THEN THE Cloud_Daemon SHALL log the conflict and retry with backoff.
3. WHEN the user sends `/status`, `/revisar`, `/postular` or `/entrevistas` to the bot, THE Cloud_Daemon SHALL respond using the Shared_State.
4. THE Cloud_Daemon SHALL continue to ignore any chat other than the configured `TELEGRAM_CHAT_ID`.

### Requirement 6: Data durability and backup

**User Story:** As the user, I want my application history to survive a cloud failure, so that I never lose tracked applications.

#### Acceptance Criteria

1. THE Cloud_Daemon SHALL create a consistent backup of the Tracker_DB at least once every 24 hours.
2. THE Cloud_Daemon SHALL store backups outside the Cloud_Host's primary disk, in a location within the Cost_Ceiling.
3. THE Cloud_Daemon SHALL retain a configured number of most recent backups and delete older ones.
4. WHEN the user runs the documented restore procedure, THE Job_Agent_System SHALL restore the Tracker_DB from a chosen backup.
5. IF a backup fails, THEN THE Cloud_Daemon SHALL log the error and send a Telegram message.

### Requirement 7: Reproducible deployment

**User Story:** As the user, I want a documented, repeatable deployment, so that I can recreate or update the cloud setup without guessing.

#### Acceptance Criteria

1. THE Job_Agent_System SHALL provide a deployment guide in Spanish, matching `GUIA_PUESTA_EN_MARCHA.md`, covering Cloud_Host creation, installation, Secrets, Sync_Service setup and starting the Cloud_Daemon.
2. THE Job_Agent_System SHALL provide an install script or container definition that installs dependencies and configures the Cloud_Daemon service.
3. WHEN the user deploys a new version of the code, THE deployment procedure SHALL restart the Cloud_Daemon and keep the Shared_State unchanged.
4. THE deployment guide SHALL list the free-tier limits of the chosen provider and the steps to avoid exceeding them.
5. THE deployment guide SHALL describe how to move back to local-only operation.

### Requirement 8: Cost control and limits

**User Story:** As the user, I want to be warned before I incur charges, so that "no or low cost" stays true.

#### Acceptance Criteria

1. THE deployment guide SHALL document the expected Monthly_Cost for each cloud resource used.
2. WHEN a Gemini request fails because of a free-tier quota error, THE Job_Agent_System SHALL skip the affected work, log the quota error and retry on the next scheduled run.
3. WHERE a Cost_Ceiling above 0 USD is configured, THE deployment guide SHALL describe how to set a provider billing alert at that Cost_Ceiling.
4. IF Gemini quota errors persist for 3 consecutive scheduled runs, THEN THE Cloud_Daemon SHALL send a Telegram message to the user.

### Requirement 9: Observability and health

**User Story:** As the user, I want to know if the cloud agent stops working, so that I do not miss jobs silently.

#### Acceptance Criteria

1. WHEN an agent run fails on the Cloud_Daemon, THE Cloud_Daemon SHALL log the failure with the agent name and error message.
2. WHEN the Cloud_Daemon starts, THE Cloud_Daemon SHALL send a Telegram message stating that it started and its role.
3. IF a scheduled agent has not completed a run within 2 times its expected interval, THEN THE Cloud_Daemon SHALL send a Telegram message naming the agent.
4. WHEN the user sends `/status`, THE Cloud_Daemon SHALL include the time of the last Local_Worker sync in the report.
5. IF the Local_Worker has not synced for more than 48 hours while applications are in `approved`, THEN THE Cloud_Daemon SHALL tell the user in the `/status` report.

### Requirement 10: Behavior compatibility

**User Story:** As the user, I want the local-only workflow to keep working, so that the migration is safe and reversible.

#### Acceptance Criteria

1. WHERE no cloud role is configured, THE Job_Agent_System SHALL behave as it does today in `once`, `daemon`, `demo`, `backtest` and `login` modes.
2. THE Job_Agent_System SHALL keep the existing Application_Status transitions unchanged.
3. THE Job_Agent_System SHALL keep `--dry-run` free of writes to the Shared_State.
4. WHEN the existing test suite is run, THE Job_Agent_System SHALL pass the tests that passed before this feature.

### Requirement 11: Deferred enrichment on the Local_Worker

**User Story:** As the user, I want my Mac to enrich and rescore jobs found by the cloud Scout when it is on, so that I keep the accuracy of the LinkedIn-based scoring without exposing my session to the cloud.

#### Acceptance Criteria

1. WHEN the cloud-role Scout agent stores a job that passed its pre-filter, THE Scout agent SHALL set the Enrichment_State of that application to `pending`.
2. WHEN the Local_Worker runs Enrichment, THE Local_Worker SHALL process `pending` applications using the persistent LinkedIn profile, up to the configured maximum per run.
3. WHEN Enrichment completes for an application, THE Local_Worker SHALL store the enriched data, rescore the job, and set its Enrichment_State to `done`.
4. IF the rescored value is below `min_score`, THEN THE Local_Worker SHALL move the application to `discarded` using a transition permitted by the existing state machine.
5. WHILE an application has Enrichment_State `pending` and its age is below the Enrichment_Timeout, THE Tailor agent SHALL NOT process that application.
6. WHEN an application has Enrichment_State `pending` and its age reaches the Enrichment_Timeout, THE Tailor agent SHALL process the application using the data available and THE Job_Agent_System SHALL set its Enrichment_State to `skipped`.
7. IF Enrichment of an application fails because the LinkedIn session is expired or the page requires sign-in, THEN THE Local_Worker SHALL leave the Enrichment_State `pending` and SHALL send a notification asking the user to run login mode.
8. WHERE the Scout agent runs in the local-only configuration, THE Scout agent SHALL enrich and score in the same run as it does today.
9. WHEN the cloud-role Scout agent runs at its scheduled time while the Local_Worker is off or asleep, THE Scout agent SHALL complete ingestion and scoring without waiting for the Local_Worker.
10. WHEN the Local_Worker starts, wakes from sleep, or the user logs in to the Mac, THE Local_Worker SHALL run Enrichment for all `pending` applications without waiting for a scheduled time.
11. WHILE the Local_Worker is running, THE Local_Worker SHALL check for `pending` applications at a configurable interval, with a default of 15 minutes.
12. WHEN a Local_Worker run finds no `pending` applications, THE Local_Worker SHALL end the run without opening a browser.
13. THE deployment guide SHALL describe how to configure macOS to start the Local_Worker at login and at wake, for example with a launchd agent.
14. IF the Local_Worker is still running Enrichment when another run starts, THEN THE Local_Worker SHALL NOT start a second concurrent Enrichment run.
15. WHERE the Scout schedule in `config.yaml` is set to 08:00, THE Cloud_Daemon SHALL run the Scout agent at 08:00 in the configured time zone.
