"""Integration tests for InboxAgent: interview email walks applied -> replied -> interview."""
import asyncio
import sqlite3
from unittest.mock import MagicMock

import pytest

from jobnews.agents.inbox import InboxAgent
from jobnews.config import AppConfig, ModelsConfig
from jobnews.db import TrackerDB
from jobnews.llm_client import StubGeminiBrain
from jobnews.models import ScoutEvaluation


@pytest.fixture
def env(tmp_path):
    config = AppConfig(
        timezone="UTC", agents={}, models=ModelsConfig(fast="f", reasoning="r")
    )
    db = TrackerDB(tmp_path / "tracker.db")
    app_id = db.insert_scouted_job(
        company="Acme",
        role_title="Engineering Manager",
        url="https://example.com/job/1",
        source="test",
        raw_description="Lead engineering teams.",
        evaluation=ScoutEvaluation(
            score=85,
            detected_language="en",
            location_modality_details="Remote",
            job_key_extract="EM role",
            match_reasons=["a", "b", "c"],
            red_flags=[],
            decision="found",
        ),
    )
    # Seed directly in `applied` state (bypasses the transition graph on purpose).
    with sqlite3.connect(db.db_path) as conn:
        conn.execute("UPDATE applications SET status = 'applied' WHERE id = ?", (app_id,))
        conn.commit()

    workspace = MagicMock()
    workspace.get_free_interview_slots.return_value = [
        "Lunes 10:00", "Martes 11:00", "Miércoles 15:00",
    ]
    workspace.create_gmail_draft.return_value = "draft-123"
    agent = InboxAgent(db, StubGeminiBrain(config), {}, config, workspace)
    return db, agent, workspace, app_id


def test_interview_email_walks_through_replied_to_interview_and_drafts(env):
    db, agent, workspace, app_id = env
    mail = {
        "sender": "recruiter@acme.com",
        "subject": "Invitación a entrevista - Acme",
        "body": "Hola, queremos coordinar una entrevista con vos.",
        "thread_id": "t-1",
    }

    events = asyncio.run(agent.run(injected_emails=[mail]))

    # Real behaviour: the agent targets `interview`; the graph forces a pass through `replied`.
    assert db.get_by_id(app_id)["status"] == "interview"
    assert events["interviews"] == [app_id]

    history = db.get_transition_history(app_id)
    assert [(h["from_status"], h["to_status"]) for h in history] == [
        ("applied", "replied"),
        ("replied", "interview"),
    ]

    workspace.create_gmail_draft.assert_called_once()
    kwargs = workspace.create_gmail_draft.call_args.kwargs
    assert kwargs["to_email"] == "recruiter@acme.com"
    assert kwargs["thread_id"] == "t-1"
    assert kwargs["body_text"]
