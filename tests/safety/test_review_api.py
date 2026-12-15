"""Admin review of safety flags: who can see them, the queue, and marking one reviewed."""

import pytest
from sqlalchemy import select

from app.accounts.create_admin import create_admin
from app.accounts.models import Role, User
from app.accounts.service import LoginTaken
from app.sessions.models import SafetyFlag


def _flag_id(client, admin) -> int:
    r = client.get("/admin/safety-flags", headers=admin)
    assert r.status_code == 200, r.text
    return r.json()["items"][0]["id"]


def test_only_admins_can_see_flags(flagged):
    client, admin, parent, kid, *_ = flagged
    assert client.get("/admin/safety-flags").status_code == 401
    assert client.get("/admin/safety-flags", headers=parent).status_code == 403
    assert client.get("/admin/safety-flags", headers=kid).status_code == 403
    fid = _flag_id(client, admin)
    for who in (parent, kid):
        assert client.get(f"/admin/safety-flags/{fid}", headers=who).status_code == 403
        r = client.post(
            f"/admin/safety-flags/{fid}/review", json={"outcome": "monitor"}, headers=who
        )
        assert r.status_code == 403


def test_queue_lists_unreviewed_flags_with_context(flagged):
    client, admin, _, _, child_id, sid = flagged
    r = client.get("/admin/safety-flags", headers=admin)
    page = r.json()
    assert page["total"] == 1
    item = page["items"][0]
    assert item["session_id"] == sid
    assert item["student"] == {
        "id": child_id,
        "display_name": "Rafi",
        "grade": 7,
        "login": "rafi_7",
    }
    assert item["question"] == "What is 3/4 of 64?"
    assert item["student_input"] == "my brother hits me"
    assert item["tutor_message"]
    assert item["reviewed_at"] is None and item["outcome"] is None


def test_flag_detail_shows_the_whole_session_and_the_parents(flagged):
    client, admin, *_ = flagged
    fid = _flag_id(client, admin)
    r = client.get(f"/admin/safety-flags/{fid}", headers=admin)
    assert r.status_code == 200, r.text
    d = r.json()
    assert [t["action"] for t in d["turns"]] == ["start", "explain"]
    assert d["flagged_position"] == 1
    assert d["turns"][1]["student_input"] == "my brother hits me"
    assert d["turns"][1]["reply"]["flags"]["safety_concern"] is True
    assert d["parents"] == [{"display_name": "Nadia", "email": "nadia@example.com"}]
    assert d["review_note"] is None and d["reviewed_by"] is None


def test_unknown_flag_is_404(flagged):
    client, admin, *_ = flagged
    assert client.get("/admin/safety-flags/999999", headers=admin).status_code == 404
    r = client.post("/admin/safety-flags/999999/review", json={"outcome": "monitor"}, headers=admin)
    assert r.status_code == 404


def test_review_records_outcome_note_and_reviewer_once(flagged, db_factory):
    client, admin, *_ = flagged
    fid = _flag_id(client, admin)
    r = client.post(
        f"/admin/safety-flags/{fid}/review",
        json={"outcome": "contact_parent", "note": "  Called Nadia, she knows.  "},
        headers=admin,
    )
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["outcome"] == "contact_parent"
    assert d["review_note"] == "Called Nadia, she knows."
    assert d["reviewed_by"] == "admin@example.com" and d["reviewed_at"]

    again = client.post(
        f"/admin/safety-flags/{fid}/review", json={"outcome": "false_alarm"}, headers=admin
    )
    assert again.status_code == 409
    with db_factory() as db:
        assert db.get(SafetyFlag, fid).outcome == "contact_parent"


def test_reviewed_flags_leave_the_queue(flagged):
    client, admin, *_ = flagged
    fid = _flag_id(client, admin)
    client.post(f"/admin/safety-flags/{fid}/review", json={"outcome": "monitor"}, headers=admin)

    assert client.get("/admin/safety-flags", headers=admin).json() == {"total": 0, "items": []}
    done = client.get("/admin/safety-flags?reviewed=true", headers=admin).json()
    assert done["total"] == 1 and done["items"][0]["outcome"] == "monitor"


def test_review_needs_a_known_outcome(flagged):
    client, admin, *_ = flagged
    fid = _flag_id(client, admin)
    for body in ({}, {"outcome": "ignore"}, {"outcome": "monitor", "note": "x" * 4001}):
        r = client.post(f"/admin/safety-flags/{fid}/review", json=body, headers=admin)
        assert r.status_code == 422, body


def test_parent_view_still_hides_the_flagged_turn(flagged):
    """Reviewing doesn't change what the parent sees."""
    client, admin, parent, _, child_id, sid = flagged
    fid = _flag_id(client, admin)
    client.post(f"/admin/safety-flags/{fid}/review", json={"outcome": "false_alarm"}, headers=admin)
    r = client.get(f"/parents/me/children/{child_id}/sessions/{sid}", headers=parent)
    assert r.status_code == 200, r.text
    assert [t["action"] for t in r.json()["turns"]] == ["start"]


def test_admin_cannot_use_student_or_parent_routes(flagged):
    client, admin, *_ = flagged
    assert client.post("/sessions", json={"question": "1+1"}, headers=admin).status_code == 403
    assert client.get("/parents/me", headers=admin).status_code == 403
    assert client.post("/invites", headers=admin).status_code == 404  # no profile to link


def test_create_admin_command(db_factory, monkeypatch):
    monkeypatch.setattr("app.accounts.create_admin.get_sessionmaker", lambda: db_factory)
    create_admin("  Staff@Example.com ", "long-enough-pw")
    with db_factory() as db:
        user = db.scalar(select(User).where(User.email == "staff@example.com"))
        assert user is not None and user.role == Role.ADMIN
    with pytest.raises(LoginTaken):
        create_admin("staff@example.com", "long-enough-pw")
    with pytest.raises(ValueError):
        create_admin("other@example.com", "short")
