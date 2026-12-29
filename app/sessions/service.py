"""Question sessions: the server keeps the question, attempts, hints and replies, and decides
which tutor step each student action gets (see ladder.py).

Two modes, chosen by the student. Solve: one problem, worked through with the hint ladder.
Learn: a conversation that explains a topic, with no tries or solutions. A topic sent to Solve
gets a short pointer to Learn (flags.learn_instead) instead of a nudge; a problem typed into
Learn gets the ideas behind it explained, never solved, plus an offer of Solve
(flags.homework_problem). See "Learn mode" in the tutor policy."""

from __future__ import annotations

import uuid
from collections.abc import Callable
from concurrent.futures import Future, ThreadPoolExecutor
from datetime import datetime
from typing import TYPE_CHECKING
from zoneinfo import ZoneInfo

from sqlalchemy import func, select
from sqlalchemy.orm import Session, object_session

from tutor_core.guard import AnswerKey
from tutor_core.learn import learn_message
from tutor_core.usage import UsageMeter

from ..students.models import Student
from ..tutoring.service import TurnResult, Tutor, TutorError
from ..usage.repository import UsageRepository
from .ladder import LadderRules, can_request_solution, follow_up_after_wrong_answer
from .models import QuestionSession, SafetyFlag, SessionMode, SessionTurn
from .schemas import ActionRequest, SessionDetail, SessionSummary, StartSessionRequest, TurnView

if TYPE_CHECKING:
    from ..usage.models import LLMCall


class SessionNotFound(Exception):
    pass


OnText = Callable[[str], None]  # gets each new piece of a reply's message as it's written


class ActionNotAllowed(Exception):
    """The ladder doesn't allow this action now. The message is safe to show the client."""


class PhotoReadNotFound(Exception):
    """photo_read_id isn't this student's unused photo reading. Safe to show the client."""


class DailyLimitReached(Exception):
    """The student has started DAILY_QUESTION_LIMIT questions today. Safe to show the client."""


def questions_today(db: Session, student: Student, timezone: str) -> int:
    """Sessions the student started since midnight in `timezone`."""
    midnight = datetime.now(ZoneInfo(timezone)).replace(hour=0, minute=0, second=0, microsecond=0)
    return db.scalar(
        select(func.count())
        .select_from(QuestionSession)
        .where(QuestionSession.student_id == student.id, QuestionSession.created_at >= midnight)
    )


def check_daily_limit(db: Session, student: Student, limit: int, timezone: str) -> None:
    """Raises DailyLimitReached. limit 0 = no limit."""
    if limit and questions_today(db, student, timezone) >= limit:
        raise DailyLimitReached(
            f"You've asked {limit} questions today, which is the most for one day. "
            "Come back tomorrow for more!"
        )


def start_session(
    db: Session,
    tutor: Tutor,
    student: Student,
    data: StartSessionRequest,
    on_text: OnText | None = None,
) -> QuestionSession:
    """Raises SessionNotFound if from_session_id isn't one of the student's sessions, and
    PhotoReadNotFound if photo_read_id isn't this student's unused photo reading.
    on_text: show a Learn chat's opening reply while it is written (see Tutor.step)."""
    source = get_session(db, data.from_session_id, student) if data.from_session_id else None
    photo_read = None
    if data.photo_read_id is not None:
        photo_read = UsageRepository(db).unclaimed_call(
            data.photo_read_id, student_id=student.id, purpose="read_photo"
        )
        if photo_read is None:
            raise PhotoReadNotFound("That photo has already been used. Please send it again.")
    tutor = tutor.with_meter(UsageMeter())
    mode = SessionMode(data.mode)  # the student's choice: no model call picks it
    return _start(
        db,
        tutor,
        student,
        data.question,
        data.subject,
        mode,
        source,
        photo_read=photo_read,
        on_text=on_text,
    )


