"""Invite links between existing parent and student accounts."""

from datetime import UTC, datetime, timedelta

from sqlalchemy import select, update

from app.parents.models import LinkInvite, ParentStudent

PASSWORD = "correct-horse-battery"


def _auth(r) -> dict:
    assert r.status_code == 201, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def _parent(client, email="nadia@example.com", name="Nadia") -> dict:
    body = {"display_name": name, "email": email, "password": PASSWORD, "client": "native"}
    return _auth(client.post("/parents/register", json=body))


def _student(client, username="rafi_7", name="Rafi") -> dict:
    body = {
        "display_name": name,
        "grade": 7,
        "date_of_birth": "2013-01-01",
        "board": "edexcel",
        "username": username,
        "password": PASSWORD,
        "client": "native",
    }
    return _auth(client.post("/students/register", json=body))


def _invite(client, auth) -> str:
    r = client.post("/invites", headers=auth)
    assert r.status_code == 201, r.text
    return r.json()["token"]


def test_parent_invites_student_who_accepts(client):
    parent, student = _parent(client), _student(client)
    created = client.post("/invites", headers=parent).json()
    assert created["invitee_role"] == "student"

    preview = client.get(f"/invites/{created['token']}")  # no sign-in needed
    assert preview.status_code == 200
    assert preview.json()["inviter_name"] == "Nadia" and preview.json()["inviter_role"] == "parent"

    r = client.post(f"/invites/{created['token']}/accept", headers=student)
    assert r.status_code == 200, r.text
    assert r.json()["linked_with"] == "Nadia"
    children = client.get("/parents/me/children", headers=parent).json()
    assert [c["display_name"] for c in children] == ["Rafi"]


def test_student_invites_parent_who_accepts(client):
    parent, student = _parent(client), _student(client)
    token = _invite(client, student)

    assert client.get(f"/invites/{token}").json()["invitee_role"] == "parent"
    r = client.post(f"/invites/{token}/accept", headers=parent)

    assert r.status_code == 200 and r.json()["linked_with"] == "Rafi"
    assert len(client.get("/parents/me/children", headers=parent).json()) == 1


def test_invite_works_only_once(client):
    parent = _parent(client)
    token = _invite(client, parent)
    client.post(f"/invites/{token}/accept", headers=_student(client))

    again = client.post(f"/invites/{token}/accept", headers=_student(client, "mim_9", "Mim"))

    assert again.status_code == 410
    assert client.get(f"/invites/{token}").status_code == 410
    assert len(client.get("/parents/me/children", headers=parent).json()) == 1


def test_expired_invite_is_gone(client, db_factory):
    token = _invite(client, _parent(client))
    with db_factory() as db:
        db.execute(update(LinkInvite).values(expires_at=datetime.now(UTC) - timedelta(minutes=1)))
        db.commit()

    assert client.get(f"/invites/{token}").status_code == 410
    assert client.post(f"/invites/{token}/accept", headers=_student(client)).status_code == 410


def test_wrong_role_cannot_accept(client):
    token = _invite(client, _parent(client))
    other_parent = _parent(client, "other@example.com", "Other")

    r = client.post(f"/invites/{token}/accept", headers=other_parent)

    assert r.status_code == 403
    assert client.get(f"/invites/{token}").status_code == 200  # still usable


def test_already_linked_is_a_conflict_and_keeps_the_invite(client, db_factory):
    parent, student = _parent(client), _student(client)
    client.post(f"/invites/{_invite(client, parent)}/accept", headers=student)
    token = _invite(client, student)

    r = client.post(f"/invites/{token}/accept", headers=parent)

    assert r.status_code == 409
    with db_factory() as db:
        assert len(db.scalars(select(ParentStudent)).all()) == 1
        unused = db.scalars(select(LinkInvite).where(LinkInvite.used_at.is_(None))).all()
        assert len(unused) == 1


def test_only_the_hash_is_stored(client, db_factory):
    token = _invite(client, _parent(client))
    with db_factory() as db:
        invite = db.scalar(select(LinkInvite))
    assert invite.token_hash != token and len(invite.token_hash) == 64


def test_unknown_token_and_sign_in_required(client):
    assert client.get("/invites/not-a-real-token").status_code == 404
    student = _student(client)
    assert client.post("/invites/not-a-real-token/accept", headers=student).status_code == 404
    assert client.post("/invites").status_code == 401
    token = _invite(client, _parent(client))
    assert client.post(f"/invites/{token}/accept").status_code == 401
