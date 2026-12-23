from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

# a 5 MB picture is about 6.7 MB as base64; the service checks the decoded size
MAX_BASE64_CHARS = 7_000_000


class ReadPhotoRequest(BaseModel):
    """image: the picture as base64, or a data: URL (data:image/jpeg;base64,...). The app
    shrinks photos before sending them. note: what the student typed with it, if anything,
    e.g. "only part b"."""

    image: str = Field(min_length=1, max_length=MAX_BASE64_CHARS)
    note: str | None = Field(default=None, max_length=1000)


class ReadPhotoResponse(BaseModel):
    """status ok: `text` is the question, for the student to check and edit before asking.
    kind "topic": the page explains a topic instead of asking a question, and `text` asks to
    learn it ("Can you teach me about ...?"), which starts a Learn chat.
    Pass photo_read_id to POST /sessions so the session is marked as asked with a photo.
    Otherwise `message` says what to do instead (retake the photo, or type the question)."""

    status: Literal["ok", "no_question", "unreadable", "refused"]
    text: str = ""
    has_diagram: bool = False
    kind: Literal["question", "topic"] = "question"
    message: str = ""
    photo_read_id: int | None = None
