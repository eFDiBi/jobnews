# Requirements Document

## Introduction

Today a job enters the pipeline through the Scout stage (Gmail alerts scored against `cv_master.json`) and is then tailored, reviewed, applied to and tracked. The user also finds jobs on their own and wants those jobs to skip Scout and enter the pipeline at the Tailor stage, so that tailoring, draft review, apply, inbox tracking and interview prep all work the same as for scouted jobs.

This feature adds a manual entry point, available from both the CLI and the Telegram bot, that creates an application directly in the `found` status. The Tailor stage then picks it up with no changes to its contract.

Assumptions made in this document, to be confirmed during review:

- A manual job requires a company, a role title and the job description text. A URL is optional.
- Manual jobs skip Scout scoring and URL enrichment because the user has already decided to apply and supplies the description.
- Manual jobs are tailored before scouted jobs and are not blocked by the daily draft cap used for scouted jobs.

## Glossary

- **Pipeline**: The sequence of agents Scout, Tailor, Apply, Inbox, Prep and Status that processes applications stored in the Tracker DB.
- **Tracker DB**: The SQLite `applications` store managed by `TrackerDB`.
- **Application**: A row in the Tracker DB representing one job the user may apply to.
- **Manual Entry**: The operation that creates an Application from user-supplied job data without running Scout.
- **Manual Entry Service**: The component that validates Manual Entry input and writes the Application.
- **Manual Entry CLI**: The command line interface of `jobnews` used to invoke Manual Entry.
- **Telegram Bot**: The Telegram control plane implemented in `telegram_bot.py`.
- **Tailor Agent**: The `TailorAgent`, which tailors the CV for Applications in the `found` status and moves them to `drafted`.
- **Job Data**: The fields company, role title, description text, optional URL and optional brand color supplied for a Manual Entry.
- **Authorized Chat**: A Telegram chat accepted by the Telegram Bot authorization check.
- **Manual Source**: The literal `source` value `manual` stored on Applications created by Manual Entry.
- **Dedup Hash**: The value computed by `TrackerDB.compute_hash` from company, role title and URL.

## Requirements

### Requirement 1: Create an application from user-supplied job data

**User Story:** As a job seeker, I want to add a job I found myself, so that it enters the pipeline at the Tailor stage without going through Inbox or Scout.

#### Acceptance Criteria

1. WHEN the Manual Entry Service receives valid Job Data, THE Manual Entry Service SHALL create an Application with status `found`.
2. WHEN the Manual Entry Service creates an Application, THE Manual Entry Service SHALL store the company, role title, URL and description text from the Job Data on the Application.
3. WHEN the Manual Entry Service creates an Application, THE Manual Entry Service SHALL set the `source` of the Application to the Manual Source.
4. WHEN the Manual Entry Service creates an Application, THE Manual Entry Service SHALL set `enrichment_state` of the Application to null so that the Tailor Agent does not wait for enrichment.
5. WHEN the Manual Entry Service creates an Application, THE Manual Entry Service SHALL record the creation in the status history of the Application.
6. WHEN the Manual Entry Service creates an Application, THE Manual Entry Service SHALL return the identifier of the new Application.
7. WHERE the Job Data includes a brand color, THE Manual Entry Service SHALL store the brand color on the Application.
8. THE Manual Entry Service SHALL create the Application without invoking the Scout Agent or the LLM scoring step.

### Requirement 2: Validate manual job input

**User Story:** As a job seeker, I want invalid input to be rejected with a clear message, so that bad data does not reach the Tailor stage.

#### Acceptance Criteria

1. IF the company, the role title or the description text is missing or contains only whitespace, THEN THE Manual Entry Service SHALL reject the Manual Entry and SHALL report which field is missing.
2. IF the URL is supplied and is not an `http` or `https` URL, THEN THE Manual Entry Service SHALL reject the Manual Entry and SHALL report that the URL is invalid.
3. IF the brand color is supplied and is not a valid hex color, THEN THE Manual Entry Service SHALL reject the Manual Entry and SHALL report that the brand color is invalid.
4. WHEN the Manual Entry Service rejects a Manual Entry, THE Manual Entry Service SHALL leave the Tracker DB unchanged.
5. WHEN the Manual Entry Service receives Job Data, THE Manual Entry Service SHALL remove leading and trailing whitespace from the company, role title and URL before storing them.

### Requirement 3: Prevent duplicate applications

**User Story:** As a job seeker, I want the system to detect jobs it already knows, so that I do not create a second application for the same job.

#### Acceptance Criteria

