"""Facade of module `admin`: the only entry point for other modules (ARCHITECTURE.md §6.3).

E2.2b: reports of journal chain verifications (`AuditVerificationService`) and the rule of
`audit.verify` (`register_policies`, called by `main_api.build_app`).
E11.8: the canary organisation (`CanaryOrganizationService`, `kimoko bootstrap-canary`, SEC-19).
"""

from __future__ import annotations

from kimoko.modules.admin.policies import register_policies
from kimoko.modules.admin.repositories.verifications import VerificationRecord
from kimoko.modules.admin.services.audit_verification import (
    AuditVerificationError,
    AuditVerificationService,
)
from kimoko.modules.admin.services.canary import (
    CANARY_WORD,
    CanaryOrganizationService,
    CanaryRequest,
    CanaryResult,
)

__all__ = (
    "CANARY_WORD",
    "AuditVerificationError",
    "AuditVerificationService",
    "CanaryOrganizationService",
    "CanaryRequest",
    "CanaryResult",
    "VerificationRecord",
    "register_policies",
)
