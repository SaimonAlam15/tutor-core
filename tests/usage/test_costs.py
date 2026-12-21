"""Every model call in a session is saved with its tokens, and admins get a cost report."""

from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from sqlalchemy import select

from app.accounts.models import Role, User
from app.sessions.models import QuestionSession, SessionTurn
from app.students.models import Student
from app.usage.models import LLMCall
from app.usage.repository import UsageRepository
from app.usage.service import UsageService
from tests.fakes import ScriptedProvider
from tests.reports.conftest import PASSWORD, bearer
from tests.safety.conftest import make_admin
from tests.sessions.conftest import sign_in_new_student, signed_out_client
from tutor_core.pricing import DEFAULT_PRICES
from tutor_core.providers.base import Completion, Usage


class PricedProvider(ScriptedProvider):
    """ScriptedProvider that reports usage like a real model, and can fail on one step."""

    model = "gpt-6.1-terra"

    def __init__(self, verdicts=(), fail_on: str | None = None):
        super().__init__(verdicts)
        self.fail_on = fail_on

    def complete_with_usage(self, system, user):
        if self.fail_on and f"**{self.fail_on}**" in system:
            raise RuntimeError("provider down")
        return Completion(self.complete(system, user), Usage(1000, 200, cached_input_tokens=400))


def _calls(db_factory) -> list[LLMCall]:
    with db_factory() as db:
        return list(db.scalars(select(LLMCall).order_by(LLMCall.id)))


def test_each_turns_calls_are_saved_with_the_turn(db_factory):
    client = signed_out_client(db_factory, PricedProvider(), guard_hints=True)
    client.headers.update(sign_in_new_student(client))
    sid = client.post("/sessions", json={"question": "What is 3/4 of 64?"}).json()["id"]
    client.post(f"/sessions/{sid}/actions", json={"type": "hint"})

    calls = _calls(db_factory)
    with db_factory() as db:
        turns = {t.id: t.step for t in db.scalars(select(SessionTurn))}
        student_id = db.scalar(select(QuestionSession.student_id))
    by_turn = sorted((turns[c.turn_id], c.purpose) for c in calls)
    # the Learn/Solve route call comes first; the hidden answer key for the leak guard is
    # made alongside the first nudge
    assert by_turn == [
        ("hint", "hint"),
        ("nudge", "answer_key"),
        ("nudge", "nudge"),
        ("nudge", "route"),
    ]
    for c in calls:
        assert str(c.session_id) == sid and c.student_id == student_id
        assert (c.input_tokens, c.cached_input_tokens, c.output_tokens) == (1000, 400, 200)
        assert c.model == "gpt-6.1-terra" and c.provider == "mock" and not c.tokens_estimated


def test_solution_checks_are_counted_too(db_factory):
    # ScriptedProvider's solution has no SymPy `checkable`, so it is re-solved independently
    client = signed_out_client(db_factory, PricedProvider(["incorrect"] * 3), verify_solutions=True)
    client.headers.update(sign_in_new_student(client))
    sid = client.post("/sessions", json={"question": "What is 3/4 of 64?"}).json()["id"]
    for guess in ("40", "41", "42"):  # the third wrong answer brings the solution
        r = client.post(f"/sessions/{sid}/actions", json={"type": "answer", "text": guess})
        assert r.status_code == 200, r.text
    purposes = [c.purpose for c in _calls(db_factory)]
    assert "solution" in purposes and "second_solve" in purposes


def test_calls_before_a_failure_are_still_saved(db_factory):
    """The nudge fails, so nothing of the session is saved, but the route and answer key
    calls were paid for and are kept, without a session."""
    client = signed_out_client(db_factory, PricedProvider(fail_on="nudge"), guard_hints=True)
    client.headers.update(sign_in_new_student(client))
    r = client.post("/sessions", json={"question": "What is 3/4 of 64?"})
    assert r.status_code == 502
    calls = _calls(db_factory)
    assert [c.purpose for c in calls] == ["route", "answer_key"]
    assert all(c.session_id is None and c.student_id for c in calls)
    with db_factory() as db:
        assert db.scalar(select(QuestionSession)) is None


def test_a_failed_action_keeps_the_session_link(db_factory):
    """A second wrong answer gets feedback and then a hint; the hint fails, so the action is
    rolled back, but its feedback call is kept, linked to the session but no turn."""
    provider = PricedProvider(["incorrect", "incorrect"], fail_on="hint")
    client = signed_out_client(db_factory, provider)
    client.headers.update(sign_in_new_student(client))
    sid = client.post("/sessions", json={"question": "What is 3/4 of 64?"}).json()["id"]
    client.post(f"/sessions/{sid}/actions", json={"type": "answer", "text": "40"})
    r = client.post(f"/sessions/{sid}/actions", json={"type": "answer", "text": "41"})
    assert r.status_code == 502
    calls = _calls(db_factory)
    assert [c.purpose for c in calls] == ["route", "nudge", "check_feedback", "check_feedback"]
    assert calls[3].turn_id is None and str(calls[2].session_id) == sid


