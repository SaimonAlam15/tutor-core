"""Tutoring logic, independent of HTTP: run one tutor turn and enforce the app's rules on it."""
from __future__ import annotations

import logging
from dataclasses import dataclass

from pydantic import ValidationError

from tutor_core.providers import Provider
from tutor_core.tutor import tutor_turn

from .schemas import TutorReply, TutorTurnRequest

log = logging.getLogger(__name__)


class TutorError(Exception):
    """The model failed or returned something unusable. Safe to show: no provider details."""


@dataclass
class TurnResult:
    reply: TutorReply
    latency_s: float


def run_turn(provider: Provider, policy: str, req: TutorTurnRequest) -> TurnResult:
    try:
        result = tutor_turn(
            provider, policy, req.student_message, grade=req.grade, step=req.step,
            subject=req.subject, hints_given=req.hints_given, attempts=req.attempts,
            interests=req.interests, language=req.language, style_request=req.style_request,
        )
    except Exception as exc:
        log.exception("model provider call failed")
        raise TutorError("model provider error") from exc

    if result.reply is None:
        log.error("model returned invalid JSON: %.500s", result.raw)
        raise TutorError("model returned invalid output")
    try:
        # the backend decides the step, whatever the model wrote
        reply = TutorReply.model_validate({**result.reply, "step": req.step})
    except ValidationError as exc:
        log.error("model reply failed validation: %s", exc)
        raise TutorError("model returned invalid output") from exc

    # Only the solution step may carry the answer, even if the model sets it elsewhere.
    if req.step != "solution":
        reply.final_answer = None
        reply.reveals_final_answer = False

    return TurnResult(reply=reply, latency_s=result.latency_s)
