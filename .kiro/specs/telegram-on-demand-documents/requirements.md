# Requirements Document

## Introduction

When the user presses the `viewdocs:<id>` button on a card, `TelegramControlPlane.send_documents` sends the CV and the cover letter. If the Tailor never produced them, the bot replies with "El archivo del CV #N no está disponible (puede que aún no se haya subido)." or "No hay carta de presentación disponible para #N.". This happens when the Tailor_Agent failed for the application (status `needs_human`, for example after the Gemini_Client exhausted its Model_Cascade or after a veto phrase violation) or when the Tailor_Agent has not yet processed it (status `found`). The Tailor_Agent has no method that processes one application and no retry path for `needs_human` applications.

This feature makes the Control_Plane generate the missing documents on demand, in the background, and send them to the user. It adds the `/reintentar <id>` command that uses the same generation path. Every reply is a Telegram reply to the message that triggered the request, so that the progress notice, the documents and the errors stay linked to that message. Generation shares the Tailor_Lock with scheduled Tailor runs, avoids duplicate generations and limits Gemini quota use with a per-application cooldown. Document requests and generation outcomes are logged at INFO level so that they appear in `journalctl -u jobnews-daemon`.

The decision on whether the state machine allows the transition `needs_human` to `drafted` directly, or only through `found`, is a design question. These requirements state only the required outcome.

## Glossary

- **Control_Plane**: The `TelegramControlPlane` class in `telegram_bot.py` that handles Telegram commands and callbacks.
- **Tailor_Agent**: The `TailorAgent` class in `agents/tailor.py` that generates the tailored CV and cover letter.
- **Gemini_Client**: The `GeminiBrain` class in `llm_client.py` that calls the Gemini API and applies the Model_Cascade.
- **Model_Cascade**: The ordered list of Free Tier models that the Gemini_Client tries for one call.
- **Documents**: The tailored CV PDF (`pdf_path`) and the cover letter (`cover_letter` inside `tailor_json`) of one application.
- **Application**: A row of the applications table, identified by a numeric `app_id`.
- **Draft_Stage_Status**: The status `found` or `needs_human`.
- **Past_Draft_Status**: Any status that is not a Draft_Stage_Status and not `drafted`, for example `applied`.
- **Documents_Request**: A request to receive the Documents of one Application, made through the `viewdocs:<id>` button or the `/reintentar <id>` command.
- **Request_Message**: The Telegram message that triggered a Documents_Request: the message holding the pressed `viewdocs` button, or the message containing the `/reintentar` command.
- **Reply_Message**: A message sent by the Control_Plane with `reply_to_message_id` set to the identifier of the Request_Message.
- **Progress_Notice**: The Reply_Message sent immediately after the Control_Plane accepts a generation.
- **On_Demand_Generation**: The background process that runs the Tailor_Agent for one Application outside the scheduled Tailor run.
- **Tailor_Lock**: The lock that the scheduler passes to the Control_Plane through `set_run_tailor` and that serializes Tailor runs.
- **Generation_Cooldown**: The minimum time, in seconds, between two On_Demand_Generation starts for the same Application. Its default value is 600 seconds and it is configurable.
- **Generation_Failure**: An On_Demand_Generation that ends without saving Documents, including the case where the Gemini_Client raises after exhausting the Model_Cascade with Quota_Errors, and the case where the Tailor_Agent detects veto phrases.
- **State_Machine**: The set of allowed Application status transitions enforced by the database layer.

## Requirements

### Requirement 1: Send existing Documents

**User Story:** As a job seeker, I want the `viewdocs` button to keep sending the Documents that already exist, so that nothing changes for applications with finished drafts.

#### Acceptance Criteria

1. WHEN a Documents_Request is received for an Application whose CV file exists and whose `tailor_json` contains a cover letter, THE Control_Plane SHALL send the CV and the cover letter as Reply_Messages.
2. WHEN a Documents_Request is received for an Application that already has Documents, THE Control_Plane SHALL NOT start an On_Demand_Generation.
3. WHEN a Documents_Request is received for an Application that does not exist, THE Control_Plane SHALL send a Reply_Message stating that the Application was not found.

### Requirement 2: Generate missing Documents on demand

**User Story:** As a job seeker, I want the bot to generate the CV and the cover letter when they were never produced, so that I do not have to wait for another scheduled run or intervene manually.

#### Acceptance Criteria

1. WHEN a Documents_Request is received for an Application in a Draft_Stage_Status that has no Documents, THE Control_Plane SHALL start an On_Demand_Generation for that Application.
2. WHEN the Control_Plane starts an On_Demand_Generation, THE Control_Plane SHALL send the Progress_Notice before the generation completes.
3. THE Progress_Notice SHALL state that the Documents are being generated and that the generation can take several minutes.
4. THE Control_Plane SHALL run the On_Demand_Generation in the background so that the Control_Plane keeps handling other commands and callbacks during the generation.
5. WHEN an On_Demand_Generation saves the Documents, THE Control_Plane SHALL send the CV and the cover letter as Reply_Messages to the original Request_Message.
6. WHEN an On_Demand_Generation saves the Documents, THE Tailor_Agent SHALL store the Documents with the same fields and the same quality checks as the scheduled Tailor run, including the veto phrase check.
7. WHEN an On_Demand_Generation saves the Documents, THE Application SHALL have the status `drafted`.

