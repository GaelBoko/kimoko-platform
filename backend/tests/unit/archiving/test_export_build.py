"""The stream of an export package, its limits and its right (E13.4b, ADR 0093; INV-11)."""

from __future__ import annotations

import hashlib
import io
import zipfile
from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta

import pytest

from kimoko.core.ids import new_id
from kimoko.core.security.permissions import Grant
from kimoko.core.tenancy import TenantContext
from kimoko.modules.archiving.domain.export_limits import ExportLimits
from kimoko.modules.archiving.domain.export_package import ExportFile, ExportIntegrityError
from kimoko.modules.archiving.policies import DocumentExportRule
from kimoko.modules.archiving.services.export_build import zip_stream
from kimoko.modules.documents.api import DocumentTarget

AT = datetime(2026, 12, 30, 9, 0, tzinfo=UTC)
CLEAR = b"une page scellee" * 1000


async def _zip(actual: bytes, expected: bytes = CLEAR) -> bytes:
    async def read() -> AsyncIterator[bytes]:
        yield actual[:100]
        yield actual[100:]

    digest = hashlib.sha256(expected).hexdigest()
    file = ExportFile("block_text", "1", "application/json", digest, len(expected))
    entries = [("data/a.json", file, read)]
    return b"".join([c async for c in zip_stream(entries, {"bagit.txt": b"tag"}, AT)])


async def test_the_streamed_zip_is_readable_with_payload_and_tags():
    with zipfile.ZipFile(io.BytesIO(await _zip(CLEAR))) as bag:
        assert bag.testzip() is None
        assert bag.read("data/a.json") == CLEAR
        assert bag.read("bagit.txt") == b"tag"


@pytest.mark.parametrize("altered", [CLEAR[:-1], CLEAR + b"x", b"X" + CLEAR[1:]])
async def test_content_that_differs_from_the_seal_is_refused(altered: bytes):
    with pytest.raises(ExportIntegrityError):
        await _zip(altered)


@pytest.mark.parametrize("value", [None, True, "3", 0, -1, 31])
def test_an_invalid_limit_keeps_the_default(value: object):
    limits = ExportLimits.from_settings({"export.ttl_days": value, "export.max_bytes": 6 * 1024**3})
    assert limits == ExportLimits(timedelta(days=7), 5 * 1024**3)


def test_an_organisation_may_lower_the_limits():
    limits = ExportLimits.from_settings({"export.ttl_days": 2, "export.max_bytes": 10})
    assert limits == ExportLimits(timedelta(days=2), 10)


def test_the_author_and_the_archivist_of_the_organisation_export():
    org, author, other = new_id(), new_id(), new_id()
    target = DocumentTarget(org, author, False, "org", "archived", frozenset({other}))
    rule = DocumentExportRule()

    def allows(user: object, grant: Grant, organization: object = org) -> bool:
        context = TenantContext.for_member(organization, user, ["author"], mfa=True)  # type: ignore[arg-type]
        return rule.allows(context, grant, target)

    assert allows(author, Grant.OWN)
    assert allows(other, Grant.ALL)
    assert not allows(other, Grant.OWN)
    assert not allows(author, Grant.ALL, new_id())
