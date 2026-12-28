"""Who needs a parent's permission, and giving it without an account or by the student's tick."""

from datetime import date

import pytest
from sqlalchemy import select, update

from app.sessions.models import QuestionSession, SafetyFlag
from app.students.consent import age_on
from app.students.models import ConsentLink, ParentConsent, Student
from tests.reports.conftest import PASSWORD, bearer, family  # noqa: F401  (fixture)
from tests.safety.conftest import make_admin
from tests.sessions.conftest import sign_in_new_student, signed_out_client

QUESTION = {"question": "What is 3/4 of 64?"}
YES = {"agree": True, "name": "Nadia", "contact": "+880 1711-000000"}


def born(age: int) -> str:
    """A date of birth that makes someone this old today, whenever the test runs."""
    return date(date.today().year - age, 1, 1).isoformat()


@pytest.fixture
def client(db_factory):
    return signed_out_client(db_factory, need_consent=True)


@pytest.fixture
def tick_client(db_factory):
    return signed_out_client(db_factory, need_consent=True, teen_consent="student_tick")


def _student(client, age=15) -> dict:
    return sign_in_new_student(client, date_of_birth=born(age))


def _me(client, student) -> dict:
    return client.get("/students/me", headers=student).json()


def _can_ask(client, student) -> bool:
    r = client.post("/sessions", json=QUESTION, headers=student)
    assert r.status_code in (201, 403), r.text
    return r.status_code == 201


def _link(client, student) -> str:
    r = client.post("/students/me/consent-link", headers=student)
    assert r.status_code == 201, r.text
    return f"/consents/links/{r.json()['token']}"


def _agree(client, student, body=YES) -> str:
    """Returns the url of the parent's private page."""
    r = client.post(_link(client, student), json=body)
    assert r.status_code == 200, r.text
    return f"/consents/given/{r.json()['manage_token']}"


def test_age_changes_on_the_birthday():
    assert age_on(date(2008, 12, 29), date(2026, 12, 28)) == 17
    assert age_on(date(2008, 12, 28), date(2026, 12, 28)) == 18
    assert age_on(date(2008, 2, 29), date(2026, 2, 28)) == 17


def test_sign_up_needs_a_believable_date_of_birth(client):
    body = {"display_name": "A", "grade": 8, "board": "cambridge", "username": "abc"}
    body["password"] = PASSWORD
    for extra in ({}, {"date_of_birth": born(1)}, {"date_of_birth": "1900-01-01"}):
        assert client.post("/students/register", json={**body, **extra}).status_code == 422


def _make_adult(db_factory) -> None:
    """Grade 11 isn't offered at sign-up yet, so this can't happen in the app today."""
    with db_factory() as db:
        db.execute(update(Student).values(date_of_birth=date.fromisoformat(born(18)), grade=11))
        db.commit()


def test_claiming_to_be_18_in_a_school_grade_changes_nothing(client, tick_client):
    student = _student(client, age=18)
    assert _me(client, student)["permission"] == "needs_parent" and not _can_ask(client, student)
    assert _me(tick_client, student)["permission"] == "needs_tick"


def test_the_parent_sees_the_age_and_can_correct_it(client, tick_client):
    student = _student(client, age=15)
    url = _link(client, student)
    assert client.get(url).json()["age"] == 15

    client.post(url, json={**YES, "date_of_birth": born(12)})

    assert _me(client, student)["date_of_birth"] == born(12)
    assert _can_ask(client, student)


def test_students_cannot_edit_their_date_of_birth(client):
    student = _student(client, age=15)
    client.patch("/students/me", json={"date_of_birth": born(30)}, headers=student)
    assert _me(client, student)["date_of_birth"] == born(15)


def test_an_adult_needs_nobody(client, db_factory):
    student = _student(client)
    _make_adult(db_factory)
    assert _me(client, student)["permission"] == "not_needed"
    assert _can_ask(client, student)
    assert client.post("/students/me/consent-link", headers=student).status_code == 409


