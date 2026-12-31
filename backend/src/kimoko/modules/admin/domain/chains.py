"""A journal chain as the resource of `audit.verify` and `audit.read` (SECURITY_MODEL.md §5.3, §11).

An organisation's chain (`org:<uuid>`), or the technical `platform` chain (`organization_id`
None), which only the platform context reaches (grant `platform_chain`, DB-04).
"""

from __future__ import annotations

from dataclasses import dataclass
from uuid import UUID


@dataclass(frozen=True, slots=True)
class AuditChain:
    organization_id: UUID | None

    @property
    def is_platform(self) -> bool:
        return self.organization_id is None
