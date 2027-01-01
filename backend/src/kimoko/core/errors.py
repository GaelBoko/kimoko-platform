"""Typed business errors and their `application/problem+json` form (API_SPECIFICATION.md §4, §13).

A service raises `KimokoError(ErrorCode.X)` (or a subclass); a single handler converts it into
RFC 9457 problem details. The `code` is the stable contract tested by clients; `title` and
`detail` come from the i18n catalogues (`errors.<CODE>.title`, `errors.<CODE>.detail`).
"""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Final

from kimoko.core import correlation, i18n

PROBLEM_CONTENT_TYPE: Final = "application/problem+json"
# Relative URI (RFC 9457 §3.1.1), stable and derived from the code.
PROBLEM_TYPE_PREFIX: Final = "/problems/"


class ErrorCode(StrEnum):
    VALIDATION_ERROR = "VALIDATION_ERROR"
    MALFORMED_REQUEST = "MALFORMED_REQUEST"
    ORGANIZATION_REQUIRED = "ORGANIZATION_REQUIRED"
    INVALID_CURSOR = "INVALID_CURSOR"
    UNAUTHENTICATED = "UNAUTHENTICATED"
    FORBIDDEN_ACTION = "FORBIDDEN_ACTION"
    MFA_REQUIRED = "MFA_REQUIRED"
    NOT_FOUND = "NOT_FOUND"
    PAGE_SEALED = "PAGE_SEALED"
    DOCUMENT_SEALED = "DOCUMENT_SEALED"
    ARCHIVE_TOKEN_INVALID = "ARCHIVE_TOKEN_INVALID"  # noqa: S105 - error code, not a secret
    ARCHIVE_TOKEN_STALE = "ARCHIVE_TOKEN_STALE"  # noqa: S105 - error code, not a secret
    ARCHIVE_PRECHECK_FAILED = "ARCHIVE_PRECHECK_FAILED"
    ARCHIVE_CONFIRMATION_REQUIRED = "ARCHIVE_CONFIRMATION_REQUIRED"
    PAGE_TOO_LARGE = "PAGE_TOO_LARGE"  # ADR 0031
    BULK_ORDER_INVALID = "BULK_ORDER_INVALID"
    DRAFT_PAGES_REMAIN = "DRAFT_PAGES_REMAIN"
    NO_ARCHIVED_PAGE = "NO_ARCHIVED_PAGE"
    SEAL_CONFIRMATION_INVALID = "SEAL_CONFIRMATION_INVALID"
    SLUG_TAKEN = "SLUG_TAKEN"
    SLUG_FROZEN = "SLUG_FROZEN"
    ERRATUM_TARGET_INVALID = "ERRATUM_TARGET_INVALID"
    REORDER_SET_MISMATCH = "REORDER_SET_MISMATCH"
    FILE_NOT_CLEAN = "FILE_NOT_CLEAN"
    FILE_TOO_LARGE = "FILE_TOO_LARGE"
    UNSUPPORTED_MEDIA_TYPE = "UNSUPPORTED_MEDIA_TYPE"
    UPLOAD_HASH_MISMATCH = "UPLOAD_HASH_MISMATCH"
    UPLOAD_INCOMPLETE = "UPLOAD_INCOMPLETE"
    UPLOAD_EXPIRED = "UPLOAD_EXPIRED"
    IMPORT_IN_PROGRESS = "IMPORT_IN_PROGRESS"
    IMPORT_NOT_REVIEWABLE = "IMPORT_NOT_REVIEWABLE"
    IMPORT_PAGES_NOT_REVIEWED = "IMPORT_PAGES_NOT_REVIEWED"
    SOURCE_PAGE_NOT_ARCHIVED = "SOURCE_PAGE_NOT_ARCHIVED"
    DOCUMENTED_FACT_REQUIRES_ARCHIVED_SOURCE = "DOCUMENTED_FACT_REQUIRES_ARCHIVED_SOURCE"
    VALIDATION_TRANSITION_FORBIDDEN = "VALIDATION_TRANSITION_FORBIDDEN"
    AI_CANNOT_VALIDATE = "AI_CANNOT_VALIDATE"
    CONSENT_REQUIRED = "CONSENT_REQUIRED"
    CONSENT_PROOF_REQUIRED = "CONSENT_PROOF_REQUIRED"
    CONSENT_ALREADY_REVOKED = "CONSENT_ALREADY_REVOKED"
    SCOPE_NOT_ARCHIVED = "SCOPE_NOT_ARCHIVED"
    SACRED_NOT_PUBLISHABLE = "SACRED_NOT_PUBLISHABLE"
    DECLARATION_REQUIRED = "DECLARATION_REQUIRED"
    RIGHTS_REQUIRED = "RIGHTS_REQUIRED"
    PUBLICATION_INVALID_TRANSITION = "PUBLICATION_INVALID_TRANSITION"
    CHECK_NOT_OVERRIDABLE = "CHECK_NOT_OVERRIDABLE"
    POLICY_NOT_WEAKENABLE = "POLICY_NOT_WEAKENABLE"
    REPORT_ALREADY_HANDLED = "REPORT_ALREADY_HANDLED"
    WITHDRAWAL_ALREADY_OPEN = "WITHDRAWAL_ALREADY_OPEN"
    WITHDRAWAL_ALREADY_EXECUTED = "WITHDRAWAL_ALREADY_EXECUTED"
    WITHDRAWAL_APPROVAL_INVALID = "WITHDRAWAL_APPROVAL_INVALID"
    PAGE_NOT_ARCHIVED = "PAGE_NOT_ARCHIVED"
    EXPORT_IN_PROGRESS = "EXPORT_IN_PROGRESS"  # E13.4b, one export at a time (C9)
    LAST_ORG_ADMIN = "LAST_ORG_ADMIN"
    MEMBER_ALREADY_EXISTS = "MEMBER_ALREADY_EXISTS"
    OFFLINE_IRREVERSIBLE_FORBIDDEN = "OFFLINE_IRREVERSIBLE_FORBIDDEN"
    DEPENDENCY_FAILED = "DEPENDENCY_FAILED"
    IDEMPOTENCY_KEY_REQUIRED = "IDEMPOTENCY_KEY_REQUIRED"
    IDEMPOTENCY_KEY_REUSED = "IDEMPOTENCY_KEY_REUSED"
    PRECONDITION_REQUIRED = "PRECONDITION_REQUIRED"
    VERSION_CONFLICT = "VERSION_CONFLICT"
    PAYLOAD_TOO_LARGE = "PAYLOAD_TOO_LARGE"
    REPORT_CHALLENGE_INVALID = "REPORT_CHALLENGE_INVALID"  # API-18, ADR 0086
    RATE_LIMITED = "RATE_LIMITED"
    QUOTA_EXCEEDED = "QUOTA_EXCEEDED"
    PREVIEW_TIMEOUT = "PREVIEW_TIMEOUT"
    SERVICE_UNAVAILABLE = "SERVICE_UNAVAILABLE"
    INTERNAL_ERROR = "INTERNAL_ERROR"


