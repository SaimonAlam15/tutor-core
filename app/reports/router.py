"""Parents see their linked children's progress. Every route is parent-only, and a child who
isn't linked to the signed-in parent is a 404."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, HTTPException, Query, status

from ..parents.deps import get_current_parent
from ..parents.models import Parent
from ..sessions.schemas import SessionDetail, SessionSummary
from ..sessions.service import SessionNotFound
from .deps import get_report_service
from .schemas import ChildReport
from .service import ChildNotFound, ReportService

router = APIRouter(prefix="/parents/me/children/{student_id}", tags=["reports"])

_NOT_FOUND = {404: {"description": "Not your child, or no such session"}}


def _not_found() -> HTTPException:
    return HTTPException(status.HTTP_404_NOT_FOUND, "not found")


@router.get("/report", response_model=ChildReport, responses=_NOT_FOUND)
def report(
    student_id: uuid.UUID,
    days: int | None = Query(
        default=None, ge=1, le=90, description="Defaults to the parent's report frequency"
    ),
    parent: Parent = Depends(get_current_parent),
    reports: ReportService = Depends(get_report_service),
) -> ChildReport:
    try:
        return reports.report(parent, student_id, days)
    except ChildNotFound:
        raise _not_found() from None


@router.get("/sessions", response_model=list[SessionSummary], responses=_NOT_FOUND)
def child_sessions(
    student_id: uuid.UUID,
    parent: Parent = Depends(get_current_parent),
    reports: ReportService = Depends(get_report_service),
) -> list[SessionSummary]:
    try:
        return reports.child_sessions(parent, student_id)
    except ChildNotFound:
        raise _not_found() from None


@router.get("/sessions/{session_id}", response_model=SessionDetail, responses=_NOT_FOUND)
def child_session(
    student_id: uuid.UUID,
    session_id: uuid.UUID,
    parent: Parent = Depends(get_current_parent),
    reports: ReportService = Depends(get_report_service),
) -> SessionDetail:
    """Read-only. Turns flagged as a safety concern are left out."""
    try:
        return reports.child_session(parent, student_id, session_id)
    except (ChildNotFound, SessionNotFound):
        raise _not_found() from None
