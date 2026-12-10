from sqlalchemy import func, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.models import Feedback


def test_feedback_is_persisted_without_echoing_submitted_details(client, session_factory):
    response = client.post(
        "/api/feedback",
        json={
            "name": "  Test visitor  ",
            "email": "visitor@example.com",
            "message": "  The comparison page is helpful.  ",
        },
    )

    assert response.status_code == 201
    payload = response.json()
    assert payload["status"] == "received"
    assert payload["message"] == "Thank you. Your feedback has been received."
    assert "name" not in payload
    assert "email" not in payload

    session = session_factory()
    try:
        feedback = session.get(Feedback, payload["feedback_id"])
        assert feedback is not None
        assert feedback.name == "Test visitor"
        assert feedback.email == "visitor@example.com"
        assert feedback.message == "The comparison page is helpful."
        assert feedback.created_at is not None
    finally:
        session.close()


def test_feedback_accepts_omitted_optional_contact_fields(client, session_factory):
    response = client.post("/api/feedback", json={"message": "Useful site"})

    assert response.status_code == 201
    session = session_factory()
    try:
        feedback = session.get(Feedback, response.json()["feedback_id"])
        assert feedback is not None
        assert feedback.name is None
        assert feedback.email is None
    finally:
        session.close()


def test_feedback_rejects_invalid_input_without_persisting(client, session_factory):
    invalid_payloads = [
        {"message": "   "},
        {"email": "not-an-email", "message": "Useful site"},
        {"message": "x" * 2001},
        {"name": "x" * 121, "message": "Useful site"},
    ]

    for payload in invalid_payloads:
        response = client.post("/api/feedback", json=payload)
        assert response.status_code == 422

    session = session_factory()
    try:
        assert session.scalar(select(func.count(Feedback.id))) == 0
    finally:
        session.close()


def test_feedback_database_error_rolls_back_and_returns_generic_error(
    client, monkeypatch
):
    def fail_commit(_session: Session) -> None:
        raise SQLAlchemyError("database credentials must not be exposed")

    monkeypatch.setattr(Session, "commit", fail_commit)
    response = client.post("/api/feedback", json={"message": "Useful site"})

    assert response.status_code == 500
    assert response.json()["detail"] == "Unable to save feedback right now."
    assert "credentials" not in response.text
