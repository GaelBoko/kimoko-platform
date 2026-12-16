"""Event handlers of module `ingestion` (ARCH-02), loaded by every worker through `blueprint`.

`ingestion.verify_upload` (queue `ingest`, i.e. `worker-ingest`) checks a finished upload and
re-writes it encrypted (E3.3c; `services.verification`), then announces `UploadVerified`.
`ingestion.scan_upload` runs the antivirus on it (E3.4; `services.scan`).
`ingestion.make_derivatives` makes the thumbnails and light copies of a page once it is archived
(E6.3a; `services.derivatives`).
`ingestion.rerun_ocr` does it again on request, for a new engine (E6.4; `services.rerun`).
`ingestion.recognize_page` records the recognised text of a page once it is archived (E6.1;
`services.recognition`): native text, text layer of a PDF, OCR of images and scans, and the
transcription of recordings.

`PageArchived` belongs to `archiving`, a sibling layer: it is looked up by name in the event
registry (`core.events.event_class`), which the worker fills with every module's `events` before
loading the handlers, so that `ingestion` never imports `archiving`.
"""

from __future__ import annotations

import procrastinate

from kimoko.core.config import WorkerSettings
from kimoko.core.db import UnitOfWork
from kimoko.core.events import DomainEvent, Outbox, event_class
from kimoko.core.handlers import ReceivedEvent, event_handler
from kimoko.modules.ingestion.events import (
    PageRecognitionRequested,
    UploadCompleted,
    UploadVerified,
)
from kimoko.modules.ingestion.providers.clamd import ClamdScanner
from kimoko.modules.ingestion.providers.faster_whisper_transcriber import FasterWhisperTranscriber
from kimoko.modules.ingestion.providers.opus_derivatives import OpusDerivatives
from kimoko.modules.ingestion.providers.pypdf_extractor import PypdfExtractor
from kimoko.modules.ingestion.providers.tesseract_ocr import TesseractOcr
from kimoko.modules.ingestion.providers.webp_derivatives import WebpDerivatives
from kimoko.modules.ingestion.services.derivatives import PageDerivatives
from kimoko.modules.ingestion.services.recognition import PageRecognition
from kimoko.modules.ingestion.services.scan import UploadScanner
from kimoko.modules.ingestion.services.verification import UploadVerifier
from kimoko.modules.storage.api import (
    OrganizationKeys,
    ScanState,
    key_provider,
    object_store,
)

blueprint = procrastinate.Blueprint()
_pdf_extractor: PypdfExtractor | None = None
_ocr_engine: TesseractOcr | None = None
_transcriber_engine: FasterWhisperTranscriber | None = None
_derivative_maker: WebpDerivatives | None = None
_opus_reducer: OpusDerivatives | None = None


def _extractor() -> PypdfExtractor:
    """One pool of extraction processes per worker, started on first use."""
    global _pdf_extractor
    if _pdf_extractor is None:
        _pdf_extractor = PypdfExtractor()
    return _pdf_extractor


def _ocr() -> TesseractOcr:
    """One OCR engine per worker; its processes are started on first use (E6.1c)."""
    global _ocr_engine
    if _ocr_engine is None:
        _ocr_engine = TesseractOcr()
    return _ocr_engine


def _maker() -> WebpDerivatives:
    """One pool of reduction processes per worker, started on first use (E6.3a)."""
    global _derivative_maker
    if _derivative_maker is None:
        _derivative_maker = WebpDerivatives()
    return _derivative_maker


def _opus() -> OpusDerivatives:
    """One encoder per worker; `ffmpeg` is started per recording (E6.3b)."""
    global _opus_reducer
    if _opus_reducer is None:
        _opus_reducer = OpusDerivatives()
    return _opus_reducer


def _transcriber(settings: WorkerSettings) -> FasterWhisperTranscriber:
    """One transcription engine per worker; its process starts on first use (E6.1d)."""
    global _transcriber_engine
    if _transcriber_engine is None:
        _transcriber_engine = FasterWhisperTranscriber(
            model=settings.whisper_model, model_dir=settings.whisper_model_dir
        )
    return _transcriber_engine


def _settings(
    received: ReceivedEvent[UploadCompleted]
    | ReceivedEvent[UploadVerified]
    | ReceivedEvent[DomainEvent],
) -> WorkerSettings:
    settings = received.resources.settings
    if settings is None:
        raise RuntimeError("ingestion handlers run on a worker with storage settings")
    assert received.organization_id is not None  # an upload belongs to an organisation
    return settings


@event_handler(blueprint, UploadCompleted, name="ingestion.verify_upload", queue="ingest")
async def verify_upload(uow: UnitOfWork, received: ReceivedEvent[UploadCompleted]) -> None:
    settings = _settings(received)
    assert received.organization_id is not None
    verifier = UploadVerifier(object_store(settings), OrganizationKeys(key_provider(settings)))
    state = await verifier.verify(uow, received.organization_id, received.event.upload_id)
    if state is ScanState.SCANNING:  # a refused file goes no further
        await Outbox().add(uow, received.actor, UploadVerified(upload_id=received.event.upload_id))


@event_handler(blueprint, UploadVerified, name="ingestion.scan_upload", queue="ingest")
async def scan_upload(uow: UnitOfWork, received: ReceivedEvent[UploadVerified]) -> None:
    settings = _settings(received)
    assert received.organization_id is not None
    if settings.clamav_host is None or settings.clamav_port is None:
        raise RuntimeError("ingestion.scan_upload needs CLAMAV_HOST and CLAMAV_PORT")
    scanner = UploadScanner(
        object_store(settings),
        OrganizationKeys(key_provider(settings)),
        ClamdScanner(settings.clamav_host, settings.clamav_port),
    )
    await scanner.scan(uow, received.organization_id, received.event.upload_id)


def _recognition(settings: WorkerSettings) -> PageRecognition:
    return PageRecognition(
        store=object_store(settings),
        provider=key_provider(settings),
        extractor=_extractor(),
        ocr_engine=_ocr(),
        transcriber=_transcriber(settings),
    )


@event_handler(
    blueprint, event_class("PageArchived"), name="ingestion.recognize_page", queue="ingest"
)
async def recognize_page(uow: UnitOfWork, received: ReceivedEvent[DomainEvent]) -> None:
    assert received.organization_id is not None  # a page belongs to an organisation
    recognition = _recognition(_settings(received))
    await recognition.recognize(uow, received.organization_id, received.event.aggregate_id)


@event_handler(blueprint, PageRecognitionRequested, name="ingestion.rerun_ocr", queue="ingest")
async def rerun_ocr(uow: UnitOfWork, received: ReceivedEvent[PageRecognitionRequested]) -> None:
    """The text of an archived page made again, on request (E6.4): an engine or a version that
    has not read a block yet adds a text, the others are found again and do nothing."""
    assert received.organization_id is not None  # a page belongs to an organisation
    await _recognition(_settings(received)).recognize(
        uow, received.organization_id, received.event.page_id
    )


@event_handler(
    blueprint, event_class("PageArchived"), name="ingestion.make_derivatives", queue="ingest"
)
async def make_derivatives(uow: UnitOfWork, received: ReceivedEvent[DomainEvent]) -> None:
    assert received.organization_id is not None  # a page belongs to an organisation
    settings = _settings(received)
    derivatives = PageDerivatives(
        _maker(),
        store=object_store(settings),
        provider=key_provider(settings),
        audio=_opus(),
    )
    await derivatives.make(uow, received.organization_id, received.event.aggregate_id)
