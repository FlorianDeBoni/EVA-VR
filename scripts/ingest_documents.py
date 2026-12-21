"""Fill the doc schema from the PDFs of backend/ingestion/documents: `task ingest:documents`.

Lists the documents, cuts them into pages, then embeds the pages. Safe to run again: only
what is missing is done.

Usage: python -m scripts.ingest_documents   (from the repository root)
"""

import sys

from backend.ingestion.orchestrator import get_ingestion_orchestrator


def main(argv: list[str]) -> int:
    if argv:
        print(__doc__)
        return 2
    orchestrator = get_ingestion_orchestrator()
    try:
        report = orchestrator.run()
    finally:
        orchestrator.store.close()
    print(f"documents added: {report.documents_added}")
    print(f"chunks created:  {report.chunks_created}")
    print(f"chunks embedded: {report.chunks_embedded}")
    for filepath in report.failed_documents:
        print(f"FAILED: {filepath}")
    return 1 if report.failed_documents else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
