"""`kimoko bootstrap` use case (E1.5f, DATABASE_DESIGN.md §18.2): real PostgreSQL with `app_rw`,
in-memory identity provider."""

from __future__ import annotations

from uuid import UUID

import pytest
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from kimoko.core.errors import ErrorCode, KimokoError
from kimoko.core.security.tokens import VerifiedToken
from kimoko.modules.identity.api import (
    AuthenticationService,
    BootstrapRequest,
    BootstrapService,
    MainOrganizationConflictError,
    TenancyService,
)
from tests.fixtures.audit import journal, operations
from tests.fixtures.identity import owner_connection
from tests.fixtures.keycloak import InMemoryIdentityProvider
from tests.fixtures.postgres import KimokoPostgres

pytestmark = pytest.mark.docker

REQUEST = BootstrapRequest(
    slug="plateforme",
    name="Plateforme fictive",
    hosting_country="CG",
    admin_email="Admin@Example.org",
)


async def _platform_roles(pg: KimokoPostgres, user: UUID) -> set[str]:
    conn = await owner_connection(pg)
    try:
        rows = await conn.fetch("SELECT role_code FROM app.platform_role WHERE user_id = $1", user)
    finally:
        await conn.close()
    return {row["role_code"] for row in rows}


async def test_bootstrap_creates_the_main_organization_and_its_first_administrator(
    kimoko_postgres_at_head: KimokoPostgres,
    sessions: async_sessionmaker[AsyncSession],
    identity_provider: InMemoryIdentityProvider,
):
    result = await BootstrapService(sessions, identity_provider).run(REQUEST)

    assert result.organization_created
    assert result.account_created
    assert result.setup_email_sent
    assert set(result.roles_granted) == {"visitor", "org_admin", "platform_operator"}
    account = identity_provider.accounts["admin@example.org"]
    assert identity_provider.setup_emails == [account.subject]
    assert identity_provider.mfa_required == {account.subject}  # H-27: sensitive roles

    # The administrator then signs in: no second provisioning, the roles come from the database.
    token = VerifiedToken(
        subject=account.subject, email=account.email, display_name=None, locale=None, mfa=True
    )
    user = await AuthenticationService(sessions).authenticate(token)
    assert user.id == result.user_id
    context = await TenancyService(sessions).organization_context(user, result.organization_id)
    assert context.roles == frozenset({"visitor", "org_admin"})
    assert await _platform_roles(kimoko_postgres_at_head, user.id) == {"platform_operator"}

    # INV-6: the organisation's part in its chain, the platform role in the `platform` chain.
    org_entries = await journal(kimoko_postgres_at_head, result.organization_id)
    assert operations(org_entries) == ["USER_PROVISIONED", "ROLE_GRANTED", "ROLE_GRANTED"]
    assert [e.details.get("role") for e in org_entries[1:]] == ["visitor", "org_admin"]
    assert {(e.actor_id, e.actor_role, e.actor_system) for e in org_entries} == {
        (None, None, "system:bootstrap")
    }
    [platform_entry] = await journal(kimoko_postgres_at_head, None)
    assert (platform_entry.operation, platform_entry.object_id, platform_entry.details) == (
        "ROLE_GRANTED",
        user.id,
        {"role": "platform_operator"},
    )


async def test_bootstrap_is_idempotent(
    kimoko_postgres_at_head: KimokoPostgres,
    sessions: async_sessionmaker[AsyncSession],
    identity_provider: InMemoryIdentityProvider,
):
    first = await BootstrapService(sessions, identity_provider).run(REQUEST)
    again = await BootstrapService(sessions, identity_provider).run(REQUEST)
    assert (again.organization_id, again.user_id) == (first.organization_id, first.user_id)
    assert not again.organization_created
    assert not again.account_created
    assert not again.setup_email_sent
    assert again.roles_granted == ()
    assert len(identity_provider.setup_emails) == 1
    pg = kimoko_postgres_at_head
    assert len(await journal(pg, first.organization_id)) == 3  # nothing new journalled
    assert len(await journal(pg, None)) == 1


async def test_bootstrap_links_an_existing_account_and_member(
    kimoko_postgres_at_head: KimokoPostgres,
    sessions: async_sessionmaker[AsyncSession],
    identity_provider: InMemoryIdentityProvider,
    main_org: UUID,
):
    # A Keycloak account that already signed in as a visitor (development accounts, recovery).
    account = await identity_provider.create_account("admin@example.org")
    token = VerifiedToken(
        subject=account.subject, email=account.email, display_name="A", locale="fr", mfa=False
    )
    visitor = await AuthenticationService(sessions).authenticate(token)
    request = BootstrapRequest(
        slug="plateforme", name="x", hosting_country="CG", admin_email="admin@example.org"
    )

    result = await BootstrapService(sessions, identity_provider).run(request)

    assert result.organization_id == main_org
    assert result.user_id == visitor.id
    assert not result.organization_created
    assert not result.account_created
    assert identity_provider.setup_emails == []
    assert set(result.roles_granted) == {"org_admin", "platform_operator"}
    # The member was provisioned by their own sign-in; the bootstrap adds only its roles.
    entries = await journal(kimoko_postgres_at_head, main_org)
    assert operations(entries) == ["USER_PROVISIONED", "ROLE_GRANTED"]
    assert (entries[0].actor_id, entries[1].actor_system) == (visitor.id, "system:bootstrap")


async def test_another_main_organization_is_a_refusal(
    sessions: async_sessionmaker[AsyncSession],
    identity_provider: InMemoryIdentityProvider,
    main_org: UUID,
):
    request = BootstrapRequest(
        slug="autre", name="x", hosting_country="CG", admin_email="admin@example.org"
    )
    with pytest.raises(MainOrganizationConflictError):
        await BootstrapService(sessions, identity_provider).run(request)
    assert identity_provider.accounts == {}


async def test_a_setup_email_failure_does_not_stop_the_bootstrap(
    sessions: async_sessionmaker[AsyncSession], identity_provider: InMemoryIdentityProvider
):
    async def no_mail_relay(subject: str) -> None:
        raise KimokoError(ErrorCode.SERVICE_UNAVAILABLE)

    identity_provider.send_setup_email = no_mail_relay  # type: ignore[method-assign]
    result = await BootstrapService(sessions, identity_provider).run(REQUEST)
    assert result.account_created
    assert not result.setup_email_sent
    assert "org_admin" in result.roles_granted
