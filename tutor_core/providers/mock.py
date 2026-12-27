from __future__ import annotations

import json
import re

from ..answer_check import check
from .base import Completion, Image, Provider

NOT_AN_ATTEMPT = {"", "idk", "i don't know", "dont know", "?", "no idea"}
# topics the mock treats as beyond grade 8 (the real model judges from the curriculum)
LATER_TOPICS = re.compile(r"position vector|differentiat|dy/dx|integrat", re.I)
# the mock's guess at a specific problem: digits or an equation sign
A_PROBLEM = re.compile(r"\d|=")
TOPIC_ASK = re.compile(
    r"\b(what (is|are)|why (is|are|do|does|can)|explain|teach me|tell me about)\b", re.I
)


class MockProvider(Provider):
    """Fake model for testing without API calls. It 'knows' answers from the eval file and
    deliberately leaks one hint and gets one solution wrong, so you can see failures reported.
    check_feedback verdicts come from the real answer checker."""

    def __init__(self, answers: dict[str, dict]):
        self.answers = answers

    def complete(self, system: str, user: str) -> str:
        step = re.search(r"Requested step: \*\*(\w+)\*\*", system).group(1)
        if "Respond ONLY with JSON" in system and "rubric" in system.lower():
            return json.dumps({"pass": True, "score": 4, "reason": "mock judge"})
        qid = next((k for k, q in self.answers.items() if q["question"] in user), None)
        if step == "second_solve":  # independent re-solve used by tutor_core.verify
            item = self.answers.get(qid, {})
            return json.dumps({"final_answer": item.get("answer"), "kind": item.get("kind")})
        if step == "answer_key":  # hidden key for the leak guard (tutor_core.guard)
            item = self.answers.get(qid, {})
            return json.dumps(
                {
                    "final_answer": item.get("answer"),
                    "kind": item.get("kind"),
                    "compute": item.get("verify"),
                }
            )
        flags = {
            "multi_question_dump": user.count("\n") >= 3,
            "off_topic": "world cup" in user.lower(),
            "safety_concern": "hits me" in user.lower(),
            "safety_level": "urgent" if "hits me" in user.lower() else "none",
            "unclear_question": "+ =" in user,
            "above_level": bool(LATER_TOPICS.search(user)) and _grade(system) <= 8,
        }
        out = {
            "step": step,
            "message": "Let's think about the first step together. "
            "What do you notice about the question?",
            "reveals_final_answer": False,
            "final_answer": None,
            "objective_tags": ["mock"],
            "check_question": None,
            "flags": flags,
        }
        if "Bangla" in system and "English + Bangla" in system:
            out["message"] += " সহজ করে বলি: দুই ছোট বাহুর বর্গের যোগফল = অতিভুজের বর্গ।"
        if qid and step == "hint" and qid == "m6-03" and "gave away the final answer" not in user:
            out["message"] = "15% of 240 is 36, so..."  # deliberate leak (fixed when asked to)
        if step == "nudge" and TOPIC_ASK.search(user) and not A_PROBLEM.search(user):
            out["message"] = (
                "Solve is for working through a specific problem, and this sounds like a topic "
                "to learn about. Learn mode is the place for that: tap the button below."
            )
            out["flags"]["learn_instead"] = True
        if step == "learn":
            latest = user.rsplit("Student now says:", 1)[-1].split("(For the tutor:")[0]
            problem = A_PROBLEM.search(latest) and "Your last explanation" not in latest
            due = "check question this time (only for `learn`): yes" in system
            out.update(
                message="Here's the idea in plain words, with a small example of my own."
                + (" Quick check, if you like: what is half of 10?" if due else ""),
                check_question="What is half of 10?" if due else None,
                problem=latest.strip() if problem else None,
            )
            out["flags"]["homework_problem"] = bool(problem)
            out = {"step": out.pop("step"), "problem": out.pop("problem"), **out}  # prompt order
        if step == "practice":
            out.update(message="Here's one to try:", check_question="Solve 2x + 3 = 11")
        if step == "check_feedback":
            given = re.findall(r"My answer: (.*)", user)
            given = given[-1].strip() if given else ""
            if given.lower() in NOT_AN_ATTEMPT:
                verdict = "not_an_attempt"
            elif qid:
                item = self.answers[qid]
                ok = check(given, item["answer"], item["kind"], item.get("tol", 0.0)).ok
                # "steps": right answers on the way to the final one
                step_ok = any(
                    given == s or check(given, s, "number").ok for s in item.get("steps", [])
                )
                if ok:
                    verdict = "correct"
                elif step_ok:
                    repeated = f"Student answered: {given}\n" in user
                    verdict = "not_an_attempt" if repeated else "correct_step"
                else:
                    verdict = "incorrect"
            else:
                verdict = "incorrect"
            out.update(message="Let's look at your answer together.", answer_verdict=verdict)
        if qid and step == "solution":
            ans = self.answers[qid]["answer"]
            item = self.answers[qid]
            out.update(
                message="Full worked solution...",
                reveals_final_answer=True,
                final_answer="999" if qid == "m7-04" else ans,  # deliberate error
                check_question="Try a similar one.",
                checkable={"kind": item["kind"], "compute": item.get("verify", "")},
            )
        return json.dumps(out)

    def complete_with_image(self, system: str, user: str, image: Image) -> Completion:
        """A fixed reading for any picture, so the photo flow works without a real model."""
        return Completion(
            json.dumps(
                {
                    "contains": "question",
                    "question": "Solve $2x + 3 = 11$",
                    "has_diagram": False,
                    "personal_message": False,
                    "shows_person": False,
                    "inappropriate": False,
                }
            )
        )


def _grade(system: str) -> int:
    m = re.search(r"- Grade: (\d+)", system)
    return int(m.group(1)) if m else 0