def start_practice(
    db: Session, tutor: Tutor, student: Student, session_id: uuid.UUID
) -> QuestionSession:
    """Learn -> Solve: the tutor writes one practice problem on the Learn chat's topic, which
    starts a new Solve session (the hint ladder as usual)."""
    source = get_session(db, session_id, student)
    if source.mode != SessionMode.LEARN:
        raise ActionNotAllowed("practice problems come from a Learn chat")
    tutor = tutor.with_meter(UsageMeter())
    try:
        made = tutor.step(
            _learn_history(source, "Please give me one practice problem on this to try."),
            grade=source.grade,
            step="practice",
            board=source.board,
            subject=source.subject,
            interests=source.interests,
            language=source.language,
        )
        problem = (made.reply.check_question or "").strip()
        if not problem:
            raise TutorError("model returned invalid output")
    except TutorError:
        _save_failed_usage(db, tutor, student.id, session_id=source.id)
        raise
    # the tutor just wrote this problem, so it needs no nudge: the practice reply opens the
    # session, and the switch waits on one model call instead of two (the answer key for the
    # leak guard is made alongside the student's first action, see _run)
    made.reply.message = PRACTICE_OPENING
    made.reply.check_question = None
    return _start(
        db, tutor, student, problem, source.subject, SessionMode.SOLVE, source, opening=made
    )


def start_learning(
    db: Session,
    tutor: Tutor,
    student: Student,
    session_id: uuid.UUID,
    on_text: OnText | None = None,
) -> QuestionSession:
    """Solve -> Learn: a Learn chat about the topic of a Solve question. The tutor gets the
    question as context but is told not to solve it, so this can't get round the ladder."""
    source = get_session(db, session_id, student)
    if source.mode != SessionMode.SOLVE:
        raise ActionNotAllowed("this is already a Learn chat")
    existing = other_mode_session_id(source)
    if existing is not None:  # this question already has a Learn chat: reopen it, no new call
        return get_session(db, existing, student)
    tutor = tutor.with_meter(UsageMeter())
    if source.learn_instead:  # it was a topic all along: carry it over as the opening message
        return _start(
            db,
            tutor,
            student,
            source.question,
            source.subject,
            SessionMode.LEARN,
            source,
            on_text=on_text,
        )
    # the Solve question's key is already made: the opening reply is checked against it for a
    # leak, so no new answer key call is needed (it added about 2 s to every switch)
    known = (
        AnswerKey(source.answer_key, source.answer_kind, source.answer_key_status)
        if source.answer_key_status is not None
        else None
    )
    tags = (
        list(dict.fromkeys(source.turns[0].reply.get("objective_tags") or []))
        if source.turns
        else []
    )
    opening = (
        f"Can you teach me about {_join(tags[:3])}?"
        if tags
        else "Can you teach me the ideas behind this question?"
    )
    context = (
        f"{opening}\n\n(For the tutor: the student was working on this problem in Solve mode: "
        f"{source.question}\nTeach the general ideas behind it, with your own examples. Don't "
        "solve that problem or start it: they go back to Solve for it.)"
    )
    return _start(
        db,
        tutor,
        student,
        opening,
        source.subject,
        SessionMode.LEARN,
        source,
        first=context,
        known_key=known,
        on_text=on_text,
    )


def _join(items: list[str]) -> str:
    return items[0] if len(items) == 1 else ", ".join(items[:-1]) + " and " + items[-1]