_STATUS_BY_CODE: Final[Mapping[ErrorCode, int]] = {
    ErrorCode.VALIDATION_ERROR: 422,
    ErrorCode.MALFORMED_REQUEST: 400,
    ErrorCode.ORGANIZATION_REQUIRED: 400,
    ErrorCode.INVALID_CURSOR: 400,
    ErrorCode.REPORT_CHALLENGE_INVALID: 400,
    ErrorCode.UNAUTHENTICATED: 401,
    ErrorCode.FORBIDDEN_ACTION: 403,
    ErrorCode.MFA_REQUIRED: 403,
    ErrorCode.NOT_FOUND: 404,
    ErrorCode.PAGE_SEALED: 409,
    ErrorCode.DOCUMENT_SEALED: 409,
    ErrorCode.ARCHIVE_TOKEN_INVALID: 409,
    ErrorCode.ARCHIVE_TOKEN_STALE: 409,
    ErrorCode.ARCHIVE_PRECHECK_FAILED: 422,
    ErrorCode.ARCHIVE_CONFIRMATION_REQUIRED: 422,
    ErrorCode.BULK_ORDER_INVALID: 422,
    ErrorCode.DRAFT_PAGES_REMAIN: 409,
    ErrorCode.NO_ARCHIVED_PAGE: 409,
    ErrorCode.SEAL_CONFIRMATION_INVALID: 422,
    ErrorCode.SLUG_TAKEN: 409,
    ErrorCode.SLUG_FROZEN: 409,
    ErrorCode.ERRATUM_TARGET_INVALID: 422,
    ErrorCode.REORDER_SET_MISMATCH: 422,
    ErrorCode.FILE_NOT_CLEAN: 422,
    ErrorCode.FILE_TOO_LARGE: 422,
    ErrorCode.UNSUPPORTED_MEDIA_TYPE: 415,
    ErrorCode.UPLOAD_HASH_MISMATCH: 422,
    ErrorCode.UPLOAD_INCOMPLETE: 422,
    ErrorCode.UPLOAD_EXPIRED: 409,
    ErrorCode.IMPORT_IN_PROGRESS: 409,
    ErrorCode.IMPORT_NOT_REVIEWABLE: 409,
    ErrorCode.IMPORT_PAGES_NOT_REVIEWED: 422,
    ErrorCode.SOURCE_PAGE_NOT_ARCHIVED: 422,
    ErrorCode.DOCUMENTED_FACT_REQUIRES_ARCHIVED_SOURCE: 422,
    ErrorCode.VALIDATION_TRANSITION_FORBIDDEN: 403,
    ErrorCode.AI_CANNOT_VALIDATE: 403,
    ErrorCode.CONSENT_REQUIRED: 422,
    ErrorCode.CONSENT_PROOF_REQUIRED: 422,
    ErrorCode.CONSENT_ALREADY_REVOKED: 409,
    ErrorCode.SCOPE_NOT_ARCHIVED: 422,
    ErrorCode.SACRED_NOT_PUBLISHABLE: 422,
    ErrorCode.DECLARATION_REQUIRED: 422,
    ErrorCode.RIGHTS_REQUIRED: 422,
    ErrorCode.PUBLICATION_INVALID_TRANSITION: 409,
    ErrorCode.CHECK_NOT_OVERRIDABLE: 409,
    ErrorCode.POLICY_NOT_WEAKENABLE: 409,
    ErrorCode.REPORT_ALREADY_HANDLED: 409,
    ErrorCode.WITHDRAWAL_ALREADY_OPEN: 409,
    ErrorCode.WITHDRAWAL_ALREADY_EXECUTED: 409,
    ErrorCode.WITHDRAWAL_APPROVAL_INVALID: 403,
    ErrorCode.PAGE_NOT_ARCHIVED: 409,
    ErrorCode.EXPORT_IN_PROGRESS: 409,
    ErrorCode.LAST_ORG_ADMIN: 409,
    ErrorCode.MEMBER_ALREADY_EXISTS: 409,
    ErrorCode.OFFLINE_IRREVERSIBLE_FORBIDDEN: 422,
    ErrorCode.DEPENDENCY_FAILED: 422,
    ErrorCode.IDEMPOTENCY_KEY_REQUIRED: 428,
    ErrorCode.IDEMPOTENCY_KEY_REUSED: 409,
    ErrorCode.PRECONDITION_REQUIRED: 428,
    ErrorCode.VERSION_CONFLICT: 412,
    ErrorCode.PAYLOAD_TOO_LARGE: 413,
    ErrorCode.PAGE_TOO_LARGE: 413,
    ErrorCode.RATE_LIMITED: 429,
    ErrorCode.QUOTA_EXCEEDED: 429,
    ErrorCode.PREVIEW_TIMEOUT: 503,
    ErrorCode.SERVICE_UNAVAILABLE: 503,
    ErrorCode.INTERNAL_ERROR: 500,
}


