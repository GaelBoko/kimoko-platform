"""Facade of module `admin`: the only entry point for other modules (ARCHITECTURE.md §6.3).

E2.2b: reports of journal chain verifications (`AuditVerificationService`).
"""

from __future__ import annotations

from kimoko.modules.admin.repositories.verifications import VerificationRecord
from kimoko.modules.admin.services.audit_verification import (
    AuditVerificationError,
    AuditVerificationService,
)

__all__ = ("AuditVerificationError", "AuditVerificationService", "VerificationRecord")