1. WHEN the Manual Entry Service receives Job Data whose Dedup Hash matches an existing Application, THE Manual Entry Service SHALL not create a new Application.
2. WHEN the Manual Entry Service detects a duplicate, THE Manual Entry Service SHALL report the identifier and the current status of the existing Application.
3. WHEN the Manual Entry Service detects a duplicate, THE Manual Entry Service SHALL leave the existing Application unchanged.

### Requirement 4: Tailor manual jobs through the existing pipeline

**User Story:** As a job seeker, I want manual jobs to follow the same flow as scouted jobs from Tailor onward, so that I get a CV draft, review, apply and tracking without extra steps.

#### Acceptance Criteria

1. WHEN an Application created by Manual Entry has status `found`, THE Tailor Agent SHALL process the Application in the same way as an Application created by the Scout Agent.
2. WHEN the Tailor Agent selects Applications to process, THE Tailor Agent SHALL select Applications with the Manual Source before Applications from other sources.
3. WHEN the Tailor Agent selects Applications to process, THE Tailor Agent SHALL not count Applications with the Manual Source against the maximum daily drafts limit.
4. WHEN the Tailor Agent drafts an Application created by Manual Entry, THE Tailor Agent SHALL move the Application to `drafted` and notify the user that the draft is ready.
5. WHEN an Application created by Manual Entry reaches `drafted`, THE Pipeline SHALL allow the Apply, Inbox, Prep and Status agents to process the Application in the same way as an Application created by the Scout Agent.

### Requirement 5: Add a job from the CLI

**User Story:** As a job seeker working at my computer, I want to add a job from the command line, so that I can paste a long description from a file.

#### Acceptance Criteria

1. WHEN the user runs the Manual Entry CLI with company, role title and a description, THE Manual Entry CLI SHALL invoke the Manual Entry Service with that Job Data.
2. WHERE the user passes a description file path, THE Manual Entry CLI SHALL read the description text from that file.
3. WHERE the user passes `-` as the description file path, THE Manual Entry CLI SHALL read the description text from standard input.
4. WHERE the user passes the option to tailor immediately, THE Manual Entry CLI SHALL run the Tailor Agent after the Application is created.
5. WHEN the Manual Entry succeeds, THE Manual Entry CLI SHALL print the Application identifier and exit with status 0.
6. IF the Manual Entry Service rejects the Manual Entry or reports a duplicate, THEN THE Manual Entry CLI SHALL print the reason and exit with a non-zero status.
7. WHERE the user passes the `--dry-run` option, THE Manual Entry CLI SHALL validate the Job Data and report the result without writing to the Tracker DB.

### Requirement 6: Add a job from Telegram

**User Story:** As a job seeker on my phone, I want to send a job to the bot, so that I can start tailoring from wherever I find the posting.

#### Acceptance Criteria

1. WHEN an Authorized Chat sends the `/agregar` command with Job Data, THE Telegram Bot SHALL invoke the Manual Entry Service with that Job Data.
2. WHEN an Authorized Chat sends `/agregar` with no text after the command, THE Telegram Bot SHALL reply with the message format as help, listing the required and optional fields and an example, and SHALL not create an Application.
3. WHEN an Authorized Chat sends `/agregar` with text that lacks a required field, THE Telegram Bot SHALL reply with the name of the missing field and the message format help.
4. THE Telegram Bot SHALL match the field names `Empresa`, `Rol`, `URL`, `Color` and `Descripcion` regardless of letter case and accents.
5. THE Telegram Bot SHALL read the description as the text after the `Descripcion` field name through the end of the message.
6. WHEN the Manual Entry succeeds, THE Telegram Bot SHALL reply with the Application identifier and the status `found`.
7. WHEN the Manual Entry succeeds, THE Telegram Bot SHALL trigger the Tailor Agent for the new Application so that the user receives the draft card without waiting for the next scheduled run.
8. IF the Manual Entry Service rejects the Manual Entry or reports a duplicate, THEN THE Telegram Bot SHALL reply with the reason.
9. IF a chat that is not an Authorized Chat sends `/agregar`, THEN THE Telegram Bot SHALL ignore the command and SHALL not create an Application.

### Requirement 7: Operate correctly in the hybrid cloud deployment

**User Story:** As a job seeker using the cloud-hybrid deployment, I want manual jobs to be processed by the correct component, so that adding a job works regardless of where the bot runs.

#### Acceptance Criteria

1. WHILE the system runs with a deployment role that does not host the Tracker DB, THE Manual Entry Service SHALL write the Application through the same remote access path used by the other agents.
2. IF the Tracker DB is unreachable, THEN THE Manual Entry Service SHALL report the failure to the caller and SHALL not report success.
3. WHEN the Manual Entry Service creates an Application in the Tracker DB, THE Manual Entry Service SHALL create the Application atomically so that an interrupted write leaves no partial Application.
