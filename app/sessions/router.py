from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from ..core.config import Settings, get_settings
from ..core.db import get_db
from ..students.deps import get_current_student
from ..students.models import Student
from ..tutoring.deps import get_tutor
from ..tutoring.service import Tutor, TutorError
from . import service
from .deps import get_ladder_rules
from .ladder import LadderRules
from .schemas import (
    ActionRequest,
    ActionResponse,
    SessionDetail,
    SessionSummary,
    StartSessionRequest,
    TurnView,
)

router = APIRouter(prefix="/sessions", tags=["sessions"])


@router.post(
    "",
    response_model=SessionDetail,
    status_code=status.HTTP_201_CREATED,
    responses={
        409: {"description": "photo_read_id is not this student's unused photo reading"},
        429: {"description": "Daily question limit reached"},
    },
)
def start(
    data: StartSessionRequest,
    student: Student = Depends(get_current_student),
    db: Session = Depends(get_db),
    tutor: Tutor = Depends(get_tutor),
    rules: LadderRules = Depends(get_ladder_rules),
    settings: Settings = Depends(get_settings),
) -> SessionDetail:
    """Start a session. With mode "auto" the tutor picks Solve (a specific problem: the reply is
    a nudge) or Learn (understanding a topic: the reply explains it)."""
    _check_daily_limit(db, student, settings)
    try:
        qs = service.start_session(db, tutor, student, data)
    except service.SessionNotFound:
        raise HTTPException(status_code=404, detail="session not found") from None
    except service.PhotoReadNotFound as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from exc
    except TutorError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    return service.to_detail(qs, rules)


@router.post(
    "/{session_id}/practice",
    response_model=SessionDetail,
    status_code=status.HTTP_201_CREATED,
    responses={409: {"description": "Not a Learn chat"}, 429: {"description": "Daily limit"}},
)
def practice(
    session_id: uuid.UUID,
    student: Student = Depends(get_current_student),
    db: Session = Depends(get_db),
    tutor: Tutor = Depends(get_tutor),
    rules: LadderRules = Depends(get_ladder_rules),
    settings: Settings = Depends(get_settings),
) -> SessionDetail:
    """Learn -> Solve: a new Solve session with a practice problem on the Learn chat's topic."""
    _check_daily_limit(db, student, settings)
    return _spin_off(service.start_practice, db, tutor, student, session_id, rules)


@router.post(
    "/{session_id}/learn",
    response_model=SessionDetail,
    status_code=status.HTTP_201_CREATED,
    responses={409: {"description": "Already a Learn chat"}, 429: {"description": "Daily limit"}},
)
def learn(
    session_id: uuid.UUID,
    student: Student = Depends(get_current_student),
    db: Session = Depends(get_db),
    tutor: Tutor = Depends(get_tutor),
    rules: LadderRules = Depends(get_ladder_rules),
    settings: Settings = Depends(get_settings),
) -> SessionDetail:
    """Solve -> Learn: a new Learn chat about the topic of a Solve question."""
    _check_daily_limit(db, student, settings)
    return _spin_off(service.start_learning, db, tutor, student, session_id, rules)


def _check_daily_limit(db: Session, student: Student, settings: Settings) -> None:
    try:
        service.check_daily_limit(
            db, student, settings.daily_question_limit, settings.report_timezone
        )
    except service.DailyLimitReached as exc:
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, str(exc)) from exc


def _spin_off(start, db, tutor, student, session_id, rules) -> SessionDetail:
    try:
        qs = start(db, tutor, student, session_id)
    except service.SessionNotFound:
        raise HTTPException(status_code=404, detail="session not found") from None
    except service.ActionNotAllowed as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except TutorError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    return service.to_detail(qs, rules)


@router.get("", response_model=list[SessionSummary])
def list_mine(
    student: Student = Depends(get_current_student),
    db: Session = Depends(get_db),
    rules: LadderRules = Depends(get_ladder_rules),
) -> list[SessionSummary]:
    """The signed-in student's sessions, newest first."""
    return [service.to_summary(qs, rules) for qs in service.list_sessions(db, student)]


@router.get("/{session_id}", response_model=SessionDetail)
def get(
    session_id: uuid.UUID,
    student: Student = Depends(get_current_student),
    db: Session = Depends(get_db),
    rules: LadderRules = Depends(get_ladder_rules),
) -> SessionDetail:
    try:
        return service.to_detail(service.get_session(db, session_id, student), rules)
    except service.SessionNotFound:
        raise HTTPException(status_code=404, detail="session not found") from None


@router.post("/{session_id}/actions", response_model=ActionResponse)
def act(
    session_id: uuid.UUID,
    action: ActionRequest,
    student: Student = Depends(get_current_student),
    db: Session = Depends(get_db),
    tutor: Tutor = Depends(get_tutor),
    rules: LadderRules = Depends(get_ladder_rules),
) -> ActionResponse:
    """Solve: hint | answer (text = the answer) | solution. Learn: message (text = what the
    student says). Both: explain (text = the style).
    The server chooses the tutor step(s) from the session's mode, attempts and hints."""
    try:
        qs, turns = service.take_action(db, tutor, rules, student, session_id, action)
    except service.SessionNotFound:
        raise HTTPException(status_code=404, detail="session not found") from None
    except service.ActionNotAllowed as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except TutorError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    return ActionResponse(
        session=service.to_summary(qs, rules), turns=[TurnView.model_validate(t) for t in turns]
    )
