"""Withdraw an archived page in direct SQL, as `PageWithdrawalService` does (H-02, ADR 0089).

`trg_page_withdrawn_approved` refuses `archived -> withdrawn` without a request approved twice:
the helper writes that request, moves the page, then marks the request executed. The caller's
connection is scoped to the page's organisation (`app.current_org_id`), as `app_rw` or as owner.
"""

from __future__ import annotations

from uuid import UUID

import asyncpg

from kimoko.core.ids import new_id


async def withdraw_page(
    conn: asyncpg.Connection,
    page: UUID,
    *,
    reason_code: str = "legal_obligation",
    reason_text: str = "Motif fictif",
    public_notice: str = "Page retirée",
    requested_by: UUID | None = None,
    approved_by_admin: UUID | None = None,
    approved_by_archivist: UUID | None = None,
    crypto_shred: bool = False,
) -> UUID:
    """The id of the executed request; the page is `withdrawn`.

    By default the author (or creator) of the page requests and approves as administrator, and
    another member approves as archivist; a test may name the people and the texts.
    """
    row = await conn.fetchrow(
        "SELECT organization_id, coalesce(archived_by, created_by) FROM app.page WHERE id = $1",
        page,
    )
    assert row is not None, "the page is not visible in the current scope"
    organization = row[0]
    requester = requested_by or row[1]
    # A request may already be open on the page (the seeded one): approve it instead of a second.
    request = await conn.fetchval(
        "SELECT id FROM app.page_withdrawal WHERE page_id = $1"
        " AND executed_at IS NULL AND cancelled_at IS NULL AND crypto_shred = $2",
        page,
        crypto_shred,
    )
    if request is None and crypto_shred:
        # `crypto_shred` is frozen once asked: cancel the seeded request and ask again.
        await conn.execute(
            "UPDATE app.page_withdrawal SET cancelled_at = now() WHERE page_id = $1"
            " AND executed_at IS NULL AND cancelled_at IS NULL",
            page,
        )
    if request is None:
        request = new_id()
        await conn.execute(
            "INSERT INTO app.page_withdrawal (id, organization_id, page_id, reason_code,"
            " reason_text, public_notice, crypto_shred, requested_by)"
            " VALUES ($1, $2, $3, $4, $5, $6, $7, $8)",
            request, organization, page, reason_code, reason_text, public_notice, crypto_shred,
            requester,
        )  # fmt: skip
    else:
        requester = await conn.fetchval(
            "SELECT requested_by FROM app.page_withdrawal WHERE id = $1", request
        )
    admin = approved_by_admin or requester
    # Two distinct approvers (`ck_withdrawal_distinct_approvers`): the admin, then anyone else.
    archivist = approved_by_archivist or await conn.fetchval(
        "SELECT id FROM app.app_user WHERE id <> $1 ORDER BY id LIMIT 1", admin
    )
    assert archivist is not None, "a second member is needed to approve a withdrawal"
    await conn.execute(
        "UPDATE app.page_withdrawal SET approved_by_admin = $2, approved_by_admin_at = now(),"
        " approved_by_archivist = $3, approved_by_archivist_at = now() WHERE id = $1",
        request, admin, archivist,
    )  # fmt: skip
    await conn.execute("UPDATE app.page SET state = 'withdrawn' WHERE id = $1", page)
    await conn.execute("UPDATE app.page_withdrawal SET executed_at = now() WHERE id = $1", request)
    return request