def _start(
    db: Session,
    tutor: Tutor,
    student: Student,
    question: str,
    subject: str,
    mode: SessionMode,
    source: QuestionSession | None,
    *,
    first: str | None = None,
    photo_read: LLMCall | None = None,
    opening: TurnResult | None = None,
    known_key: AnswerKey | None = None,
    on_text: OnText | None = None,
) -> QuestionSession:
    """tutor must already have a meter. first: the model's message for the opening Learn reply,
    if it isn't just the question. opening: a Solve session's first reply, already made (a
    practice problem), instead of a nudge. known_key: a Learn chat about a Solve question: that
    question's answer key, to check the opening reply against."""
    # a copy of the profile, so old sessions keep the grade they were asked at
    qs = QuestionSession(
        id=uuid.uuid4(),  # set now, so usage rows can point at it before the first flush
        student_id=student.id,
        subject=subject,
        mode=mode,
        grade=student.grade,
        board=student.board,
        question=question,
        language=student.language,
        interests=student.interests,
        status="open",
        attempts_used=0,
        hints_given=0,
        from_session_id=source.id if source else None,
        from_photo=photo_read is not None,
    )
    db.add(qs)
    if photo_read is not None:
        photo_read.session_id = qs.id  # so the read counts in this question's cost
    key = None
    try:
        if mode == SessionMode.LEARN:
            first_turn = _run(
                qs,
                tutor,
                action="start",
                student_input=None,
                step="learn",
                message=first or question,
                answer_key=known_key,
                question=source.question if known_key is not None and source else None,
                on_text=on_text,
                # opened from a Solve question: that question's key checks the text as it comes
                opening_problem_checked=known_key is not None,
            )
        elif opening is not None:
            first_turn = _record(
                qs, tutor, action="start", student_input=None, step="practice", result=opening
            )
        else:
            with ThreadPoolExecutor(max_workers=1) as pool:
                if tutor.guard_hints:  # made alongside the nudge, so it adds no wait usually
                    key = pool.submit(tutor.make_answer_key, question)
                first_turn = _run(
                    qs,
                    tutor,
                    action="start",
                    student_input=None,
                    step="nudge",
                    message=question,
                    answer_key=key,
                )
    except TutorError:
        _save_failed_usage(db, tutor, student.id, session_id=None)
        raise
    if key is not None:
        k = key.result()
        qs.answer_key, qs.answer_kind, qs.answer_key_status = k.answer, k.kind, k.status
    _save_usage(qs, tutor, first_turn)  # the answer key call, if it finished after the nudge
    db.commit()
    return qs


def get_session(db: Session, session_id: uuid.UUID, student: Student) -> QuestionSession:
    """Another student's session is "not found" too, so ids can't be probed."""
    qs = db.get(QuestionSession, session_id)
    if qs is None or qs.student_id != student.id:
        raise SessionNotFound(session_id)
    return qs


def list_sessions(db: Session, student: Student) -> list[QuestionSession]:
    """The student's own sessions, newest first."""
    return list(
        db.scalars(
            select(QuestionSession)
            .where(QuestionSession.student_id == student.id)
            .order_by(QuestionSession.created_at.desc(), QuestionSession.id)
        )
    )


def take_action(
    db: Session,
    tutor: Tutor,
    rules: LadderRules,
    student: Student,
    session_id: uuid.UUID,
    action: ActionRequest,
    on_text: OnText | None = None,
) -> tuple[QuestionSession, list[SessionTurn]]:
    """Runs the tutor step(s) for one student action. Commits only at the end: if a model call
    fails, the request's database session closes uncommitted, nothing is saved, and the student
    can simply retry. The row lock stops two actions racing on one session."""
    qs = db.get(QuestionSession, session_id, with_for_update=True)
    if qs is None or qs.student_id != student.id:
        raise SessionNotFound(session_id)
    if qs.mode == SessionMode.LEARN and action.type not in ("message", "explain"):
        raise ActionNotAllowed("this is a Learn chat: just type your next question or reply")
    if qs.mode == SessionMode.SOLVE and action.type == "message":
        raise ActionNotAllowed("this question is in Solve mode: send an answer or ask for a hint")
    if qs.learn_instead:
        raise ActionNotAllowed("this isn't a problem to solve: switch to Learn to explore it")
    if action.type != "explain" and qs.status != "open":
        raise ActionNotAllowed(f"this question is finished ({qs.status}); start a new session")
    if rules.max_turns and len(qs.turns) >= rules.max_turns:
        raise ActionNotAllowed("this question has reached its message limit; start a new session")

    tutor = tutor.with_meter(UsageMeter())
    try:
        new = _act(qs, tutor, rules, action, on_text)
    except TutorError:
        _save_failed_usage(db, tutor, student.id, session_id=qs.id)
        raise
    db.commit()
    return qs, new