def test_a_parent_agrees_through_the_link_without_an_account(client, db_factory):
    student = _student(client)
    assert _me(client, student)["permission"] == "needs_parent" and not _can_ask(client, student)
    url = _link(client, student)
    assert client.get(url).json()["student_name"] == "Test student"

    r = client.post(url, json=YES)

    assert r.status_code == 200 and r.json()["manage_token"]
    assert _me(client, student)["permission"] == "given" and _can_ask(client, student)
    assert client.get(url).status_code == 410
    assert client.post(url, json=YES).status_code == 410
    with db_factory() as db:
        consent = db.scalar(select(ParentConsent))
        assert (consent.method, consent.given_by_name) == ("parent_link", "Nadia")
        assert consent.given_by_user_id is None


def test_what_the_parent_page_returns_has_nothing_about_the_work(client):
    student = _student(client)
    page = _agree(client, student)
    assert _can_ask(client, student)
    assert set(client.get(page).json()) == {"student_name", "given_at", "active", "deletion_due"}


@pytest.mark.parametrize(
    "bad", [{}, {"name": " "}, {"contact": "nadia"}, {"contact": "12345"}, {"contact": "a@b"}]
)
def test_agreeing_needs_a_name_and_a_way_to_reach_them(client, bad):
    student = _student(client)
    body = {**YES, **bad} if bad else {"agree": True}
    assert client.post(_link(client, student), json=body).status_code == 422
    assert not _can_ask(client, student)


def test_a_parent_can_disagree_and_later_agree_on_a_new_link(client):
    student = _student(client)
    earlier, url = _link(client, student), _link(client, student)

    r = client.post(url, json={"agree": False})

    assert r.status_code == 200 and r.json()["manage_token"] is None
    me = _me(client, student)
    assert (me["permission"], me["parent_refused"]) == ("needs_parent", True)
    assert not _can_ask(client, student)
    assert client.post(earlier, json=YES).status_code == 410  # one answer uses up every link

    _agree(client, student)
    assert _me(client, student)["parent_refused"] is False and _can_ask(client, student)


def test_expired_and_unknown_links(client, db_factory):
    url = _link(client, _student(client))
    with db_factory() as db:
        db.execute(update(ConsentLink).values(expires_at=ConsentLink.created_at))
        db.commit()
    assert client.get(url).status_code == 410
    assert client.post("/consents/links/nope", json=YES).status_code == 404
    assert client.get("/consents/given/nope").status_code == 404


def test_the_parent_can_withdraw_from_their_page(client):
    student = _student(client)
    page = _agree(client, student)

    assert client.delete(page).json()["active"] is False

    assert not _can_ask(client, student) and _me(client, student)["parent_refused"]
    _agree(client, student, {**YES, "name": "Karim"})
    assert client.delete(page).status_code == 410  # the newer answer isn't theirs to undo
    assert _can_ask(client, student)


def test_the_parent_can_delete_the_account_and_undo_it(client):
    student = _student(client)
    page = _agree(client, student)

    assert client.post(f"{page}/deletion").json()["deletion_due"]
    assert client.get("/students/me", headers=student).status_code == 401
    assert client.delete(f"{page}/deletion").json()["deletion_due"] is None
    assert client.get("/students/me", headers=student).status_code == 200


def test_the_parent_page_ends_for_adults(client, db_factory):
    page = _agree(client, _student(client))
    _make_adult(db_factory)
    assert client.get(page).status_code == 410
    assert client.post(f"{page}/deletion").status_code == 410


def test_accounts_from_before_the_question_are_asked_once(client, db_factory):
    student = _student(client)
    with db_factory() as db:
        db.execute(update(Student).values(date_of_birth=None))
        db.commit()
    assert _me(client, student)["permission"] == "needs_birth_date" and not _can_ask(
        client, student
    )

    url = "/students/me/birth-date"
    r = client.put(url, json={"date_of_birth": born(15)}, headers=student)
    assert r.json()["permission"] == "needs_parent"
    again = client.put(url, json={"date_of_birth": born(30)}, headers=student)
    assert again.status_code == 409 and not _can_ask(client, student)


