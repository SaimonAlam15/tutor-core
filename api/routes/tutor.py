from __future__ import annotations

import logging

from fastapi import APIRouter, Depends, HTTPException
from pydantic import ValidationError

from tutor_core.providers import Provider
from tutor_core.tutor import tutor_turn

from ..deps import get_policy, get_provider
from ..schemas import TurnMeta, TutorReply, TutorTurnRequest, TutorTurnResponse
from ..settings import Settings, get_settings

log = logging.getLogger(__name__)
router = APIRouter(prefix="/tutor", tags=["tutor"])


# A plain def, not async: provider calls block, so FastAPI runs this in its thread pool.
@router.post("/turn", response_model=TutorTurnResponse)
def turn(req: TutorTurnRequest, provider: Provider = Depends(get_provider),
         policy: str = Depends(get_policy),
         settings: Settings = Depends(get_settings)) -> TutorTurnResponse:
    try:
        result = tutor_turn(
            provider, policy, req.student_message, grade=req.grade, step=req.step,
            hints_given=req.hints_given, attempts=req.attempts, interests=req.interests,
            language=req.language, style_request=req.style_request,
        )
    except Exception:
        log.exception("model provider call failed")
        raise HTTPException(status_code=502, detail="model provider error")

    if result.reply is None:
        log.error("model returned invalid JSON: %.500s", result.raw)
        raise HTTPException(status_code=502, detail="model returned invalid output")
    try:
        # the backend decides the step, whatever the model wrote
        reply = TutorReply.model_validate({**result.reply, "step": req.step})
    except ValidationError as exc:
        log.error("model reply failed validation: %s", exc)
        raise HTTPException(status_code=502, detail="model returned invalid output")

    # Only the solution step may carry the answer, even if the model sets it elsewhere.
    if req.step != "solution":
        reply.final_answer = None
        reply.reveals_final_answer = False

    return TutorTurnResponse(
        reply=reply,
        meta=TurnMeta(provider=settings.tutor_provider, model=settings.tutor_model,
                      latency_s=result.latency_s),
    )
