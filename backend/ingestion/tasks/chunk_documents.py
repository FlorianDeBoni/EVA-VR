import logging
from collections.abc import Callable
from pathlib import Path

from pypdf import PdfReader

from backend.ingestion.store import IngestionStore
from backend.ingestion.tasks.list_documents import DOCUMENTS_DIR
from backend.src.settings.LogManager import LogManager

# pypdf reports every oddity of a PDF (fonts, xref tables): hundreds of lines that are not errors.
logging.getLogger("pypdf").setLevel(logging.ERROR)


def read_pdf_pages(path: Path) -> list[str]:
    """The text of each page of a PDF, in order."""
    return [page.extract_text() or "" for page in PdfReader(path).pages]


def clean(text: str) -> str:
    """The text without the NUL characters Postgres refuses, and without surrounding blanks."""
    return text.replace("\x00", "").strip()


class ChunkDocumentsTask:
    """Task 2: cut every document not chunked yet into chunks: one page, one chunk.

    A page without text (a picture, a blank page) gives no chunk. A document that cannot
    be read is reported and skipped, the others go on. `read_pages` can be replaced in tests.
    """

    def __init__(
        self,
        store: IngestionStore,
        documents_dir: Path = DOCUMENTS_DIR,
        read_pages: Callable[[Path], list[str]] = read_pdf_pages,
    ) -> None:
        self.store = store
        self.documents_dir = documents_dir
        self.read_pages = read_pages
        self.logger = LogManager.get_logger(__name__)

    def run(self) -> tuple[int, list[str]]:
        """Return the number of chunks created and the documents that failed."""
        created, failures = 0, []
        for document in self.store.documents_to_chunk():
            filepath = document["filepath"]
            try:
                texts = self.read_pages(self.documents_dir / filepath)
            except Exception as exc:  # a corrupt or missing file must not stop the others
                self.logger.error("Cannot read %s: %s", filepath, exc)
                failures.append(filepath)
                continue
            pages = [(number, clean(text)) for number, text in enumerate(texts, start=1)]
            pages = [(number, text) for number, text in pages if text]
            if not pages:
                self.logger.warning("%s has no text (scanned? it needs OCR)", filepath)
                failures.append(filepath)
                continue
            self.store.add_chunks(document["id"], pages)
            self.logger.info("Chunked %s: %s/%s page(s)", filepath, len(pages), len(texts))
            created += len(pages)
        return created, failures
