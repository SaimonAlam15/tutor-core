from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException

from tutor_core.providers import Provider

from ..core.config import Settings, get_settings
from ..core.llm import get_policy, get_provider
from .schemas import TurnMeta, TutorTurnRequest, TutorTurnResponse
from .service import TutorError, run_turn

router = APIRouter(prefix="/tutor", tags=["tutoring"])


# A plain def, not async: provider calls block, so FastAPI runs this in its thread pool.
@router.post("/turn", response_model=TutorTurnResponse)
def turn(req: TutorTurnRequest, provider: Provider = Depends(get_provider),
         policy: str = Depends(get_policy),
         settings: Settings = Depends(get_settings)) -> TutorTurnResponse:
    try:
        result = run_turn(provider, policy, req)
    except TutorError as exc:
        raise HTTPException(status_code=502, detail=str(exc))
    return TutorTurnResponse(
        reply=result.reply,
        meta=TurnMeta(provider=settings.tutor_provider, model=settings.tutor_model,
                      latency_s=result.latency_s),
    )