# ------------------------------------------------------------------ report


NOW = datetime(2026, 12, 16, 6, 0, tzinfo=UTC)  # noon in Dhaka


@pytest.fixture
def seeded(db_factory):
    """Two students. A: 2 questions today and 1 three days ago. B: 1 question today, plus a
    call on an unpriced model. Every priced call costs $0.0018 (1000 in, 160 out at terra
    rates: $0.001 + $0.0008)."""
    with db_factory() as db:
        students = []
        for name in ("a", "b"):
            u = User(username=f"u_{name}_{uuid4().hex[:6]}", password_hash="x", role=Role.STUDENT)
            db.add(u)
            db.flush()
            s = Student(user_id=u.id, display_name=name, grade=7, board="cambridge")
            db.add(s)
            db.flush()
            students.append(s)

        def question(student, when, n_calls, model="gpt-6.1-terra"):
            qs = QuestionSession(
                student_id=student.id, subject="maths", grade=7, question="q", interests=""
            )
            db.add(qs)
            db.flush()
            for i in range(n_calls):
                db.add(
                    LLMCall(
                        created_at=when,
                        student_id=student.id,
                        session_id=qs.id,
                        purpose="hint" if i else "nudge",
                        provider="openai",
                        model=model,
                        input_tokens=1000,
                        cached_input_tokens=0,
                        output_tokens=160,
                        latency_s=1.0,
                    )
                )

        a, b = students
        question(a, NOW, 2)
        question(a, NOW, 3)
        question(a, NOW - timedelta(days=3), 1)
        question(b, NOW, 4)
        question(b, NOW, 1, model="mystery-model")
        db.commit()
        return a.id, b.id


def test_cost_report_numbers(db_factory, seeded):
    a, b = seeded
    with db_factory() as db:
        r = UsageService(db, UsageRepository(db), DEFAULT_PRICES).cost_report(
            days=30, timezone="Asia/Dhaka", now=NOW
        )
    c = 0.0018
    assert r.calls == 11 and r.students == 2 and r.questions == 5
    assert r.total_cost_usd == pytest.approx(10 * c)
    assert r.unpriced_calls == 1
    # questions cost 2c, 3c, 1c, 4c and 0 (unpriced)
    assert r.per_question.count == 5
    assert r.per_question.median == pytest.approx(2 * c)
    assert r.per_question.max == pytest.approx(4 * c)
    assert r.per_question.p90 == pytest.approx(4 * c)
    # student-days: A today 5c, A three days ago 1c, B today 4c
    assert r.per_student_active_day.count == 3
    assert r.per_student_active_day.mean == pytest.approx(10 * c / 3)
    # both students started within the last 7 days, so each is scaled by 30/7
    assert r.per_student_30_days.max == pytest.approx(6 * c * 30 / 7, abs=1e-6)
    assert [s.student_id for s in r.heaviest_students] == [str(a), str(b)]
    assert r.heaviest_students[0].active_days == 2 and r.heaviest_students[0].questions == 3
    purposes = {p.name: p for p in r.by_purpose}
    assert purposes["nudge"].calls == 5 and purposes["hint"].calls == 6
    assert sum(p.share_of_cost for p in r.by_purpose) == pytest.approx(1, abs=0.01)


def test_window_leaves_out_older_calls(db_factory, seeded):
    with db_factory() as db:
        r = UsageService(db, UsageRepository(db), DEFAULT_PRICES).cost_report(
            days=1, timezone="Asia/Dhaka", now=NOW
        )
    assert r.calls == 10 and r.questions == 4


def test_only_admins_can_read_costs(db_factory, seeded):
    client = signed_out_client(db_factory)
    assert client.get("/admin/usage/costs").status_code == 401
    kid = sign_in_new_student(client)
    assert client.get("/admin/usage/costs", headers=kid).status_code == 403
    make_admin(db_factory)
    admin = bearer(
        client.post("/auth/login", json={"login": "admin@example.com", "password": PASSWORD})
    )
    r = client.get("/admin/usage/costs?days=7", headers=admin)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["days"] == 7 and "per_student_30_days" in body
    assert body["prices_per_million"]["gpt-6.1-terra"]["output"] == 5.0


def test_price_overrides_from_settings(db_factory, seeded):
    client = signed_out_client(
        db_factory, model_prices={"mystery-model": {"input": 1, "output": 5}}
    )
    make_admin(db_factory)
    admin = bearer(
        client.post("/auth/login", json={"login": "admin@example.com", "password": PASSWORD})
    )
    body = client.get("/admin/usage/costs", headers=admin).json()
    assert body["unpriced_calls"] == 0
    assert "gpt-6.1-terra" in body["prices_per_million"]


def test_report_script_prints_a_table(db_factory, seeded, capsys):
    from app.usage.report import render

    with db_factory() as db:
        r = UsageService(db, UsageRepository(db), DEFAULT_PRICES).cost_report(
            days=30, timezone="Asia/Dhaka", now=NOW
        )
    text = render(r)
    assert "per question" in text and "per student, 30 days" in text
    assert "1 calls have no price" in text