### Requirement 3: `/reintentar` command

**User Story:** As a job seeker, I want a `/reintentar <id>` command, so that I can ask for the Documents of an application without a card button.

#### Acceptance Criteria

1. WHEN the user sends `/reintentar <id>` with a numeric `id`, THE Control_Plane SHALL handle the command as a Documents_Request for that Application using the same generation path as the `viewdocs` button.
2. IF the user sends `/reintentar` without an argument or with a non-numeric argument, THEN THE Control_Plane SHALL send a Reply_Message with the correct usage of the command.
3. THE Control_Plane SHALL list `/reintentar` in the `/start` help message and in the command menu with the same format as the other commands.

### Requirement 4: Replies linked to the request message

**User Story:** As a job seeker, I want every answer shown as a reply to the message I used, so that I can tell which request each message belongs to.

#### Acceptance Criteria

1. WHEN a Documents_Request comes from a `viewdocs:<id>` button, THE Control_Plane SHALL set `reply_to_message_id` of every resulting message to the identifier of the message that holds the pressed button.
2. WHEN a Documents_Request comes from the `/reintentar` command, THE Control_Plane SHALL set `reply_to_message_id` of every resulting message to the identifier of the command message.
3. THE Control_Plane SHALL send the Progress_Notice, the CV, the cover letter and every error message of one Documents_Request as Reply_Messages to the same Request_Message.
4. IF Telegram rejects a Reply_Message because the Request_Message no longer exists, THEN THE Control_Plane SHALL send the same content without `reply_to_message_id` and log a warning.

### Requirement 5: Mutual exclusion with the scheduled Tailor run

**User Story:** As the operator, I want on-demand generation to respect the Tailor lock, so that two Tailor processes never write the same data or double the Gemini quota use.

#### Acceptance Criteria

1. WHILE a scheduled Tailor run holds the Tailor_Lock, THE Control_Plane SHALL wait for the Tailor_Lock before the On_Demand_Generation calls the Gemini_Client.
2. WHILE an On_Demand_Generation holds the Tailor_Lock, THE scheduler SHALL wait for the Tailor_Lock before starting a scheduled Tailor run.
3. WHILE the Control_Plane waits for the Tailor_Lock, THE Control_Plane SHALL keep handling other commands and callbacks.
4. WHEN the Control_Plane has to wait for the Tailor_Lock, THE Progress_Notice SHALL state that another generation is in progress and that the request is queued.
5. IF the Control_Plane has no Tailor_Lock configured through `set_run_tailor`, THEN THE Control_Plane SHALL reply that generation is not available in this process and SHALL NOT start an On_Demand_Generation.

### Requirement 6: Duplicate and cooldown protection

**User Story:** As the operator, I want repeated presses not to start repeated generations, so that the free Gemini quota is not wasted.

#### Acceptance Criteria

1. WHILE an On_Demand_Generation is running or queued for an Application, THE Control_Plane SHALL NOT start another On_Demand_Generation for that Application.
2. WHEN a Documents_Request arrives for an Application whose On_Demand_Generation is running or queued, THE Control_Plane SHALL send a Reply_Message stating that the generation is already in progress.
3. WHEN a Documents_Request arrives for an Application whose last On_Demand_Generation started less than the Generation_Cooldown ago and ended with a Generation_Failure, THE Control_Plane SHALL NOT start an On_Demand_Generation.
4. WHEN the Control_Plane rejects a Documents_Request because of the Generation_Cooldown, THE Control_Plane SHALL send a Reply_Message with the remaining waiting time in minutes.
5. THE Control_Plane SHALL read the Generation_Cooldown from the configuration and use 600 seconds when the setting is absent.
6. WHEN an On_Demand_Generation saves the Documents, THE Control_Plane SHALL NOT apply the Generation_Cooldown to later requests for that Application.

### Requirement 7: Applications past the draft stage

**User Story:** As a job seeker, I want applications already sent not to be regenerated, so that the stored Documents are not overwritten.

#### Acceptance Criteria

1. IF a Documents_Request is received for an Application in a Past_Draft_Status that has no Documents, THEN THE Control_Plane SHALL NOT start an On_Demand_Generation.
2. IF a Documents_Request is received for an Application in a Past_Draft_Status that has no Documents, THEN THE Control_Plane SHALL send a Reply_Message stating that the Application status does not allow generating Documents and naming that status.
3. WHEN a Documents_Request is received for an Application in a Past_Draft_Status that has Documents, THE Control_Plane SHALL send the Documents as described in Requirement 1.
4. THE Tailor_Agent SHALL leave the Documents and the status of Applications in a Past_Draft_Status unchanged during an On_Demand_Generation.

