"""The student message for a Learn reply, shared by the app (app/sessions) and the evals, so
the evals send exactly what the app sends."""

from __future__ import annotations

HISTORY_CHARS = 600  # per tutor message


def learn_message(opening: str, history: list[tuple[str, str]], request: str) -> str:
    """opening: the message the Learn chat started with. history: (who, text) pairs, oldest
    first, who being "student", "explain" (asked for it explained differently) or "tutor".
    request: what the student says now."""
    lines = []
    for who, text in history:
        if who == "tutor":
            if len(text) > HISTORY_CHARS:
                text = text[:HISTORY_CHARS] + " …"
            lines.append(f"Tutor: {text}")
        elif who == "explain":
            lines.append(f"Student asked for it explained differently: {text}")
        else:
            lines.append(f"Student: {text}")
    conversation = "\n".join(lines) or "(nothing yet)"
    return (
        f"Learn chat. The student opened with: {opening}\n\n"
        f"Conversation so far:\n{conversation}\n\nStudent now says: {request}"
    )
