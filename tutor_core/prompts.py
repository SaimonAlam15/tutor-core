"""Load the tutor policy and fill it in for one request."""

from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PROMPT_PATH = ROOT / "prompts" / "tutor_policy_v0_1.md"

SUBJECTS = {"maths": "Mathematics"}

BOARD_BY_GRADE = {
    6: "Cambridge Lower Secondary",
    7: "Cambridge Lower Secondary",
    8: "Cambridge Lower Secondary",
    9: "Cambridge O Level / Edexcel IGCSE",
    10: "Cambridge O Level / Edexcel IGCSE",
}
# the student's own exam board (students.board), by stage: grades 6-8 and 9-10
CURRICULUM = {
    "cambridge": ("Cambridge Lower Secondary", "Cambridge IGCSE / O Level"),
    "edexcel": ("Pearson Edexcel iLowerSecondary", "Pearson Edexcel International GCSE"),
}


def curriculum(grade: int, board: str | None = None) -> str:
    """The curriculum name the prompt shows. Without a known board (the stateless /tutor/turn
    endpoint and the evals), fall back to a guess from the grade."""
    if board in CURRICULUM:
        return CURRICULUM[board][grade >= 9]
    return BOARD_BY_GRADE.get(grade, "Cambridge")


def load_policy(path: str | Path = PROMPT_PATH) -> str:
    return Path(path).read_text()


def build_system_prompt(
    template: str,
    *,
    grade: int,
    step: str,
    board: str | None = None,
    subject: str = "maths",
    hints_given: int = 0,
    interests: str = "football, music",
    language: str = "English",
    style_request: str = "none",
    attempts: str = "none yet",
    check_due: bool = False,
) -> str:
    values = {
        "grade": str(grade),
        "board": curriculum(grade, board),
        "subject": SUBJECTS[subject],
        "interests": interests,
        "language": language,
        "step": step,
        "hints_given": str(hints_given),
        "attempts_summary": attempts,
        "style_request": style_request,
        "check_due": "yes" if check_due else "no",
    }
    text = re.sub(r"<!--.*?-->", "", template, flags=re.S)  # drop authoring comments
    for k, v in values.items():
        text = text.replace("{{" + k + "}}", v)
    leftover = re.findall(r"\{\{\w+\}\}", text)
    if leftover:
        raise ValueError(f"unfilled placeholders: {leftover}")
    return text
