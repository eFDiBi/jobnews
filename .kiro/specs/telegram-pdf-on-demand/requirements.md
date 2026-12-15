# Requirements Document

## Introduction

The Telegram draft card (Caja Naranja 1) currently shows only the name of the generated CV file. This feature adds a "Ver CV y Carta" button to the draft card. When the user presses it, the Telegram Control Plane sends the tailored CV and the cover letter for that application to the authorized chat as documents. The cover letter is currently stored only as text and as part of a Markdown gaps report, so this feature also produces a cover letter PDF. Files are sent only on request, so the chat stays clean and existing approve and discard behavior is unchanged.

## Glossary

- **Control_Plane**: The `TelegramControlPlane` class in `telegram_bot.py` that sends cards and handles commands and button callbacks for the authorized chat.
- **Draft_Card**: The message sent by `send_draft_card` for an application in status `drafted`.
- **View_Documents_Button**: An inline keyboard button labeled "Ver CV y Carta" on the Draft_Card, with callback data `viewdocs:<application_id>`.
- **Application**: A row in the tracker database identified by an integer id.
- **CV_Artifact**: The file referenced by the Application's `pdf_path` field, resolved through `artifact_path`. It is a PDF when WeasyPrint succeeded, or an HTML file when it fell back.
- **Cover_Letter_Text**: The `cover_letter` string stored in the Application's `tailor_json`.
- **Cover_Letter_Artifact**: A PDF rendered from the Cover_Letter_Text and stored in the Artifact_Store.
- **Authorized_Chat**: The single chat whose id equals `allowed_chat_id`.
- **Artifact_Store**: The directory (`OUTPUT_DIR`) where the Control_Plane reads artifact files, including files uploaded by the worker through the sync API in cloud mode.
- **Telegram_Upload_Limit**: The 50 MB maximum file size for documents uploaded by a Telegram bot.

## Requirements

### Requirement 1: View documents button on the draft card

**User Story:** As the job seeker reviewing a draft, I want a "Ver CV y Carta" button on the draft card, so that I can read the tailored CV and cover letter before approving.

#### Acceptance Criteria

1. THE Control_Plane SHALL include a View_Documents_Button in the inline keyboard of every Draft_Card.
2. THE Control_Plane SHALL keep the existing approve and discard buttons on the Draft_Card.
3. THE Control_Plane SHALL encode the application id of the Draft_Card in the View_Documents_Button callback data.

### Requirement 2: Send the CV and cover letter on request

**User Story:** As the job seeker, I want both documents sent to the chat when I press the button, so that I can read them in Telegram.

#### Acceptance Criteria

1. WHEN the Authorized_Chat presses a View_Documents_Button for an existing Application whose CV_Artifact exists in the Artifact_Store, THE Control_Plane SHALL send the CV_Artifact to the Authorized_Chat as a Telegram document.
2. WHEN the Authorized_Chat presses a View_Documents_Button for an existing Application whose Cover_Letter_Text is not empty, THE Control_Plane SHALL send the Cover_Letter_Artifact to the Authorized_Chat as a Telegram document.
3. WHEN the Control_Plane sends the CV_Artifact and the Cover_Letter_Artifact, THE Control_Plane SHALL send the CV_Artifact first.
4. WHEN the Control_Plane sends a document, THE Control_Plane SHALL use the artifact file name as the document file name.
5. WHEN the Control_Plane sends a document, THE Control_Plane SHALL include a caption that names the document type, the application id, the role title and the company.
6. WHEN the Control_Plane handles a View_Documents_Button press, THE Control_Plane SHALL acknowledge the callback so the button does not show a loading state.
7. WHEN the Control_Plane handles a View_Documents_Button press, THE Control_Plane SHALL leave the Application status unchanged.
8. WHEN the Control_Plane handles a View_Documents_Button press, THE Control_Plane SHALL leave the Draft_Card and its approve and discard buttons available.
9. WHEN the same View_Documents_Button is pressed more than once, THE Control_Plane SHALL send the documents each time.

### Requirement 3: Cover letter PDF generation

**User Story:** As the job seeker, I want the cover letter as a readable PDF, so that I can review it like the CV.

#### Acceptance Criteria

1. WHEN a View_Documents_Button press requires a Cover_Letter_Artifact that does not exist in the Artifact_Store, THE Control_Plane SHALL render the Cover_Letter_Artifact from the Cover_Letter_Text.
2. THE Control_Plane SHALL name each Cover_Letter_Artifact with the application id so that two Applications never share a file.
3. THE Control_Plane SHALL render the Cover_Letter_Artifact with the same text as the Cover_Letter_Text, with no added or removed words.
4. WHEN the Cover_Letter_Text contains HTML special characters, THE Control_Plane SHALL escape them so that the rendered document shows the literal characters.
5. IF PDF rendering is unavailable or fails, THEN THE Control_Plane SHALL send the Cover_Letter_Text as a plain text document instead of the Cover_Letter_Artifact.

### Requirement 4: Failure handling

**User Story:** As the job seeker, I want a clear message when a file cannot be sent, so that I know what to do next.

#### Acceptance Criteria

1. IF the Application referenced by the callback does not exist, THEN THE Control_Plane SHALL reply that the application was not found and send no document.
2. IF the Application has no `pdf_path` value or the CV_Artifact does not exist in the Artifact_Store, THEN THE Control_Plane SHALL reply that the CV file is not available and continue sending the cover letter.
3. IF the Cover_Letter_Text is empty, THEN THE Control_Plane SHALL reply that no cover letter is available and continue sending the CV_Artifact.
4. IF an artifact size exceeds the Telegram_Upload_Limit, THEN THE Control_Plane SHALL reply that the file is too large and skip that file.
5. IF the Telegram API rejects a document upload, THEN THE Control_Plane SHALL log a warning without the bot token, reply that the file could not be sent, and continue with the remaining document.
6. IF the View_Documents_Button callback data does not contain a valid integer application id, THEN THE Control_Plane SHALL ignore the callback and send no document.

### Requirement 5: HTML CV fallback

**User Story:** As the job seeker, I want a fallback when only an HTML CV exists, so that I can still review the draft.

#### Acceptance Criteria

1. WHERE the CV_Artifact is an HTML file because PDF rendering failed, THE Control_Plane SHALL send the HTML file as a document.
2. WHERE the CV_Artifact is an HTML file, THE Control_Plane SHALL state in the caption that PDF rendering was unavailable.

### Requirement 6: Authorization and secrecy

**User Story:** As the owner of the bot, I want the new button to follow the existing security rules, so that no one else can download my documents.

#### Acceptance Criteria

1. IF a View_Documents_Button callback comes from a chat other than the Authorized_Chat, THEN THE Control_Plane SHALL answer with an unauthorized alert and send no document.
2. THE Control_Plane SHALL resolve every artifact path through `artifact_path` so that files always come from the Artifact_Store.
3. THE Control_Plane SHALL send documents through the redacting bot wrapper so that the bot token never appears in logs or messages.

### Requirement 7: Cloud-hybrid operation

**User Story:** As the job seeker using the cloud-hybrid setup, I want the button to work when the CV was generated on the worker, so that the deployment mode does not matter.

#### Acceptance Criteria

1. WHILE the Control_Plane runs in the cloud role, THE Control_Plane SHALL read the CV_Artifact from the Artifact_Store populated by worker uploads.
2. WHILE the Control_Plane runs in the standalone role, THE Control_Plane SHALL read the CV_Artifact from the local Artifact_Store.
3. IF the worker has not yet uploaded the CV_Artifact, THEN THE Control_Plane SHALL reply that the CV file is not available yet and continue sending the cover letter.
