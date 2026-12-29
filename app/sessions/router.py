from __future__ import annotations

import json
import logging
import queue
import threading
import uuid
from collections.abc import Callable, Iterator

from fastapi import APIRouter, Depends, HTTPException, Request, status
from fastapi.encoders import jsonable_encoder
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session

from ..core.config import Settings, get_settings
from ..core.db import get_db
from ..students.deps import get_consented_student, get_current_student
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
log = logging.getLogger(__name__)

STREAM_TYPE = "application/x-ndjson"
STREAMING = (
    "Send `Accept: application/x-ndjson` to get the reply while it's written: one JSON object "
    'per line, {"type": "delta", "text": ...} for each new piece of a Learn reply\'s message, '
    'then {"type": "done", "status": <HTTP status>, "body": <the usual response>} or '
    '{"type": "error", "status": ..., "detail": ...}. Only Learn replies that need no leak '
    "check first are streamed; anything else arrives in one piece in the done line."
)


def _wants_stream(request: Request) -> bool:
    return STREAM_TYPE in request.headers.get("accept", "")


def _streamed(work: Callable[[Callable[[str], None]], tuple[int, object]]) -> StreamingResponse:
    """Runs work(on_text) in a thread and sends its pieces of text, then its result, as lines
    of JSON. work returns (status, body) or raises HTTPException, like a normal endpoint."""
    lines: queue.Queue[dict] = queue.Queue()

    def run() -> None:
        try:
            code, body = work(lambda text: lines.put({"type": "delta", "text": text}))
            lines.put({"type": "done", "status": code, "body": jsonable_encoder(body)})
        except HTTPException as exc:
            lines.put({"type": "error", "status": exc.status_code, "detail": exc.detail})
        except Exception:
            log.exception("streamed request failed")
            lines.put({"type": "error", "status": 500, "detail": "server error"})

    worker = threading.Thread(target=run, daemon=True)
    worker.start()

    def send() -> Iterator[str]:
        try:
            while True:
                line = lines.get()
                yield json.dumps(line, ensure_ascii=False) + "\n"
                if line["type"] != "delta":
                    return
        finally:
            worker.join()  # the request's database session stays open until the work is done

    # no buffering by proxies, so each piece reaches the student as soon as it's written
    return StreamingResponse(
        send(),
        media_type=STREAM_TYPE,
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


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
    request: Request,
    student: Student = Depends(get_consented_student),
    db: Session = Depends(get_db),
    tutor: Tutor = Depends(get_tutor),
    rules: LadderRules = Depends(get_ladder_rules),
    settings: Settings = Depends(get_settings),
) -> SessionDetail:
    """Start a session in the student's mode: Solve (a specific problem: the reply is a nudge)
    or Learn (understanding a topic: the reply explains it). Can stream: see STREAMING."""
    _check_daily_limit(db, student, settings)

    def work(on_text=None):
        try:
            qs = service.start_session(db, tutor, student, data, on_text)
        except service.SessionNotFound:
            raise HTTPException(status_code=404, detail="session not found") from None
        except service.PhotoReadNotFound as exc:
            raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from exc
        except TutorError as exc:
            raise HTTPException(status_code=502, detail=str(exc)) from exc
        return status.HTTP_201_CREATED, service.to_detail(qs, rules)

    if _wants_stream(request):
        return _streamed(work)
    return work()[1]


@router.post(
    "/{session_id}/practice",
    response_model=SessionDetail,
    status_code=status.HTTP_201_CREATED,
    responses={409: {"description": "Not a Learn chat"}, 429: {"description": "Daily limit"}},
)
def practice(
    session_id: uuid.UUID,
    student: Student = Depends(get_consented_student),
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
    request: Request,
    student: Student = Depends(get_consented_student),
    db: Session = Depends(get_db),
    tutor: Tutor = Depends(get_tutor),
    rules: LadderRules = Depends(get_ladder_rules),
    settings: Settings = Depends(get_settings),
) -> SessionDetail:
    """Solve -> Learn: a Learn chat about the topic of a Solve question (the one it already
    has, if any, else a new one). Can stream: see STREAMING."""
    try:
        reopen = service.other_mode_session_id(service.get_session(db, session_id, student))
    except service.SessionNotFound:
        raise HTTPException(status_code=404, detail="session not found") from None
    if reopen is None:  # reopening a chat it already has isn't a new question
        _check_daily_limit(db, student, settings)

    def work(on_text=None):
        start = lambda *args: service.start_learning(*args, on_text=on_text)  # noqa: E731
        return status.HTTP_201_CREATED, _spin_off(start, db, tutor, student, session_id, rules)

    if _wants_stream(request):
        return _streamed(work)
    return work()[1]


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
    request: Request,
    student: Student = Depends(get_consented_student),
    db: Session = Depends(get_db),
    tutor: Tutor = Depends(get_tutor),
    rules: LadderRules = Depends(get_ladder_rules),
) -> ActionResponse:
    """Solve: hint | answer (text = the answer) | solution. Learn: message (text = what the
    student says). Both: explain (text = the style).
    The server chooses the tutor step(s) from the session's mode, attempts and hints.
    Can stream (a Learn message's reply): see STREAMING."""

    def work(on_text=None):
        try:
            qs, turns = service.take_action(db, tutor, rules, student, session_id, action, on_text)
        except service.SessionNotFound:
            raise HTTPException(status_code=404, detail="session not found") from None
        except service.ActionNotAllowed as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        except TutorError as exc:
            raise HTTPException(status_code=502, detail=str(exc)) from exc
        return 200, ActionResponse(
            session=service.to_summary(qs, rules),
            turns=[TurnView.model_validate(t) for t in turns],
        )

    if _wants_stream(request):
        return _streamed(work)
    return work()[1]