### Requirement 8: Failure reporting and state coherence

**User Story:** As a job seeker, I want to know the real reason when generation fails, so that I can decide whether to try later or act manually.

#### Acceptance Criteria

1. IF an On_Demand_Generation ends with a Generation_Failure, THEN THE Control_Plane SHALL send a Reply_Message stating that the Documents were not generated and the reason.
2. IF the Gemini_Client exhausts the Model_Cascade with Quota_Errors during an On_Demand_Generation, THEN THE Control_Plane SHALL send a Reply_Message stating that the free Gemini quota is exhausted and that the user can try again later.
3. IF the Tailor_Agent detects veto phrases during an On_Demand_Generation, THEN THE Control_Plane SHALL send a Reply_Message stating that the generated text was rejected and listing the detected phrases.
4. IF an unexpected exception occurs during an On_Demand_Generation, THEN THE Control_Plane SHALL send a Reply_Message stating that an internal error occurred and SHALL release the in-progress mark of the Application.
5. IF an On_Demand_Generation ends with a Generation_Failure, THEN THE Application SHALL have the status `needs_human` and a note that describes the failure reason.
6. IF an On_Demand_Generation ends with a Generation_Failure, THEN THE Application SHALL keep any Documents that existed before the generation.
7. WHEN a Documents_Request is received for an Application whose Documents do not exist because they were never generated, THE Control_Plane SHALL NOT use the text "puede que aún no se haya subido" in its reply.
8. WHERE the Documents exist in the database but the CV file is missing from the artifact storage, THE Control_Plane SHALL reply that the file is not available and that it may not have been uploaded yet.

### Requirement 9: State machine outcome

**User Story:** As a developer, I want the required status outcome stated independently of the mechanism, so that the design can choose how to reach it.

#### Acceptance Criteria

1. WHEN an On_Demand_Generation saves the Documents for an Application in the status `needs_human`, THE State_Machine SHALL end with that Application in the status `drafted`.
2. WHEN an On_Demand_Generation saves the Documents for an Application in the status `found`, THE State_Machine SHALL end with that Application in the status `drafted`.
3. THE State_Machine SHALL reject any transition that moves an Application from a Past_Draft_Status to `drafted` as a result of an On_Demand_Generation.
4. IF the State_Machine rejects a status transition during an On_Demand_Generation, THEN THE Control_Plane SHALL send a Reply_Message with the internal error described in Requirement 8.4 and log the rejected transition at ERROR level.

### Requirement 10: Single-application generation in the Tailor_Agent

**User Story:** As a developer, I want the Tailor_Agent to process one chosen application, so that on-demand and scheduled runs share the same generation logic.

#### Acceptance Criteria

1. THE Tailor_Agent SHALL provide an operation that generates the Documents for one Application identified by `app_id`.
2. THE Tailor_Agent SHALL use the same generation, veto check and persistence logic in the single-Application operation and in the scheduled run.
3. THE single-Application operation SHALL NOT apply the `max_daily_drafts` limit.
4. WHEN the single-Application operation completes, THE Tailor_Agent SHALL return a result that identifies success or the Generation_Failure reason.
5. THE single-Application operation SHALL NOT change any other Application.

### Requirement 11: Logging

**User Story:** As the operator, I want each document request and its outcome in the daemon log, so that I can diagnose problems with `journalctl -u jobnews-daemon`.

#### Acceptance Criteria

1. WHEN the Control_Plane receives a Documents_Request, THE Control_Plane SHALL log at INFO level the `app_id`, the source (`viewdocs` or `reintentar`), the chat identifier and the Application status.
2. WHEN the Control_Plane decides how to handle a Documents_Request, THE Control_Plane SHALL log at INFO level the decision: documents sent, generation started, generation already in progress, cooldown active or status not allowed.
3. WHEN an On_Demand_Generation ends, THE Control_Plane SHALL log at INFO level the `app_id`, the outcome (success or failure), the failure reason when it exists and the elapsed time in seconds.
4. WHEN the Control_Plane sends the CV or the cover letter, THE Control_Plane SHALL log at INFO level the `app_id` and the document type.
5. IF an exception occurs while handling a Documents_Request, THEN THE Control_Plane SHALL log it at ERROR level with the stack trace.
6. THE Control_Plane SHALL NOT write the CV text, the cover letter text or API keys to the log.

### Requirement 12: Documentation

**User Story:** As the operator, I want the guides to describe the new behavior, so that I can use and troubleshoot it.

#### Acceptance Criteria

1. THE user guide SHALL document the `/reintentar <id>` command, the on-demand generation from the `viewdocs` button, the Generation_Cooldown and the failure messages.
2. THE configuration guide SHALL document the Generation_Cooldown setting and its default value.
3. THE user guide SHALL document the log messages of Requirement 11 in the troubleshooting section.