def http_status(code: ErrorCode) -> int:
    return _STATUS_BY_CODE[code]


@dataclass(frozen=True, slots=True)
class FieldError:
    field: str
    code: str
    message: str


@dataclass(eq=False)
class KimokoError(Exception):
    """A business or API error with a stable code.

    `detail_params` fill the translated `detail`; `extensions` are documented per code
    (`checks`, `draft_page_ids`, `server_version`, `retry_after`). Neither may carry documentary
    content of a resource the caller cannot read.
    """

    code: ErrorCode
    detail_params: Mapping[str, object] = field(default_factory=dict)
    extensions: Mapping[str, object] = field(default_factory=dict)
    field_errors: Sequence[FieldError] = ()

    def __post_init__(self) -> None:
        super().__init__(self.code.value)

    @property
    def status(self) -> int:
        return http_status(self.code)


class NotFoundError(KimokoError):
    """Absent **or** inaccessible resource: identical response in both cases (INV-5)."""

    def __init__(self) -> None:
        super().__init__(ErrorCode.NOT_FOUND)


def to_problem(
    error: KimokoError,
    *,
    locale: str = i18n.DEFAULT_LOCALE,
    instance: str | None = None,
    status: int | None = None,
) -> dict[str, object]:
    """Problem details body. `status` overrides the code's default only for raw HTTP errors."""
    code = error.code
    detail_key = f"errors.{code.value}.detail"
    problem: dict[str, object] = {
        "type": PROBLEM_TYPE_PREFIX + code.value.lower().replace("_", "-"),
        "title": i18n.translate(f"errors.{code.value}.title", locale),
        "status": status or error.status,
        "code": code.value,
        "detail": (
            i18n.translate(detail_key, locale, **error.detail_params)
            if i18n.has_message(detail_key)
            else None
        ),
        "instance": instance,
        "request_id": correlation.current_request_id(),
        "errors": [
            {"field": fe.field, "code": fe.code, "message": fe.message} for fe in error.field_errors
        ],
    }
    for key, value in error.extensions.items():
        if key in problem:
            raise ValueError(f"Extension {key!r} would overwrite a standard problem field")
        problem[key] = value
    return problem


