from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from ..core.db import get_db
from ..tutoring.deps import get_tutor
from ..tutoring.service import Tutor, TutorError
from . import service
from .deps import get_ladder_rules
from .ladder import LadderRules
from .schemas import ActionRequest, ActionResponse, SessionDetail, StartSessionRequest, TurnView

router = APIRouter(prefix="/sessions", tags=["sessions"])


@router.post("", response_model=SessionDetail, status_code=status.HTTP_201_CREATED)
def start(
    data: StartSessionRequest,
    db: Session = Depends(get_db),
    tutor: Tutor = Depends(get_tutor),
    rules: LadderRules = Depends(get_ladder_rules),
) -> SessionDetail:
    """Start a question. The tutor replies with a nudge."""
    try:
        qs = service.start_session(db, tutor, data)
    except TutorError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    return service.to_detail(qs, rules)


@router.get("/{session_id}", response_model=SessionDetail)
def get(
    session_id: uuid.UUID,
    db: Session = Depends(get_db),
    rules: LadderRules = Depends(get_ladder_rules),
) -> SessionDetail:
    try:
        return service.to_detail(service.get_session(db, session_id), rules)
    except service.SessionNotFound:
        raise HTTPException(status_code=404, detail="session not found") from None


@router.post("/{session_id}/actions", response_model=ActionResponse)
def act(
    session_id: uuid.UUID,
    action: ActionRequest,
    db: Session = Depends(get_db),
    tutor: Tutor = Depends(get_tutor),
    rules: LadderRules = Depends(get_ladder_rules),
) -> ActionResponse:
    """hint | answer (text = the answer) | solution | explain (text = the style).
    The server chooses the tutor step(s) from the session's attempts and hints."""
    try:
        qs, turns = service.take_action(db, tutor, rules, session_id, action)
    except service.SessionNotFound:
        raise HTTPException(status_code=404, detail="session not found") from None
    except service.ActionNotAllowed as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except TutorError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    return ActionResponse(
        session=service.to_summary(qs, rules), turns=[TurnView.model_validate(t) for t in turns]
    )
