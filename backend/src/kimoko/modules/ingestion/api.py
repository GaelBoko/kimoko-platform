"""Facade of module `ingestion`: the only entry point for other modules (ARCHITECTURE.md §6.3).

`OwnUploads` (E4.4): who uploaded a block file, asked by `documents` through its port.
Uploads (E3.3): `UploadPurpose`, `UploadService`, `UploadRecord`, the announce rules and the policy
registration. Verification, antivirus, conversion and OCR join in the following tasks.
`PageTextUpdated` (E6.1): the event the search index will react to.
`RecognitionRequests` (E6.4): the command that asks for the text of archived pages to be made again.
`WebpDerivatives` (E11.2c1): the publisher re-encodes the images of a public copy the same way.
`read_word_positions` (E11.3b3): the decrypted word positions of pages, for the public copy.
"""

from __future__ import annotations

from kimoko.modules.ingestion.domain.derivatives import (
    MAX_PIXELS,
    Derivative,
    DerivativeError,
    DerivativeKind,
)
from kimoko.modules.ingestion.domain.uploads import (
    UploadPurpose,
    allowed_media_types,
    file_limit,
    part_size_for,
    validate_announcement,
)
from kimoko.modules.ingestion.events import PageRecognitionRequested, PageTextUpdated
from kimoko.modules.ingestion.policies import UploadTarget, register_policies
from kimoko.modules.ingestion.providers.webp_derivatives import WebpDerivatives
from kimoko.modules.ingestion.repositories.uploads import UploadRecord
from kimoko.modules.ingestion.services.ownership import OwnUploads
from kimoko.modules.ingestion.services.publication_texts import (
    RecognizedText,
    WordPositionsError,
    read_recognized_texts,
    read_word_positions,
)
from kimoko.modules.ingestion.services.rerun import RecognitionRequests, RequestReport
from kimoko.modules.ingestion.services.uploads import PartUrl, UploadPlan, UploadService
from kimoko.modules.ingestion.services.working_files import WorkingFileUse

__all__ = [
    "MAX_PIXELS",
    "Derivative",
    "DerivativeError",
    "DerivativeKind",
    "OwnUploads",
    "PageRecognitionRequested",
    "PageTextUpdated",
    "PartUrl",
    "RecognitionRequests",
    "RecognizedText",
    "RequestReport",
    "UploadPlan",
    "UploadPurpose",
    "UploadRecord",
    "UploadService",
    "UploadTarget",
    "WebpDerivatives",
    "WordPositionsError",
    "WorkingFileUse",
    "allowed_media_types",
    "file_limit",
    "part_size_for",
    "read_recognized_texts",
    "read_word_positions",
    "register_policies",
    "validate_announcement",
]
