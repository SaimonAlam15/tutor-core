from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException

from .deps import get_tutor
from .schemas import TurnMeta, TutorTurnRequest, TutorTurnResponse
from .service import Tutor, TutorError, run_turn

router = APIRouter(prefix="/tutor", tags=["tutoring"])


# A plain def, not async: provider calls block, so FastAPI runs this in its thread pool.
@router.post("/turn", response_model=TutorTurnResponse)
def turn(req: TutorTurnRequest, tutor: Tutor = Depends(get_tutor)) -> TutorTurnResponse:
    try:
        result = run_turn(tutor, req)
    except TutorError as exc:
        raise HTTPException(status_code=502, detail=str(exc))
    return TutorTurnResponse(
        reply=result.reply,
        meta=TurnMeta(provider=tutor.provider_name, model=tutor.model,
                      latency_s=result.latency_s),
    )