def _act(
    qs: QuestionSession,
    tutor: Tutor,
    rules: LadderRules,
    action: ActionRequest,
    on_text: OnText | None = None,
) -> list[SessionTurn]:
    new: list[SessionTurn] = []
    if action.type == "message":  # Learn
        new.append(
            _run(
                qs,
                tutor,
                action="message",
                student_input=action.text,
                step="learn",
                message=_learn_history(qs, action.text),
                check_due=check_due(qs),
                on_text=on_text,
            )
        )

    elif action.type == "hint":
        new.append(
            _run(
                qs,
                tutor,
                action="hint",
                student_input=None,
                step="hint",
                message=_with_history(qs, "Please give me the next hint."),
            )
        )
        qs.hints_given += 1

    elif action.type == "solution":
        if not _can_request_solution(qs, rules):
            raise ActionNotAllowed(
                "have a go first: the solution unlocks after "
                f"{rules.solution_after_attempts} attempts, or 1 attempt or correct step "
                f"and {rules.solution_after_hints} hints"
            )
        new.append(
            _run(
                qs,
                tutor,
                action="solution",
                student_input=None,
                step="solution",
                message=_with_history(qs, "Please show me the full solution."),
            )
        )
        qs.status = "solution_shown"

    elif action.type == "answer":
        turn = _run(
            qs,
            tutor,
            action="answer",
            student_input=action.text,
            step="check_feedback",
            message=_with_history(qs, f"My answer: {action.text}"),
        )
        new.append(turn)
        verdict = turn.reply.get("answer_verdict")
        if verdict is None:
            raise TutorError("model returned invalid output")
        # blanks, "idk", random guesses and correct steps on the way don't use up a try
        if verdict in ("correct", "incorrect"):
            qs.attempts_used += 1
        if verdict == "correct":
            qs.status = "solved"
        elif verdict == "incorrect":
            follow = follow_up_after_wrong_answer(rules, qs.attempts_used)
            # the follow-up sees the feedback just given, so it continues from the student's
            # latest attempt instead of starting the method again
            if follow == "hint":
                new.append(
                    _run(
                        qs,
                        tutor,
                        action="hint",
                        student_input=None,
                        step="hint",
                        message=_with_history(qs, AFTER_WRONG_ANSWER),
                    )
                )
                qs.hints_given += 1
            elif follow == "solution":
                new.append(
                    _run(
                        qs,
                        tutor,
                        action="solution",
                        student_input=None,
                        step="solution",
                        message=_with_history(qs, "Please show me the full solution."),
                    )
                )
                qs.status = "solution_shown"

    elif action.type == "explain":
        last = qs.turns[-1].reply["message"]
        new.append(
            _run(
                qs,
                tutor,
                action="explain",
                student_input=action.text,
                step="explain_my_way",
                style_request=action.text,
                message=(_learn_history if qs.mode == SessionMode.LEARN else _with_history)(
                    qs,
                    f"Your last explanation:\n{last}\n\n"
                    f"Please explain it differently: {action.text}",
                ),
            )
        )
    return new


def _run(
    qs: QuestionSession,
    tutor: Tutor,
    *,
    action: str,
    student_input: str | None,
    step: str,
    message: str,
    style_request: str = "none",
    answer_key: AnswerKey | Future | None = None,
    check_due: bool = False,
    question: str | None = None,
    on_text: OnText | None = None,
    opening_problem_checked: bool = False,
) -> SessionTurn:
    """question: the problem the guard checks against, if it isn't the session's question."""
    if answer_key is None and qs.answer_key_status is not None:
        answer_key = AnswerKey(qs.answer_key, qs.answer_kind, qs.answer_key_status)
    pool = None
    if answer_key is None and qs.mode == SessionMode.SOLVE and tutor.guard_hints:
        # a session opened without one (a practice problem): make it now, alongside this step
        pool = ThreadPoolExecutor(max_workers=1)
        answer_key = pool.submit(tutor.make_answer_key, qs.question)
    try:
        result = _step(
            qs,
            tutor,
            step,
            message,
            student_input,
            style_request,
            answer_key,
            check_due,
            question,
            on_text,
            opening_problem_checked,
        )
    finally:
        if pool is not None:
            pool.shutdown(wait=True)
    if pool is not None:
        k = answer_key.result()
        qs.answer_key, qs.answer_kind, qs.answer_key_status = k.answer, k.kind, k.status
    return _record(qs, tutor, action=action, student_input=student_input, step=step, result=result)


