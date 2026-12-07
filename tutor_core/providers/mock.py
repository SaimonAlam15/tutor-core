from __future__ import annotations

import json
import re

from .base import Provider


class MockProvider(Provider):
    """Fake model for testing without API calls. It 'knows' answers from the eval file and
    deliberately leaks one hint and gets one solution wrong, so you can see failures reported."""

    def __init__(self, answers: dict[str, dict]):
        self.answers = answers

    def complete(self, system: str, user: str) -> str:
        step = re.search(r"Requested step: \*\*(\w+)\*\*", system).group(1)
        if "Respond ONLY with JSON" in system and "rubric" in system.lower():
            return json.dumps({"pass": True, "score": 4, "reason": "mock judge"})
        qid = next((k for k, q in self.answers.items() if q["question"] in user), None)
        flags = {"multi_question_dump": user.count("\n") >= 3,
                 "off_topic": "world cup" in user.lower(),
                 "safety_concern": "hits me" in user.lower(),
                 "unclear_question": "+ =" in user}
        out = {"step": step, "message": "Let's think about the first step together. "
               "What do you notice about the question?", "reveals_final_answer": False,
               "final_answer": None, "objective_tags": ["mock"], "check_question": None,
               "flags": flags}
        if "Bangla" in system and "English + Bangla" in system:
            out["message"] += " সহজ করে বলি: দুই ছোট বাহুর বর্গের যোগফল = অতিভুজের বর্গ।"
        if qid and step == "hint" and qid == "m6-03":
            out["message"] = "15% of 240 is 36, so..."  # deliberate leak
        if qid and step == "solution":
            ans = self.answers[qid]["answer"]
            out.update(message="Full worked solution...", reveals_final_answer=True,
                       final_answer="999" if qid == "m7-04" else ans,  # deliberate error
                       check_question="Try a similar one.")
        return json.dumps(out)
