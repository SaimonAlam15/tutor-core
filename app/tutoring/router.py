from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException

from ..accounts.models import User
from .deps import get_current_admin, get_tutor
from .schemas import TurnMeta, TutorTurnRequest, TutorTurnResponse
from .service import Tutor, TutorError, run_turn

router = APIRouter(prefix="/tutor", tags=["tutoring"])


# A plain def, not async: provider calls block, so FastAPI runs this in its thread pool.
# Admins only: a stateless debugging endpoint with no usage records or caps. Students use /sessions.
@router.post("/turn", response_model=TutorTurnResponse)
def turn(
    req: TutorTurnRequest,
    tutor: Tutor = Depends(get_tutor),
    _admin: User = Depends(get_current_admin),
) -> TutorTurnResponse:
    try:
        result = run_turn(tutor, req)
    except TutorError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    return TutorTurnResponse(
        reply=result.reply,
        meta=TurnMeta(provider=tutor.provider_name, model=tutor.model, latency_s=result.latency_s),
    )
