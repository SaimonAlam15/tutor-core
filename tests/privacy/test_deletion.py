"""Deleting accounts: closed at once, recoverable for a while, then purged for good."""

from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import func, select, update

from app.accounts.models import User
from app.core.db import Base
from app.parents.models import Parent
from app.privacy.purge import purge
from app.sessions.models import SafetyFlag
from app.students.models import Student
from app.usage.models import LLMCall
from tests.reports.conftest import PASSWORD, bearer, family  # noqa: F401  (fixture)
from tests.safety.conftest import flagged  # noqa: F401  (fixture)

QUESTION = {"question": "What is 3/4 of 64?"}
CONFIRM = {"password": PASSWORD}
GRACE = 7


def _child_url(child) -> str:
    return f"/parents/me/children/{child}"


def _days_pass(db_factory, days: int) -> None:
    with db_factory() as db:
        db.execute(
            update(User)
            .where(User.deletion_requested_at.is_not(None))
            .values(deletion_requested_at=datetime.now(UTC) - timedelta(days=days))
        )
        db.commit()


def _purge(db_factory, **kwargs):
    with db_factory() as db:
        return purge(db, GRACE, **kwargs)


def _login(client, login="rafi_7"):
    return client.post("/auth/login", json={"login": login, "password": PASSWORD})


def _count(db_factory, model) -> int:
    with db_factory() as db:
        return db.scalar(select(func.count()).select_from(model))


def test_a_parent_deletes_a_childs_account(family, db_factory):  # noqa: F811
    client, parent, kid, child = family(need_consent=True)
    client.post("/sessions", json=QUESTION, headers=kid)

    r = client.post(f"{_child_url(child)}/deletion", json=CONFIRM, headers=parent)

    assert r.status_code == 200, r.text
    due = datetime.fromisoformat(r.json()["deletion_due"])
    assert timedelta(days=6) < due - datetime.now(UTC) <= timedelta(days=GRACE)
    # closed at once: the open session, new sign-ins and refreshing
    assert client.get("/students/me", headers=kid).status_code == 401
    assert client.post("/auth/refresh").status_code == 401
    assert _login(client).status_code == 403
    assert _purge(db_factory).deleted == 0  # not yet

    _days_pass(db_factory, GRACE + 1)
    assert _purge(db_factory, dry_run=True).deleted == 1
    assert _count(db_factory, Student) == 1
    assert _purge(db_factory).deleted == 1

    # everything about the child is gone; the parent and the anonymous token counts stay
    with db_factory() as db:
        kept = {
            t.name
            for t in Base.metadata.sorted_tables
            if db.scalar(select(func.count()).select_from(t))
        }
        assert kept == {"users", "parents", "refresh_tokens", "llm_calls"}
        calls = db.scalars(select(LLMCall)).all()
        assert all(c.student_id is c.session_id is c.turn_id is None for c in calls)
    assert _count(db_factory, User) == _count(db_factory, Parent) == 1
    assert _login(client).status_code == 401


def test_a_parent_can_change_their_mind(family, db_factory):  # noqa: F811
    client, parent, _, child = family()
    client.post(f"{_child_url(child)}/deletion", json=CONFIRM, headers=parent)

    r = client.delete(f"{_child_url(child)}/deletion", headers=parent)

    assert r.status_code == 200 and r.json()["deletion_due"] is None
    assert _login(client).status_code == 200
    _days_pass(db_factory, GRACE + 1)
    assert _purge(db_factory).deleted == 0


def test_deleting_needs_the_right_password(family):  # noqa: F811
    client, parent, kid, child = family(login_max_failures=2)
    url = f"{_child_url(child)}/deletion"
    wrong = {"password": "not-the-password"}
    codes = [client.post(url, json=wrong, headers=parent).status_code for _ in range(3)]
    assert codes == [403, 403, 429]
    assert client.post("/students/me/deletion", json=wrong, headers=kid).status_code == 403
    assert client.get("/students/me", headers=kid).status_code == 200


def test_a_stranger_cannot_delete_or_keep_a_child(family):  # noqa: F811
    client, _, _, child = family()
    body = {"display_name": "Other", "email": "other@example.com", "password": PASSWORD}
    stranger = bearer(client.post("/parents/register", json=body))
    url = f"{_child_url(child)}/deletion"
    assert client.post(url, json=CONFIRM, headers=stranger).status_code == 404
    assert client.delete(url, headers=stranger).status_code == 404