# --- Database errors (DATABASE_DESIGN.md §14) ----------------------------------------------

# Trigger messages that are business outcomes a user can meet. Other trigger messages
# (append_only, seal_mismatch, page_key_immutable, ...) reveal a defect in the code: they become
# INTERNAL_ERROR and must raise an alert.
_DB_MESSAGE_CODES: Final[Mapping[str, ErrorCode]] = {
    "page_sealed": ErrorCode.PAGE_SEALED,
    "document_sealed": ErrorCode.DOCUMENT_SEALED,
    "draft_pages_remain": ErrorCode.DRAFT_PAGES_REMAIN,
    "no_archived_page": ErrorCode.NO_ARCHIVED_PAGE,
    "slug_frozen": ErrorCode.SLUG_FROZEN,
    "erratum_target_invalid": ErrorCode.ERRATUM_TARGET_INVALID,
    "file_not_clean": ErrorCode.FILE_NOT_CLEAN,
    "source_page_not_archived": ErrorCode.SOURCE_PAGE_NOT_ARCHIVED,
    "documented_fact_requires_archived_source": (
        ErrorCode.DOCUMENTED_FACT_REQUIRES_ARCHIVED_SOURCE
    ),
    "scope_not_archived": ErrorCode.SCOPE_NOT_ARCHIVED,
    "publication_scope_frozen": ErrorCode.PUBLICATION_INVALID_TRANSITION,  # E10.2a
    "policy_blocking_disabled": ErrorCode.POLICY_NOT_WEAKENABLE,  # E10.4b, API-12
    "policy_inactive_enabled": ErrorCode.POLICY_NOT_WEAKENABLE,
    "page_not_archived": ErrorCode.PAGE_NOT_ARCHIVED,  # E12.4a, H-02
}
# Unique constraints a user can meet, by name (a duplicate key is a business outcome there).
_DB_CONSTRAINT_CODES: Final[Mapping[str, ErrorCode]] = {
    "uq_document_org_slug": ErrorCode.SLUG_TAKEN,
    "uq_imported_file_active_document": ErrorCode.IMPORT_IN_PROGRESS,  # R13
    "uq_publication_policy_org": ErrorCode.VERSION_CONFLICT,  # E10.4b: two versions at once
    "uq_page_withdrawal_open": ErrorCode.WITHDRAWAL_ALREADY_OPEN,  # E12.4a: one open request
    "uq_document_export_in_progress": ErrorCode.EXPORT_IN_PROGRESS,  # E13.4b (C9)
}
_UNIQUE_VIOLATION_SQLSTATE: Final = "23505"
_UNIQUE_CONSTRAINT = re.compile(r'unique constraint "([a-z][a-z0-9_]*)"')
_RAISE_EXCEPTION_SQLSTATE: Final = "P0001"
_TRIGGER_MESSAGE = re.compile(r"^[a-z][a-z0-9_]*$")


@dataclass(frozen=True, slots=True)
class DatabaseErrorTranslation:
    error: KimokoError
    known: bool  # False: unexpected database error, to be logged as an alert


def translate_database_error(sqlstate: str | None, message: str | None) -> DatabaseErrorTranslation:
    """Map a PostgreSQL error raised by a trigger (`RAISE ... MESSAGE = '<code>'`) to a code."""
    if sqlstate == _RAISE_EXCEPTION_SQLSTATE and message is not None:
        stable = message.strip()
        if stable == "continuation_cycle":  # E8.4: the same 422 as the service check
            return DatabaseErrorTranslation(
                KimokoError(
                    ErrorCode.VALIDATION_ERROR,
                    field_errors=[FieldError("continues_document_id", "CYCLE", "cycle")],
                ),
                known=True,
            )
        if _TRIGGER_MESSAGE.fullmatch(stable) and stable in _DB_MESSAGE_CODES:
            return DatabaseErrorTranslation(KimokoError(_DB_MESSAGE_CODES[stable]), known=True)
    if sqlstate == _UNIQUE_VIOLATION_SQLSTATE and message is not None:
        found = _UNIQUE_CONSTRAINT.search(message)
        if found is not None and found.group(1) in _DB_CONSTRAINT_CODES:
            return DatabaseErrorTranslation(
                KimokoError(_DB_CONSTRAINT_CODES[found.group(1)]), known=True
            )
    return DatabaseErrorTranslation(KimokoError(ErrorCode.INTERNAL_ERROR), known=False)
