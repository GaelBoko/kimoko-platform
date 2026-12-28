"""Facade of module `documents`: the only entry point for other modules (ARCHITECTURE.md §6.3).

E12.4c: `erase_page_texts`, the text of the blocks of a page whose key is erased (ADR 0091).
E12.4b: `mark_page_withdrawn`, the documents side of executing a withdrawal (H-02).
E12.4b2: `read_blocks_left_unsourced`, the blocks a withdrawn page leaves « Non sourcé ».
E12.4b3: `PageWithdrawals`, the port `archiving` fills so that a withdrawn page shows its notice
and opens its quarantine to its two approvers.
E11.8: `NewBlock`, the blocks of the canary pages (`admin`).
E11.3b1: `read_publication_source`, what the publisher reads to make the public copy.
E10.2a: `read_publishable_document` and `read_scope_catalog`, for a publication request.
E9.2: `citation_text`, the citation of a search result.
E9.1: `readable_document_ids` and `visible_draft_page_ids`, the rights of the private search.
E8.1: `lock_for_seal`, `seal_state` and `mark_document_sealed`, the documents side of sealing.
E7.3c: `add_imported_draft`, the draft of a page an accepted import archives.
E7.3b: `validate_date`, `validate_labels`, `SENSITIVITIES` and the date and sensitivity schemas, for
the review of an import page.
E7.3a: `create_import_document`, `lock_import_document`, `document_brief` for an import.
E4.2: documents in construction (create, list, read, update), their rights rule and the
`DocumentTarget` the other modules of E4 build their own checks on.
E5.8: `require_archived_page` and `read_sealed_content`, for the verification of a seal.
E5.9: `bulk_archive_allowed`, shared by `can.archive_pages` and the grouped archiving.
E5.9: `PageSeals`, the port `archiving` fills so that a read of a page shows its seal.
E5.7b: `referenced_files`, for the purge of `working`.
E5.6: `read_bulk_selection` and `read_archived_page`, for the grouped archiving.
E5.4b: `reserve_page_number` and `mark_page_archived`, the documents side of archiving.
E5.3: `read_draft_snapshot`, the draft read for the archiving preview.
E4.5c: `ConsentUploadTarget` for the upload of a proof (`ingestion`).
E4.5a: sources (`SourceService`), stored by `provenance`.
E4.4: blocks (`BlockService`) and the `UploadedFiles` port that `ingestion` fills.
E4.3: pages in construction, and `DraftUploadTarget` / `has_invitation` for the upload of a block
file (`ingestion`).
"""

from __future__ import annotations

from kimoko.modules.documents.domain.blocks import SENSITIVITIES, NewBlock
from kimoko.modules.documents.domain.documents import bulk_archive_allowed
from kimoko.modules.documents.domain.pages import PageDate, validate_date, validate_labels
from kimoko.modules.documents.policies import (
    ConsentUploadTarget,
    DocumentTarget,
    DraftUploadTarget,
    ImportTarget,
    register_policies,
)
from kimoko.modules.documents.presentation import citation_out, citation_text, seal_out
from kimoko.modules.documents.repositories.catalog import CatalogBlock, CatalogPage
from kimoko.modules.documents.repositories.documents import has_invitation
from kimoko.modules.documents.schemas import CitationOut, PageDateModel, SealOut, SensitivityOut
from kimoko.modules.documents.services.archived import (
    erase_page_texts,
    mark_page_archived,
    mark_page_withdrawn,
    reserve_page_number,
)
from kimoko.modules.documents.services.blocks import BlockService, BlockView
from kimoko.modules.documents.services.bulk import (
    ArchivedColumns,
    read_archived_page,
    read_bulk_selection,
)
from kimoko.modules.documents.services.common import (
    PageSeal,
    PageSeals,
    PageWithdrawal,
    PageWithdrawals,
    UploadedFiles,
)
from kimoko.modules.documents.services.consents import ConsentView
from kimoko.modules.documents.services.documents import (
    DocumentDetail,
    DocumentPage,
    DocumentService,
    DocumentView,
)
from kimoko.modules.documents.services.file_references import referenced_files
from kimoko.modules.documents.services.imports import (
    ImportDocument,
    add_imported_draft,
    create_import_document,
    document_brief,
    lock_import_document,
)
from kimoko.modules.documents.services.pages import PageListing, PageService, PageView
from kimoko.modules.documents.services.publication_scope import (
    PublishableDocument,
    ScopeCatalog,
    read_block_texts,
    read_publishable_document,
    read_scope_catalog,
)
from kimoko.modules.documents.services.publication_source import (
    PublicationSource,
    SourceBlock,
    SourceDocument,
    SourcePage,
    SourcePageWithBlocks,
    read_blocks_left_unsourced,
    read_publication_source,
)
from kimoko.modules.documents.services.sealed import (
    SealedBlock,
    SealedContent,
    WithdrawalSubject,
    list_archived_page_ids,
    read_sealed_content,
    read_withdrawal_subject,
    require_archived_page,
)
from kimoko.modules.documents.services.sealing import (
    SealState,
    SealTarget,
    lock_for_seal,
    mark_document_sealed,
    seal_state,
)
from kimoko.modules.documents.services.search_scope import (
    readable_document_ids,
    visible_draft_page_ids,
)
from kimoko.modules.documents.services.snapshot import DraftSnapshot, read_draft_snapshot
from kimoko.modules.documents.services.sources import SourceService, SourceView

__all__ = [
    "SENSITIVITIES",
    "ArchivedColumns",
    "BlockService",
    "BlockView",
    "CatalogBlock",
    "CatalogPage",
    "CitationOut",
    "ConsentUploadTarget",
    "ConsentView",
    "DocumentDetail",
    "DocumentPage",
    "DocumentService",
    "DocumentTarget",
    "DocumentView",
    "DraftSnapshot",
    "DraftUploadTarget",
    "ImportDocument",
    "ImportTarget",
    "NewBlock",
    "PageDate",
    "PageDateModel",
    "PageListing",
    "PageSeal",
    "PageSeals",
    "PageService",
    "PageView",
    "PageWithdrawal",
    "PageWithdrawals",
    "PublicationSource",
    "PublishableDocument",
    "ScopeCatalog",
    "SealOut",
    "SealState",
    "SealTarget",
    "SealedBlock",
    "SealedContent",
    "SensitivityOut",
    "SourceBlock",
    "SourceDocument",
    "SourcePage",
    "SourcePageWithBlocks",
    "SourceService",
    "SourceView",
    "UploadedFiles",
    "WithdrawalSubject",
    "add_imported_draft",
    "bulk_archive_allowed",
    "citation_out",
    "citation_text",
    "create_import_document",
    "document_brief",
    "erase_page_texts",
    "has_invitation",
    "list_archived_page_ids",
    "lock_for_seal",
    "lock_import_document",
    "mark_document_sealed",
    "mark_page_archived",
    "mark_page_withdrawn",
    "read_archived_page",
    "read_block_texts",
    "read_blocks_left_unsourced",
    "read_bulk_selection",
    "read_draft_snapshot",
    "read_publication_source",
    "read_publishable_document",
    "read_scope_catalog",
    "read_sealed_content",
    "read_withdrawal_subject",
    "readable_document_ids",
    "referenced_files",
    "register_policies",
    "require_archived_page",
    "reserve_page_number",
    "seal_out",
    "seal_state",
    "validate_date",
    "validate_labels",
    "visible_draft_page_ids",
]