def test_a_student_deletes_their_own_account(family, db_factory):  # noqa: F811
    client, parent, kid, child = family()
    assert client.post("/students/me/deletion", json=CONFIRM, headers=kid).status_code == 200
    assert _login(client).status_code == 403
    # the parent sees it, and could still stop it
    assert client.get(_child_url(child), headers=parent).json()["deletion_due"]
    _days_pass(db_factory, GRACE + 1)
    assert _purge(db_factory).deleted == 1


def test_a_parent_deletes_their_own_account(family, db_factory):  # noqa: F811
    client, parent, kid, _ = family(need_consent=True)
    token = client.post("/invites", headers=parent).json()["token"]

    assert client.post("/parents/me/deletion", json=CONFIRM, headers=parent).status_code == 200

    assert client.get("/parents/me", headers=parent).status_code == 401
    assert client.get(f"/invites/{token}").status_code == 410
    # their consent ends with them, so the child needs another parent's
    assert client.post("/sessions", json=QUESTION, headers=kid).status_code == 403
    _days_pass(db_factory, GRACE + 1)
    assert _purge(db_factory).deleted == 1
    assert _count(db_factory, Student) == 1 and _count(db_factory, Parent) == 0


def test_an_unreviewed_safety_flag_is_erased_on_time_too(flagged, db_factory):  # noqa: F811
    client, admin, parent, _, child, _ = flagged
    client.post(f"{_child_url(child)}/deletion", json=CONFIRM, headers=parent)
    # the parent isn't told about the flag
    assert "flag" not in client.get(_child_url(child), headers=parent).text

    assert _purge(db_factory).deleted == 0
    assert _count(db_factory, SafetyFlag) == 1
    _days_pass(db_factory, GRACE + 1)

    # past its date but not purged yet: gone for the parent, too late to undo
    assert client.get("/parents/me/children", headers=parent).json() == []
    assert client.get(f"{_child_url(child)}/report", headers=parent).status_code == 404
    assert client.delete(f"{_child_url(child)}/deletion", headers=parent).status_code == 404

    dry = _purge(db_factory, dry_run=True)
    assert (dry.deleted, dry.unreviewed) == (1, 1) and _count(db_factory, SafetyFlag) == 1
    done = _purge(db_factory)
    assert (done.deleted, done.unreviewed) == (1, 1) and _count(db_factory, SafetyFlag) == 0


def test_flags_about_to_be_erased_come_first_with_the_date(flagged, db_factory):  # noqa: F811
    client, admin, parent, kid, _, _ = flagged  # Rafi's flag is the older one
    mim = {
        "display_name": "Mim",
        "grade": 9,
        "date_of_birth": "2012-01-01",
        "board": "edexcel",
        "username": "mim_9",
    }
    r = client.post(
        "/parents/me/children", json={**mim, **CONFIRM, "consent": True}, headers=parent
    )
    mim_auth = bearer(_login(client, "mim_9"))
    sid = client.post("/sessions", json=QUESTION, headers=mim_auth).json()["id"]
    text = {"type": "explain", "text": "my brother hits me"}
    client.post(f"/sessions/{sid}/actions", json=text, headers=mim_auth)

    def queue() -> list[tuple[str, bool]]:
        items = client.get("/admin/safety-flags", headers=admin).json()["items"]
        return [(f["student"]["display_name"], f["erased_on"] is not None) for f in items]

    assert queue() == [("Rafi", False), ("Mim", False)]
    due = client.post(f"{_child_url(r.json()['id'])}/deletion", json=CONFIRM, headers=parent)

    assert queue() == [("Mim", True), ("Rafi", False)]
    first = client.get("/admin/safety-flags", headers=admin).json()["items"][0]
    detail = client.get(f"/admin/safety-flags/{first['id']}", headers=admin).json()
    assert detail["erased_on"] == first["erased_on"] == due.json()["deletion_due"]


@pytest.mark.parametrize("days", [-1, 8])
def test_the_waiting_period_keeps_the_notices_promise(days):
    from pydantic import ValidationError

    from app.core.config import Settings

    with pytest.raises(ValidationError):
        Settings(_env_file=None, deletion_grace_days=days)
