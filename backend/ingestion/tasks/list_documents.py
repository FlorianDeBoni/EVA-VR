from pathlib import Path

from backend.ingestion.store import IngestionStore
from backend.src.settings.LogManager import LogManager

DOCUMENTS_DIR = Path(__file__).resolve().parent.parent / "documents"


class ListDocumentsTask:
    """Task 1: register in `doc.document` every PDF of the documents folder.

    `filepath` is stored relative to the folder, so it is the same on every machine.
    """

    def __init__(self, store: IngestionStore, documents_dir: Path = DOCUMENTS_DIR) -> None:
        self.store = store
        self.documents_dir = documents_dir
        self.logger = LogManager.get_logger(__name__)

    def run(self) -> int:
        """Return how many documents are new."""
        files = sorted(
            path.relative_to(self.documents_dir).as_posix()
            for path in self.documents_dir.rglob("*")
            if path.is_file() and path.suffix.lower() == ".pdf"
        )
        added = self.store.add_documents(files)
        self.logger.info("Listed %s PDF(s): %s new", len(files), added)
        return added
