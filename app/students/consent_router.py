"""For a parent who gives permission without an account. No sign-in: whoever holds a link can use
it, so the answers carry the student's first name and nothing about their work."""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager

from fastapi import APIRouter, Depends, HTTPException, status

from .consent import ConsentLinkGone, ConsentLinkNotFound, ConsentService
from .deps import get_consent_service
from .schemas import ConsentAnswer, ConsentAnswered, ConsentLinkPreview, GivenConsent

router = APIRouter(
    prefix="/consents",
    tags=["consents"],
    responses={404: {"description": "Unknown link"}, 410: {"description": "No longer usable"}},
)


@contextmanager
def _link_errors() -> Iterator[None]:
    try:
        yield
    except ConsentLinkNotFound:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "this link isn't valid") from None
    except ConsentLinkGone as exc:
        raise HTTPException(status.HTTP_410_GONE, str(exc)) from exc


@router.get("/links/{token}", response_model=ConsentLinkPreview)
def preview(
    token: str, consents: ConsentService = Depends(get_consent_service)
) -> ConsentLinkPreview:
    with _link_errors():
        return consents.preview(token)


@router.post("/links/{token}", response_model=ConsentAnswered)
def answer(
    token: str, body: ConsentAnswer, consents: ConsentService = Depends(get_consent_service)
) -> ConsentAnswered:
    """Agree or disagree, once. Agreeing returns the token of the parent's private page; it isn't
    shown again."""
    with _link_errors():
        return consents.answer(token, body)


@router.get("/given/{token}", response_model=GivenConsent)
def given(token: str, consents: ConsentService = Depends(get_consent_service)) -> GivenConsent:
    with _link_errors():
        return consents.given(token)


@router.delete("/given/{token}", response_model=GivenConsent)
def withdraw(token: str, consents: ConsentService = Depends(get_consent_service)) -> GivenConsent:
    """The student can't use the tutor until a parent agrees again. Nothing is deleted."""
    with _link_errors():
        return consents.withdraw_given(token)


@router.post("/given/{token}/deletion", response_model=GivenConsent)
def delete_student(
    token: str, consents: ConsentService = Depends(get_consent_service)
) -> GivenConsent:
    """Closes the student's account now and erases it after the usual waiting period."""
    with _link_errors():
        return consents.delete_student(token)


@router.delete("/given/{token}/deletion", response_model=GivenConsent)
def keep_student(
    token: str, consents: ConsentService = Depends(get_consent_service)
) -> GivenConsent:
    """Cancels a deletion, whoever asked for it, while the account is still waiting."""
    with _link_errors():
        return consents.keep_student(token)
