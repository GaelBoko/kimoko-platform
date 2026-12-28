"""Reporting a published content (API_SPECIFICATION.md §10.3, H-12; E12.2a, ADR 0086).

- `GET /reports/challenge`: the anti-robot token of the form (API-18, `report_challenge`).
- `POST /reports`: refused (`400 REPORT_CHALLENGE_INVALID`) without the portal's origin or a
  good token; otherwise always `202 {"received": true}`, whether the publication and the page
  exist or not (INV-9): only a report on what the portal shows is written, into
  `pub.incoming_report` (ARCH-07), which the publisher files for the organisation. Limited to
  5 an hour per address (§10.4, ADR 0074). Neither the message nor the contact is ever logged.
"""

from __future__ import annotations

from typing import Annotated, Final, Literal

from fastapi import APIRouter, Depends, Request, Response, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.ext.asyncio import AsyncSession

from kimoko.core import clock, ids
from kimoko.core.errors import ErrorCode, KimokoError
from kimoko.public_api.dependencies import (
    PublicLinks,
    public_links,
    report_challenges,
    report_session,
)
from kimoko.public_api.report_challenge import ReportChallenges
from kimoko.public_api.repositories import reports as repository

__all__ = ["REPORTS_PATH", "ReportIn", "router"]

router = APIRouter(tags=["signalement"])

REPORTS_PATH: Final = "/reports"
_NO_STORE: Final = {"Cache-Control": "no-store"}
_PUBLICATION: Final = r"^[a-z0-9][a-z0-9-]{0,99}/[a-z0-9][a-z0-9-]{0,99}$"

type ReportReason = Literal["illegal", "personal_data", "rights", "error", "other"]


class ReportIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    publication: str = Field(pattern=_PUBLICATION, max_length=201)  # `{org}/{slug}`
    page_number: int | None = Field(default=None, ge=1, le=1_000_000)
    reason: ReportReason
    message: str | None = Field(default=None, max_length=4000)
    contact: str | None = Field(default=None, max_length=320)
    challenge_token: str = Field(min_length=1, max_length=200)


class ReportReceived(BaseModel):
    received: Literal[True] = True


class ReportChallenge(BaseModel):
    challenge_token: str


Session = Annotated[AsyncSession, Depends(report_session)]
Challenges = Annotated[ReportChallenges, Depends(report_challenges)]
Links = Annotated[PublicLinks, Depends(public_links)]


def _blank(value: str | None) -> str | None:
    stripped = value.strip() if value is not None else None
    return stripped or None


@router.get(f"{REPORTS_PATH}/challenge", response_model=ReportChallenge)
async def challenge(response: Response, challenges: Challenges) -> ReportChallenge:
    response.headers.update(_NO_STORE)
    return ReportChallenge(challenge_token=challenges.issue())


@router.post(REPORTS_PATH, status_code=status.HTTP_202_ACCEPTED, response_model=ReportReceived)
async def report(
    body: ReportIn,
    request: Request,
    response: Response,
    session: Session,
    challenges: Challenges,
    links: Links,
) -> ReportReceived:
    # SECURITY_MODEL.md §12: a report comes from the portal only, with its token, spent once.
    if request.headers.get("origin") != links.origin or not challenges.spend(body.challenge_token):
        raise KimokoError(ErrorCode.REPORT_CHALLENGE_INVALID)
    response.headers.update(_NO_STORE)
    org, slug = body.publication.split("/", 1)
    now = clock.now()
    publication_id = await repository.reportable_publication(
        session, org, slug, body.page_number, now=now
    )
    if publication_id is not None:  # INV-9: nothing tells a visitor what is not published
        await repository.insert_report(
            session,
            report_id=ids.new_id(),
            publication_id=publication_id,
            page_number=body.page_number,
            reason=body.reason,
            message=_blank(body.message),
            contact=_blank(body.contact),
            at=now,
        )
    return ReportReceived()
