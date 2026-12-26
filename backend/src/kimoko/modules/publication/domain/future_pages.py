"""The future pages of a publication « document entier » (R15, H-03; E11.7a, ADR 0079). Pure.

A page archived after the campaign that led to the publication was not checked by it: the
publisher leaves it out (INV-11) and it follows this path instead. It joins the publication only
when:

- the request still follows the whole document: a `document` item, no item that restricts
  (a page or a block not excluded), `include_future_pages` (R15);
- the organisation lets future pages publish themselves (`publication.auto_publish_future_pages`,
  DOMAIN_MODEL.md §14, default on; any value but `true` turns it off, like ADR 0036);
- the page is archived after the start of that campaign, is not excluded, is not published yet
  and has no campaign of its own yet (one campaign per future page: a replay does nothing).

A future page whose campaign is not ready is not published: the request stays `published`, the
page alone « needs correction » (its campaign, `CHECK_FAILED`, the author notified).
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from typing import Final
from uuid import UUID

from kimoko.modules.publication.domain.scope import ScopeItem, ScopeItemType

__all__ = [
    "AUTO_PUBLISH_SETTING",
    "FuturePage",
    "FuturePageState",
    "RecheckRefusal",
    "auto_publish_enabled",
    "follows_whole_document",
    "future_page_state",
    "future_pages",
    "recheck_refusal",
]

# H-03: isolated in the organisation's settings.
AUTO_PUBLISH_SETTING: Final = "publication.auto_publish_future_pages"
_ARCHIVED: Final = "archived"


@dataclass(frozen=True, slots=True)
class FuturePage:
    id: UUID
    state: str
    archived_at: datetime | None


def auto_publish_enabled(settings: Mapping[str, object]) -> bool:
    return settings.get(AUTO_PUBLISH_SETTING, True) is True


def follows_whole_document(items: Iterable[ScopeItem], *, include_future_pages: bool) -> bool:
    """R15: « le document entier », and the author did not turn the future pages off."""
    listed = tuple(items)
    whole = any(i.item_type is ScopeItemType.DOCUMENT and not i.excluded for i in listed)
    restricted = any(i.item_type is not ScopeItemType.DOCUMENT and not i.excluded for i in listed)
    return include_future_pages and whole and not restricted


def future_pages(
    pages: Iterable[FuturePage],
    *,
    campaign_started_at: datetime,
    excluded: Iterable[UUID],
    published: Iterable[UUID],
    checked: Iterable[UUID],
) -> tuple[UUID, ...]:
    """The pages to check now, in the order given: archived strictly after the start of the
    campaign of the request (the ones before were in it), neither excluded, published nor checked.
    """
    skip = {*excluded, *published, *checked}
    return tuple(
        page.id
        for page in pages
        if page.state == _ARCHIVED
        and page.archived_at is not None
        and page.archived_at > campaign_started_at
        and page.id not in skip
    )


class FuturePageState(StrEnum):
    """Where a future page stands (E11.7c, ADR 0081), from its latest campaign."""

    CHECKING = "checking"  # its campaign runs
    BLOCKED = "blocked"  # a blocking rule is not `passed`: a person decides (lift, recheck)
    READY = "ready"  # every blocking rule `passed`: the publisher adds it
    PUBLISHED = "published"  # in the publication


class RecheckRefusal(StrEnum):
    FUTURE_PAGES_OFF = "future_pages_off"
    PAGE_PUBLISHED = "page_published"
    RUN_IN_PROGRESS = "run_in_progress"
    PAGE_NOT_BLOCKED = "page_not_blocked"


def future_page_state(*, published: bool, finished: bool, ready: bool) -> FuturePageState:
    if published:
        return FuturePageState.PUBLISHED
    if not finished:
        return FuturePageState.CHECKING
    return FuturePageState.READY if ready else FuturePageState.BLOCKED


def recheck_refusal(
    *,
    follows: bool,
    state: FuturePageState | None,
    archived: bool,
    excluded: bool,
) -> RecheckRefusal | None:
    """A new campaign of a future page (E11.7c): only for a blocked page of a request that still
    follows the whole document (H-03). `state` None: the page never had a campaign of its own."""
    if not follows:
        return RecheckRefusal.FUTURE_PAGES_OFF
    if state is FuturePageState.PUBLISHED:
        return RecheckRefusal.PAGE_PUBLISHED
    if state is FuturePageState.CHECKING:
        return RecheckRefusal.RUN_IN_PROGRESS
    if state is not FuturePageState.BLOCKED or not archived or excluded:
        return RecheckRefusal.PAGE_NOT_BLOCKED
    return None
