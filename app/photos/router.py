from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, status

from ..core.config import Settings, get_settings
from ..students.deps import get_consented_student
from ..students.models import Student
from .deps import get_photo_service
from .schemas import ReadPhotoRequest, ReadPhotoResponse
from .service import BadImage, PhotoLimitReached, PhotoReadFailed, PhotoService

router = APIRouter(prefix="/photos", tags=["photos"])


@router.post(
    "/read",
    response_model=ReadPhotoResponse,
    responses={
        422: {"description": "Not a JPEG, PNG or WebP picture, or too big"},
        429: {"description": "Daily photo limit reached"},
        502: {"description": "The model couldn't read it"},
    },
)
def read(
    data: ReadPhotoRequest,
    student: Student = Depends(get_consented_student),
    photos: PhotoService = Depends(get_photo_service),
    settings: Settings = Depends(get_settings),
) -> ReadPhotoResponse:
    """Read a photo of a question into text. Nothing starts yet: the student checks the text,
    then starts a session with it (POST /sessions with photo_read_id). The photo isn't kept."""
    try:
        photos.check_daily_limit(student, settings.daily_photo_limit, settings.report_timezone)
        return photos.read(student, data, settings.max_photo_bytes)
    except BadImage as exc:
        raise HTTPException(422, str(exc)) from exc
    except PhotoLimitReached as exc:
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, str(exc)) from exc
    except PhotoReadFailed as exc:
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, str(exc)) from exc