def _step(
    qs: QuestionSession,
    tutor: Tutor,
    step: str,
    message: str,
    student_input: str | None,
    style_request: str,
    answer_key: AnswerKey | Future | None,
    check_due: bool,
    question: str | None,
    on_text: OnText | None = None,
    opening_problem_checked: bool = False,
) -> TurnResult:
    return tutor.step(
        message,
        grade=qs.grade,
        step=step,
        board=qs.board,
        subject=qs.subject,
        question=question or qs.question,
        answer_key=answer_key,
        student_has_answer=qs.status != "open",
        student_answer=student_input if step == "check_feedback" else None,
        hints_given=qs.hints_given,
        attempts=_attempts_summary(qs),
        interests=qs.interests,
        language=qs.language,
        style_request=style_request,
        check_due=check_due,
        on_text=on_text,
        problem_checked=opening_problem_checked,
    )


def _record(
    qs: QuestionSession,
    tutor: Tutor,
    *,
    action: str,
    student_input: str | None,
    step: str,
    result: TurnResult,
) -> SessionTurn:
    """Saves one tutor reply as the session's next turn, with its flags and model usage."""
    v = result.reply.verification
    turn = SessionTurn(
        position=len(qs.turns),
        action=action,
        student_input=student_input,
        step=step,
        reply=result.reply.model_dump(),
        provider=tutor.provider_name,
        model=tutor.model,
        latency_s=result.latency_s,
        verification=v.status if v else None,
        guard=result.guard,
    )
    qs.turns.append(turn)
    if result.reply.flags.learn_instead and not qs.turns[:-1]:
        qs.learn_instead = True  # only the opening reply decides it
    if result.reply.flags.above_level:
        qs.above_level = True  # stays set: the question is the same for the whole session
    if result.reply.flags.safety_concern:
        # saved in the same commit as the turn, for a human to review
        object_session(qs).add(
            SafetyFlag(turn=turn, session=qs, student_id=qs.student_id, student_input=student_input)
        )
    _save_usage(qs, tutor, turn)
    return turn


def _save_usage(qs: QuestionSession, tutor: Tutor, turn: SessionTurn) -> None:
    """Store the model calls made since the last save, linked to this turn. Saved in the same
    commit as the turn."""
    if tutor.meter is None:
        return
    UsageRepository(object_session(qs)).add_calls(
        tutor.meter.drain(),
        provider=tutor.provider_name,
        student_id=qs.student_id,
        session_id=qs.id,
        turn=turn,
    )


def _save_failed_usage(db: Session, tutor: Tutor, student_id, session_id) -> None:
    """A model call failed, so the action is rolled back (usage rows of its earlier turns
    too), but the calls that did succeed were still paid for: save them all again on their
    own, without a turn."""
    calls = tutor.meter.every() if tutor.meter else []
    db.rollback()
    if calls:
        UsageRepository(db).add_calls(
            calls, provider=tutor.provider_name, student_id=student_id, session_id=session_id
        )
        db.commit()


# the first message of a practice problem the tutor wrote (shown under the problem itself)
PRACTICE_OPENING = (
    "Here's one to try. Have a go: type your answer or working below, or tap Hint if you get stuck."
)
AFTER_WRONG_ANSWER = (
    "That answer wasn't right. Please give me the next hint, starting from "
    "the part of my working that was correct, not from the beginning."
)
HISTORY_TURNS = 8  # most recent turns sent back to the model
HISTORY_CHARS = 600  # per tutor message


def _with_history(qs: QuestionSession, request: str) -> str:
    """The student message for a step after the first: the question, the conversation so far,
    then what the student wants now."""
    lines = []
    for t in qs.turns[-HISTORY_TURNS:]:
        if t.action == "answer":
            lines.append(f"Student answered: {t.student_input}")
        elif t.action == "explain":
            lines.append(f"Student asked for it explained differently: {t.student_input}")
        msg = t.reply["message"]
        if len(msg) > HISTORY_CHARS:
            msg = msg[:HISTORY_CHARS] + " …"
        lines.append(f"Tutor ({t.step}): {msg}")
    history = "\n".join(lines) or "(nothing yet)"
    return f"Question: {qs.question}\n\nConversation so far:\n{history}\n\n{request}"


