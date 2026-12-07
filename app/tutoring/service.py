"""Tutoring logic, independent of HTTP: run one tutor turn and enforce the app's rules on it."""
from __future__ import annotations

import logging
import time
from dataclasses import dataclass

from pydantic import ValidationError

from tutor_core.providers import Provider
from tutor_core.tutor import tutor_turn
from tutor_core.verify import verify_solution

from .schemas import TutorReply, TutorTurnRequest, Verification

log = logging.getLogger(__name__)


class TutorError(Exception):
    """The model failed or returned something unusable. Safe to show: no provider details."""


@dataclass
class TurnResult:
    reply: TutorReply
    latency_s: float


CAUTION = ("**Heads up:** my automatic check didn't agree with this final answer, so please "
           "double-check it with your teacher.\n\n")
RECHECK = ("\n\n(An independent check of your previous solution to this question disagreed with "
           "its final answer. Work it out again carefully from the question, checking each "
           "calculation, before you answer.)")


@dataclass
class Tutor:
    """A configured model + policy. Other modules (e.g. sessions) run steps through this.

    With verify_solutions, every solution's final answer is checked (tutor_core/verify.py)
    before it is returned: SymPy on the model's `checkable`, else a second solve with
    second_solver. On a mismatch the solution is regenerated once; if that still fails the
    check, the reply is marked unverified and its message starts with a caution."""

    provider: Provider
    policy: str
    provider_name: str
    model: str | None
    verify_solutions: bool = False
    second_solver: Provider | None = None

    def step(self, student_message: str, *, grade: int, step: str, subject: str = "maths",
             question: str | None = None, **prompt_values) -> TurnResult:
        """prompt_values: hints_given, attempts, interests, language, style_request.
        question: the bare question, for verification (defaults to student_message)."""
        reply, latency = self._call(student_message, grade=grade, step=step, subject=subject,
                                    **prompt_values)
        if step == "solution" and self.verify_solutions:
            reply, extra = self._verify(reply, student_message, question or student_message,
                                        grade=grade, subject=subject, **prompt_values)
            latency = round(latency + extra, 2)
        return TurnResult(reply=reply, latency_s=latency)

    def _call(self, student_message: str, *, grade: int, step: str, subject: str,
              **prompt_values) -> tuple[TutorReply, float]:
        try:
            result = tutor_turn(self.provider, self.policy, student_message, grade=grade,
                                step=step, subject=subject, **prompt_values)
        except Exception as exc:
            log.exception("model provider call failed")
            raise TutorError("model provider error") from exc

        if result.reply is None:
            log.error("model returned invalid JSON: %.500s", result.raw)
            raise TutorError("model returned invalid output")
        try:
            # the backend decides the step, whatever the model wrote
            reply = TutorReply.model_validate({**result.reply, "step": step, "verification": None})
        except ValidationError as exc:
            log.error("model reply failed validation: %s", exc)
            raise TutorError("model returned invalid output") from exc

        # Only the solution step may carry the answer, even if the model sets it elsewhere.
        if step != "solution":
            reply.final_answer = None
            reply.reveals_final_answer = False
            reply.checkable = None
        if step != "check_feedback":
            reply.answer_verdict = None
        return reply, result.latency_s

    def _verify(self, reply: TutorReply, student_message: str, question: str,
                **call_args) -> tuple[TutorReply, float]:
        t0 = time.time()
        v = verify_solution(reply.final_answer, reply.checkable, question, self.second_solver)
        if v.status != "mismatch":
            if v.status == "unchecked":
                log.warning("solution not checked: %s", v.detail)
            reply.verification = Verification(status=v.status, method=v.method)
            return reply, time.time() - t0

        log.warning("solution failed its check (%s): %r; regenerating", v.detail,
                    reply.final_answer)
        try:
            retry, _ = self._call(student_message + RECHECK, step="solution", **call_args)
        except TutorError:
            retry = None
        if retry is not None:
            v2 = verify_solution(retry.final_answer, retry.checkable, question, self.second_solver)
            if v2.status == "verified":
                retry.verification = Verification(status="corrected", method=v2.method)
                return retry, time.time() - t0
            log.warning("regenerated solution failed too (%s): %r", v2.detail, retry.final_answer)
            reply = retry
        reply.verification = Verification(status="unverified", method=v.method)
        reply.message = CAUTION + reply.message
        return reply, time.time() - t0


def run_turn(tutor: Tutor, req: TutorTurnRequest) -> TurnResult:
    return tutor.step(
        req.student_message, grade=req.grade, step=req.step, subject=req.subject,
        hints_given=req.hints_given, attempts=req.attempts, interests=req.interests,
        language=req.language, style_request=req.style_request,
    )