TICK = {"has_permission": True}


def test_teens_can_tick_only_where_the_setting_allows_it(client, tick_client):
    teen = _student(client)
    r = client.put("/students/me/consent", json=TICK, headers=teen)
    assert r.status_code == 409 and not _can_ask(client, teen)

    assert _me(tick_client, teen)["permission"] == "needs_tick"
    r = tick_client.put("/students/me/consent", json=TICK, headers=teen)
    assert r.json()["permission"] == "given" and _can_ask(tick_client, teen)

    # switching the setting back asks for the parent again
    assert _me(client, teen)["permission"] == "needs_parent"


def test_under_13s_always_need_the_parent(tick_client):
    child = _student(tick_client, age=12)
    assert _me(tick_client, child)["permission"] == "needs_parent"
    assert tick_client.put("/students/me/consent", json=TICK, headers=child).status_code == 409
    _agree(tick_client, child)
    assert _can_ask(tick_client, child)


def test_a_tick_cannot_overrule_a_parent_who_said_no(family):  # noqa: F811
    client, parent, kid, child = family(need_consent=True, teen_consent="student_tick")
    client.delete(f"/parents/me/children/{child}/consent", headers=parent)
    assert _me(client, kid)["permission"] == "needs_parent"
    assert client.put("/students/me/consent", json=TICK, headers=kid).status_code == 409


def test_a_linked_parents_agreement_replaces_the_tick(tick_client, db_factory):
    client, student = tick_client, _student(tick_client)
    client.put("/students/me/consent", json=TICK, headers=student)
    body = {"display_name": "Nadia", "email": "nadia@example.com", "password": PASSWORD}
    parent = bearer(client.post("/parents/register", json=body))
    token = client.post("/invites", headers=student).json()["token"]
    child = client.post(f"/invites/{token}/accept", headers=parent).json()["student_id"]
    client.put(f"/parents/me/children/{child}/consent", headers=parent)
    with db_factory() as db:
        rows = db.scalars(select(ParentConsent).order_by(ParentConsent.id)).all()
        assert [(r.method, r.withdrawn_at is None) for r in rows] == [
            ("student_tick", False),
            ("parent_account", True),
        ]


def test_an_invite_asks_for_permission_only_when_it_is_missing(client):
    student = _student(client)
    invite = client.post("/invites", headers=student).json()["token"]
    assert client.get(f"/invites/{invite}").json()["needs_consent"] is True
    _agree(client, student)
    assert client.get(f"/invites/{invite}").json()["needs_consent"] is False


def test_a_linked_parent_cannot_delete_an_adults_account(family, db_factory):  # noqa: F811
    client, parent, kid, child = family()
    _make_adult(db_factory)
    url = f"/parents/me/children/{child}/deletion"
    assert client.post(url, json={"password": PASSWORD}, headers=parent).status_code == 403
    client.post("/students/me/deletion", json={"password": PASSWORD}, headers=kid)
    assert client.delete(url, headers=parent).status_code == 403


def test_staff_see_who_to_contact_about_a_flag(client, db_factory):
    student = _student(client)
    _agree(client, student)
    client.post("/sessions", json=QUESTION, headers=student)
    with db_factory() as db:
        s = db.scalar(select(QuestionSession))
        db.add(SafetyFlag(session_id=s.id, turn_id=s.turns[0].id, student_id=s.student_id))
        db.commit()
    make_admin(db_factory)
    login = {"login": "admin@example.com", "password": PASSWORD}
    admin = bearer(client.post("/auth/login", json=login))
    flag = client.get("/admin/safety-flags", headers=admin).json()["items"][0]["id"]
    detail = client.get(f"/admin/safety-flags/{flag}", headers=admin).json()
    assert detail["permission_from"] == {"name": "Nadia", "contact": "+880 1711-000000"}