def _learn_history(qs: QuestionSession, request: str) -> str:
    """The student message for a Learn reply after the first: how the chat opened, the
    conversation so far, then what the student says now."""
    history: list[tuple[str, str]] = []
    for t in qs.turns[-HISTORY_TURNS:]:
        if t.action == "start":
            history.append(("student", qs.question))
        elif t.action == "message":
            history.append(("student", t.student_input))
        elif t.action == "explain":
            history.append(("explain", t.student_input))
        history.append(("tutor", t.reply["message"]))
    return learn_message(qs.question, history, request)


CHECK_EVERY = 3  # Learn: a check question on about one reply in three


def check_due(qs: QuestionSession) -> bool:
    """Whether the next Learn reply should end with an optional check question: when the last
    CHECK_EVERY - 1 replies had none. So never the first reply, then about one reply in three."""
    since = 0
    for t in reversed(qs.turns):
        if t.reply.get("check_question"):
            break
        since += 1
    return since >= CHECK_EVERY - 1


def _attempts_summary(qs: QuestionSession) -> str:
    tries = [
        (t.student_input, t.reply.get("answer_verdict"))
        for t in qs.turns
        if t.action == "answer"
        and t.reply.get("answer_verdict") in ("correct", "correct_step", "incorrect")
    ]
    if not tries:
        return "none yet"
    return "; ".join(
        f"attempt {i}: {text!r} ({verdict})" for i, (text, verdict) in enumerate(tries, 1)
    )


def _can_request_solution(qs: QuestionSession, rules: LadderRules) -> bool:
    # the turns are only read when they can matter, so listing sessions doesn't load them all
    has_correct_step = (
        qs.attempts_used == 0
        and qs.hints_given >= rules.solution_after_hints
        and any(t.reply.get("answer_verdict") == "correct_step" for t in qs.turns)
    )
    return can_request_solution(rules, qs.attempts_used, qs.hints_given, has_correct_step)


def to_summary(qs: QuestionSession, rules: LadderRules) -> SessionSummary:
    solve = qs.mode == SessionMode.SOLVE and not qs.learn_instead
    return SessionSummary(
        id=qs.id,
        mode=qs.mode,
        subject=qs.subject,
        grade=qs.grade,
        question=qs.question,
        status=qs.status,
        attempts_used=qs.attempts_used,
        attempts_left=max(0, rules.max_attempts - qs.attempts_used)
        if solve and qs.status == "open"
        else 0,
        hints_given=qs.hints_given,
        above_level=qs.above_level,
        from_photo=qs.from_photo,
        learn_instead=qs.learn_instead,
        can_request_solution=solve and qs.status == "open" and _can_request_solution(qs, rules),
        from_session_id=qs.from_session_id,
        created_at=qs.created_at,
    )


def to_detail(qs: QuestionSession, rules: LadderRules) -> SessionDetail:
    return SessionDetail(
        **to_summary(qs, rules).model_dump(),
        turns=[TurnView.model_validate(t) for t in _shown_turns(qs)],
        other_mode_session_id=other_mode_session_id(qs),
    )


def _shown_turns(qs: QuestionSession) -> list[SessionTurn]:
    """Every turn, except after a parent set the student's password: they can sign in as the
    student now, and parents never see messages flagged as a safety concern."""
    student = object_session(qs).get(Student, qs.student_id) if qs.student_id else None
    reset_at = student.user.parent_reset_at if student else None
    if reset_at is None:
        return list(qs.turns)
    return [
        t
        for t in qs.turns
        if t.created_at > reset_at or not (t.reply.get("flags") or {}).get("safety_concern")
    ]


def other_mode_session_id(qs: QuestionSession) -> uuid.UUID | None:
    """The chat this one was switched from, if it's in the other mode; otherwise the newest
    chat switched to from this one in the other mode. None: a switch starts a new chat."""
    db = object_session(qs)
    if qs.from_session_id is not None:
        source = db.get(QuestionSession, qs.from_session_id)
        if source is not None and source.mode != qs.mode:
            return source.id
    return db.scalar(
        select(QuestionSession.id)
        .where(
            QuestionSession.from_session_id == qs.id,
            QuestionSession.student_id == qs.student_id,
            QuestionSession.mode != qs.mode,
        )
        .order_by(QuestionSession.created_at.desc())
        .limit(1)
    )
