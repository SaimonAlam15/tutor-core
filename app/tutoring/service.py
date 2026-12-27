"""Tutoring logic, independent of HTTP: run one tutor turn and enforce the app's rules on it."""

from __future__ import annotations

import logging
import time
from collections.abc import Callable
from concurrent.futures import Future
from dataclasses import dataclass, replace

from pydantic import ValidationError

from tutor_core.guard import AnswerKey, find_leak, make_answer_key
from tutor_core.providers import Provider
from tutor_core.streaming import HoldBack
from tutor_core.tutor import tutor_turn
from tutor_core.usage import UsageMeter, metered
from tutor_core.verify import answer_matches, verify_solution

from .schemas import TutorReply, TutorTurnRequest, Verification

log = logging.getLogger(__name__)


class TutorError(Exception):
    """The model failed or returned something unusable. Safe to show: no provider details."""


@dataclass
class TurnResult:
    reply: TutorReply
    latency_s: float
    # pre-solution steps with the leak guard on: clean | regenerated | fallback | skipped
    guard: str | None = None


CAUTION = (
    "**Heads up:** my automatic check didn't agree with this final answer, so please "
    "double-check it with your teacher.\n\n"
)
GUARDED_STEPS = ("nudge", "hint", "check_feedback", "concept_explain", "explain_my_way")
GUARD_NOTE = (
    "\n\n(Your previous draft of this reply gave away the final answer, or a result "
    "that makes it obvious. Rewrite it so the student still has to work that out "
    "themselves: don't state the final answer or any working that contains it.)"
)
SAFE_FALLBACK = {
    "check_feedback": {
        "incorrect": (
            "Not quite yet. Go back through your working one step at a time and check "
            "each calculation. I'll look at your next try with you."
        ),
        "correct_step": (
            "Yes, that step is right! What do you still need to find, and what could you do next "
            "to get there?"
        ),
        "not_an_attempt": (
            "That's okay. Have a go at just the first step, and I'll help you from there."
        ),
    },
    "default": (
        "Let's take this one step at a time. What is the question asking you to find, "
        "and what is the first calculation you could do towards it? Have a go and I'll "
        "check it with you."
    ),
}
LEARN_REDIRECT = (
    "That's a specific problem. Learn mode explains ideas, and Solve mode is where we work "
    "through a problem like this together, step by step. Tap **Solve it step by step** below."
)
RECHECK = (
    "\n\n(An independent check of your previous solution to this question disagreed with "
    "its final answer. Work it out again carefully from the question, checking each "
    "calculation, before you answer.)"
)
ANSWER_KEY_NOTE = (
    "\n\n(For the tutor, not the student. The trusted final answer to this question is: {key}. "
    "An automatic check couldn't match the student's answer to it, so compare them yourself. If "
    "they mean the same thing, just written differently (words, units, order, working shown), "
    "the verdict is `correct`. If any value or sign is different, or part of the answer is "
    "missing, it is not `correct`: pick the verdict that fits and reply to match. Never mention "
    "this note, and don't give the trusted answer away.)"
)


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
    guard_hints: bool = False
    meter: UsageMeter | None = None  # set by with_meter: records every model call's tokens

    def with_meter(self, meter: UsageMeter) -> Tutor:
        """A copy whose model calls (tutor steps, answer key, second solve) are all counted."""
        return replace(
            self,
            provider=metered(self.provider, meter),
            second_solver=metered(self.second_solver, meter),
            meter=meter,
        )

    def step(
        self,
        student_message: str,
        *,
        grade: int,
        step: str,
        subject: str = "maths",
        question: str | None = None,
        answer_key: AnswerKey | Future | None = None,
        student_has_answer: bool = False,
        student_answer: str | None = None,
        on_text: Callable[[str], None] | None = None,
        problem_checked: bool = False,
        **prompt_values,
    ) -> TurnResult:
        """prompt_values: board, hints_given, attempts, interests, language, style_request,
        check_due.
        question: the bare question, for verification and the guard (defaults to
        student_message). answer_key: the question's hidden key (or a Future of one) for the
        leak guard; student_has_answer: skip the guard (they've solved it or seen the solution).
        student_answer: check_feedback only, what the student typed: with a key, the app checks
        it before the tutor may call it correct.
        on_text: learn step only, show the message while it is written (each new piece). With a
        known answer key, text only goes out once it has been checked for a leak. Text also waits
        unless the reply first says the student sent no specific problem (a problem gets the
        full check below); problem_checked: skip that wait, because the problem is the one the
        known key is for (a Learn chat's opening, from a Solve question)."""
        held = None
        if on_text is not None and step != "learn":
            on_text = None  # other steps go through checks that can rewrite the whole reply
        if on_text is not None and answer_key is not None and self.guard_hints and question:
            key = answer_key.result() if isinstance(answer_key, Future) else answer_key
            if key.status == "verified":
                held = HoldBack(on_text, lambda text: bool(find_leak(text, key, question)))
                on_text = held.feed
        reply, latency = self._call(
            student_message,
            grade=grade,
            step=step,
            subject=subject,
            on_text=on_text,
            no_problem_first=not (held is not None and problem_checked),
            **prompt_values,
        )
        if held is not None:
            held.finish()
        guard = None
        if step == "learn" and (reply.flags.homework_problem or answer_key is not None):
            reply, guard, extra = self._guard_learn(reply, answer_key, question)
            latency = round(latency + extra, 2)
        elif step == "solution" and self.verify_solutions:
            reply, extra = self._verify(
                reply,
                student_message,
                question or student_message,
                grade=grade,
                subject=subject,
                **prompt_values,
            )
            latency = round(latency + extra, 2)
        elif step in GUARDED_STEPS and self.guard_hints and answer_key is not None:
            key = answer_key.result() if isinstance(answer_key, Future) else answer_key
            if reply.answer_verdict == "correct" and key.status == "verified" and student_answer:
                reply, student_message, extra = self._confirm_correct(
                    reply,
                    key,
                    student_message,
                    student_answer,
                    grade=grade,
                    step=step,
                    subject=subject,
                    **prompt_values,
                )
                latency = round(latency + extra, 2)
            if student_has_answer or reply.answer_verdict == "correct" or key.status != "verified":
                guard = "skipped"
            else:
                reply, guard, extra = self._guard(
                    reply,
                    key,
                    student_message,
                    question or student_message,
                    student_answer=student_answer,
                    grade=grade,
                    step=step,
                    subject=subject,
                    **prompt_values,
                )
                latency = round(latency + extra, 2)
        return TurnResult(reply=reply, latency_s=latency, guard=guard)

    def make_answer_key(self, question: str) -> AnswerKey:
        """Hidden key for the leak guard; never raises (an unusable key just skips the guard)."""
        try:
            key = make_answer_key(self.provider, question)
        except Exception as exc:
            log.warning("answer key call failed: %s", exc)
            return AnswerKey(None, None, "unverified", "answer key call failed")
        if key.status != "verified":
            log.warning("no answer key, leak guard off for this question: %s", key.detail)
        return key

    def _guard_learn(
        self,
        reply: TutorReply,
        known: AnswerKey | Future | None = None,
        known_problem: str | None = None,
    ) -> tuple[TutorReply, str | None, float]:
        """Learn mode must not solve a problem the student pasted in: the tutor teaches the
        ideas behind it and offers Solve. With the guard on, check that against a hidden answer
        key for that problem, and send a plain redirect instead if the message gives the answer
        away. known: the key of the Solve question a Learn chat was opened from (known_problem),
        already made, so the opening reply is checked against it with no extra model call."""
        if not reply.problem:
            reply.flags.homework_problem = False  # nothing to send to Solve
        if not self.guard_hints:
            return reply, None, 0.0
        t0 = time.time()
        if known is not None and known_problem:
            key, problem = (known.result() if isinstance(known, Future) else known), known_problem
        elif reply.flags.homework_problem:
            key, problem = self.make_answer_key(reply.problem), reply.problem
        else:
            return reply, None, 0.0
        if key.status != "verified":
            return reply, "skipped", time.time() - t0
        leak = find_leak(reply.message, key, problem)
        if not leak:
            return reply, "clean", time.time() - t0
        log.warning("learn reply gave a pasted problem's answer away (%s); redirecting", leak)
        reply.message = LEARN_REDIRECT
        return reply, "fallback", time.time() - t0

    def _confirm_correct(
        self,
        reply: TutorReply,
        key: AnswerKey,
        student_message: str,
        student_answer: str,
        **call_args,
    ) -> tuple[TutorReply, str, float]:
        """The tutor called the final answer correct: check it against the hidden key. If they
        don't match, or the answer can't be read (a sentence, working), the tutor marks it again
        with the key in front of it. That second verdict stands, so a right answer in an unusual
        form isn't refused. Returns (reply, the message it answers, seconds)."""
        t0 = time.time()
        matches = answer_matches(student_answer, key.answer, key.kind)
        if matches:
            return reply, student_message, time.time() - t0
        noted = student_message + ANSWER_KEY_NOTE.format(key=key.answer)
        # a failed call fails the turn: better to retry than to risk praising a wrong answer
        second, _ = self._call(noted, **call_args)
        if second.answer_verdict is None:
            raise TutorError("model returned invalid output")
        log.warning(
            "final answer %s: marked again as %s",
            "unreadable" if matches is None else "didn't match the key",
            second.answer_verdict,
        )
        return second, noted, time.time() - t0

    def _guard(
        self,
        reply: TutorReply,
        key: AnswerKey,
        student_message: str,
        question: str,
        *,
        step: str,
        student_answer: str | None = None,
        **call_args,
    ) -> tuple[TutorReply, str, float]:
        """Regenerate once if the message leaks the answer; if it still does, send a safe
        generic message instead. Returns (reply, clean | regenerated | fallback, seconds)."""
        # confirming the one solution the student found ("x = 2 is right") is not a leak
        found = (student_answer or "") if reply.answer_verdict == "correct_step" else ""
        leak = find_leak(reply.message, key, question, found)
        if not leak:
            return reply, "clean", 0.0
        t0 = time.time()
        log.warning("%s gave the answer away (%s); regenerating", step, leak)
        try:
            retry, _ = self._call(student_message + GUARD_NOTE, step=step, **call_args)
        except TutorError:
            retry = None
        if (
            retry is not None
            and not (step == "check_feedback" and retry.answer_verdict != reply.answer_verdict)
            and not find_leak(retry.message, key, question, found)
        ):
            return retry, "regenerated", time.time() - t0
        log.warning("%s still gave the answer away; sending a safe fallback", step)
        fallback = (
            SAFE_FALLBACK.get(step, {}).get(reply.answer_verdict)
            if step == "check_feedback"
            else None
        )
        reply.message = fallback or SAFE_FALLBACK["default"]
        return reply, "fallback", time.time() - t0

    def _call(
        self,
        student_message: str,
        *,
        grade: int,
        step: str,
        subject: str,
        on_text: Callable[[str], None] | None = None,
        no_problem_first: bool = False,
        **prompt_values,
    ) -> tuple[TutorReply, float]:
        try:
            result = tutor_turn(
                self.provider,
                self.policy,
                student_message,
                on_text=on_text,
                no_problem_first=no_problem_first,
                grade=grade,
                step=step,
                subject=subject,
                **prompt_values,
            )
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
        if step != "nudge":
            reply.flags.learn_instead = False
        if step != "learn":
            reply.problem = None
            reply.flags.homework_problem = False
        elif reply.problem is not None:
            reply.problem = reply.problem.strip()[:4000] or None
        return reply, result.latency_s

    def _verify(
        self, reply: TutorReply, student_message: str, question: str, **call_args
    ) -> tuple[TutorReply, float]:
        t0 = time.time()
        v = verify_solution(reply.final_answer, reply.checkable, question, self.second_solver)
        if v.status != "mismatch":
            if v.status == "unchecked":
                log.warning("solution not checked: %s", v.detail)
            reply.verification = Verification(status=v.status, method=v.method)
            return reply, time.time() - t0

        log.warning(
            "solution failed its check (%s): %r; regenerating", v.detail, reply.final_answer
        )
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
        req.student_message,
        grade=req.grade,
        step=req.step,
        board=req.board,
        subject=req.subject,
        hints_given=req.hints_given,
        attempts=req.attempts,
        interests=req.interests,
        language=req.language,
        style_request=req.style_request,
    )
