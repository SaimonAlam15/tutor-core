"""Photo questions: read a picture of a question into text once, before a session starts.
The picture is only held in memory for the call and is never stored (Saimon, 2026-12-21);
the model call's token usage is saved like any other, as purpose read_photo."""

from __future__ import annotations

import base64
import binascii
import logging
from datetime import datetime
from zoneinfo import ZoneInfo

from sqlalchemy.orm import Session

from tutor_core.photo import READ_PHOTO_SYSTEM, read_photo
from tutor_core.providers import Image, Provider
from tutor_core.usage import UsageMeter, metered

from ..students.models import Student
from ..usage.repository import UsageRepository
from .schemas import ReadPhotoRequest, ReadPhotoResponse

log = logging.getLogger(__name__)

PURPOSE = "read_photo"
assert f"Requested step: **{PURPOSE}**" in READ_PHOTO_SYSTEM  # the usage label comes from it

MESSAGES = {
    "ok": "Here's what I read. Fix anything I got wrong, then ask the tutor.",
    # kind "topic": a page that explains a topic, for Learn mode (the app offers the switch)
    "topic": (
        "This page explains a topic rather than asking a question, so Learn mode fits it best: "
        "the tutor will teach it. Change the line to ask about something specific if you like."
    ),
    "no_question": (
        "I couldn't find a maths question or topic in that photo. Take a photo of the "
        "question or the page, or type it in."
    ),
    "unreadable": (
        "I couldn't read that clearly. Try again in good light, with the phone held straight "
        "over the question, or type it in."
    ),
    "refused": "I can only help with photos of questions. Please take a photo of just the page.",
}


class BadImage(Exception):
    """Not a JPEG, PNG or WebP picture, or too big. Safe to show the client."""


class PhotoLimitReached(Exception):
    """Safe to show the client."""


class PhotoReadFailed(Exception):
    """The model call failed or gave nothing usable. Safe to show the client."""


def decode_image(data: str, max_bytes: int) -> Image:
    """The picture from base64 or a data: URL. The type comes from the file's own first bytes,
    not from what the client says."""
    if data.startswith("data:"):
        data = data.partition(",")[2]
    try:
        raw = base64.b64decode(data, validate=True)
    except (binascii.Error, ValueError):
        raise BadImage("That photo couldn't be opened. Please try another one.") from None
    if len(raw) > max_bytes:
        raise BadImage(f"That photo is too big. The most is {max_bytes // 1_000_000} MB.")
    if raw.startswith(b"\xff\xd8\xff"):
        return Image(raw, "image/jpeg")
    if raw.startswith(b"\x89PNG\r\n\x1a\n"):
        return Image(raw, "image/png")
    if raw[:4] == b"RIFF" and raw[8:12] == b"WEBP":
        return Image(raw, "image/webp")
    raise BadImage("Please send a JPEG, PNG or WebP photo.")


class PhotoService:
    def __init__(
        self, db: Session, usage: UsageRepository, provider: Provider, provider_name: str
    ) -> None:
        self.db = db
        self.usage = usage
        self.provider = provider
        self.provider_name = provider_name

    def check_daily_limit(self, student: Student, limit: int, timezone: str) -> None:
        """limit 0 = no limit. Counted from the saved read_photo calls."""
        if not limit:
            return
        midnight = datetime.now(ZoneInfo(timezone)).replace(
            hour=0, minute=0, second=0, microsecond=0
        )
        if self.usage.count_since(student_id=student.id, purpose=PURPOSE, since=midnight) >= limit:
            raise PhotoLimitReached(
                f"You've sent {limit} photos today, which is the most for one day. "
                "You can still type your question."
            )

    def read(self, student: Student, req: ReadPhotoRequest, max_bytes: int) -> ReadPhotoResponse:
        image = decode_image(req.image, max_bytes)
        meter = UsageMeter()
        try:
            reading = read_photo(metered(self.provider, meter), image, req.note or "")
        except Exception as exc:
            log.exception("photo read failed")
            raise PhotoReadFailed(
                "I couldn't read the photo just now. Please try again, or type the question."
            ) from exc
        # the call was paid for whatever it said, so its usage is saved in every case
        rows = self.usage.add_calls(
            meter.drain(), provider=self.provider_name, student_id=student.id
        )
        self.db.commit()
        if reading.status == "failed":
            log.error("photo read gave nothing usable: %s", reading.reason)
            raise PhotoReadFailed(
                "I couldn't read the photo just now. Please try again, or type the question."
            )
        if reading.status == "refused":
            log.warning("photo refused for student %s: %s", student.id, reading.reason)
        return ReadPhotoResponse(
            status=reading.status,
            text=reading.text,
            has_diagram=reading.has_diagram,
            kind=reading.kind,
            message=MESSAGES["topic" if reading.kind == "topic" else reading.status],
            photo_read_id=rows[0].id if reading.status == "ok" and rows else None,
        )
