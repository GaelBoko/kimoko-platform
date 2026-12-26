"""The future pages of a publication « document entier » (R15, H-03; E11.7a, ADR 0079)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from uuid import UUID

import pytest

from kimoko.core.ids import new_id
from kimoko.modules.publication.domain.future_pages import (
    AUTO_PUBLISH_SETTING,
    FuturePage,
    FuturePageState,
    RecheckRefusal,
    auto_publish_enabled,
    follows_whole_document,
    future_page_state,
    future_pages,
    recheck_refusal,
)
from kimoko.modules.publication.domain.scope import ScopeItem, ScopeItemType

START = datetime(2026, 12, 26, 10, 0, tzinfo=UTC)
DOCUMENT = ScopeItem(ScopeItemType.DOCUMENT)


def _page(
    state: str = "archived", at: datetime | None = START + timedelta(minutes=1)
) -> FuturePage:
    return FuturePage(new_id(), state, at)


def _pending(pages: list[FuturePage], **skip: set[UUID]) -> tuple[UUID, ...]:
    return future_pages(
        pages,
        campaign_started_at=START,
        excluded=skip.get("excluded", set()),
        published=skip.get("published", set()),
        checked=skip.get("checked", set()),
    )


class TestSetting:
    def test_on_by_default(self) -> None:
        assert auto_publish_enabled({})

    def test_true_keeps_it_on(self) -> None:
        assert auto_publish_enabled({AUTO_PUBLISH_SETTING: True})

    @pytest.mark.parametrize("value", [False, "true", 1, None, "yes"])
    def test_any_other_value_turns_it_off(self, value: object) -> None:
        assert not auto_publish_enabled({AUTO_PUBLISH_SETTING: value})


class TestWholeDocument:
    def test_document_item_follows(self) -> None:
        assert follows_whole_document([DOCUMENT], include_future_pages=True)

    def test_author_turned_future_pages_off(self) -> None:
        assert not follows_whole_document([DOCUMENT], include_future_pages=False)

    def test_exclusions_keep_the_whole_document(self) -> None:
        items = [
            DOCUMENT,
            ScopeItem(ScopeItemType.PAGE, page_id=new_id(), excluded=True),
            ScopeItem(ScopeItemType.BLOCK, block_id=new_id(), excluded=True),
        ]
        assert follows_whole_document(items, include_future_pages=True)

    @pytest.mark.parametrize(
        "item",
        [
            ScopeItem(ScopeItemType.PAGE, page_id=new_id()),
            ScopeItem(ScopeItemType.BLOCK, block_id=new_id()),
        ],
    )
    def test_an_item_that_restricts_is_not_the_whole_document(self, item: ScopeItem) -> None:
        assert not follows_whole_document([DOCUMENT, item], include_future_pages=True)

    def test_no_document_item(self) -> None:
        assert not follows_whole_document([], include_future_pages=True)

    def test_excluded_document_item(self) -> None:
        items = [ScopeItem(ScopeItemType.DOCUMENT, excluded=True)]
        assert not follows_whole_document(items, include_future_pages=True)


class TestFuturePages:
    def test_page_archived_after_the_campaign(self) -> None:
        page = _page()
        assert _pending([page]) == (page.id,)

    def test_page_archived_before_or_at_the_start_was_in_the_campaign(self) -> None:
        before = _page(at=START - timedelta(seconds=1))
        same = _page(at=START)
        assert _pending([before, same]) == ()

    @pytest.mark.parametrize("state", ["draft", "withdrawn"])
    def test_only_archived_pages(self, state: str) -> None:
        assert _pending([_page(state=state)]) == ()  # INV-3

    def test_archived_page_without_date_is_left_out(self) -> None:
        assert _pending([_page(at=None)]) == ()

    @pytest.mark.parametrize("skip", ["excluded", "published", "checked"])
    def test_handled_pages_are_left_out(self, skip: str) -> None:
        page, other = _page(), _page()
        assert _pending([page, other], **{skip: {page.id}}) == (other.id,)

    def test_order_of_the_pages_is_kept(self) -> None:
        pages = [_page(at=START + timedelta(minutes=n)) for n in (3, 1, 2)]
        assert _pending(pages) == tuple(page.id for page in pages)


# --- Where a future page stands, and its recheck (E11.7c, ADR 0081) --------------------------

S = FuturePageState


@pytest.mark.parametrize(
    ("published", "finished", "ready", "state"),
    [
        (True, True, True, S.PUBLISHED),
        (True, False, False, S.PUBLISHED),
        (False, False, False, S.CHECKING),
        (False, True, True, S.READY),
        (False, True, False, S.BLOCKED),
    ],
)
def test_the_state_of_a_future_page(published: bool, finished: bool, ready: bool, state: S):
    assert future_page_state(published=published, finished=finished, ready=ready) is state


@pytest.mark.parametrize(
    ("follows", "state", "archived", "excluded", "refusal"),
    [
        (True, S.BLOCKED, True, False, None),
        (False, S.BLOCKED, True, False, RecheckRefusal.FUTURE_PAGES_OFF),
        (True, S.PUBLISHED, True, False, RecheckRefusal.PAGE_PUBLISHED),
        (True, S.CHECKING, True, False, RecheckRefusal.RUN_IN_PROGRESS),
        (True, S.READY, True, False, RecheckRefusal.PAGE_NOT_BLOCKED),
        (True, None, True, False, RecheckRefusal.PAGE_NOT_BLOCKED),  # never a future page
        (True, S.BLOCKED, False, False, RecheckRefusal.PAGE_NOT_BLOCKED),  # withdrawn
        (True, S.BLOCKED, True, True, RecheckRefusal.PAGE_NOT_BLOCKED),
    ],
)
def test_only_a_blocked_page_of_a_request_that_follows_the_document_is_rechecked(
    follows: bool,
    state: S | None,
    archived: bool,
    excluded: bool,
    refusal: RecheckRefusal | None,
):
    found = recheck_refusal(follows=follows, state=state, archived=archived, excluded=excluded)
    assert found is refusal
