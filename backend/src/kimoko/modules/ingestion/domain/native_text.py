"""The text a block already carries (E6.1a; H-20): no recognition engine involved.

Pure: a block of the sealed page goes in, the text to record comes out. The engine name and its
version identify the run (`uq_page_text_run`): a new extractor gets a new version, which adds a
row and moves `is_current` without touching the sealed page.
"""

from __future__ import annotations

from typing import Final

__all__ = ["ENGINE", "ENGINE_VERSION", "NATIVE_QUALITY", "native_text"]

ENGINE: Final = "native-text"
ENGINE_VERSION: Final = "1"
# The text was typed or imported as text, not read: it is as good as it gets (DB-14 score).
NATIVE_QUALITY: Final = 1.0


def native_text(block_type: str, plain_text: str | None) -> str | None:
    """The plain text of a `text` block; `None` for a block with no text to record.

    Images, PDF and audio carry no text of their own here: their recognition is OCR, the text
    layer of a PDF and transcription (E6.1b to E6.1d).
    """
    if block_type != "text" or plain_text is None:
        return None
    text = plain_text.strip()
    return text or None
