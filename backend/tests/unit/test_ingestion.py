from types import SimpleNamespace
from uuid import uuid4

import pytest

from backend.ingestion.orchestrator import IngestionOrchestrator, IngestionReport
from backend.ingestion.store import IngestionStore
from backend.ingestion.tasks.chunk_documents import ChunkDocumentsTask, clean
from backend.ingestion.tasks.embed_chunks import EmbedChunksTask
from backend.ingestion.tasks.list_documents import ListDocumentsTask
from backend.services.embeddingService import DIMENSIONS, EmbeddingService, vector_literal
from backend.services.errors import EmbeddingError


class FakeStore:
    """In-memory IngestionStore."""

    def __init__(self, documents=()):
        self.documents = {path: uuid4() for path in documents}
        self.chunks = {}  # chunk id -> (doc id, numpage, content)
        self.embeddings = {}  # (chunk id, model) -> vector

    def add_documents(self, filepaths):
        new = [p for p in filepaths if p not in self.documents]
        self.documents.update({p: uuid4() for p in new})
        return len(new)

    def documents_to_chunk(self):
        chunked = {doc for doc, _, _ in self.chunks.values()}
        return [
            {"id": i, "filepath": p} for p, i in sorted(self.documents.items()) if i not in chunked
        ]

    def add_chunks(self, doc_id, pages):
        for numpage, content in pages:
            self.chunks[uuid4()] = (doc_id, numpage, content)

    def chunks_to_embed(self, model, limit):
        todo = [
            {"id": i, "content": c[2]} for i, c in self.chunks.items()
            if (i, model) not in self.embeddings
        ]  # fmt: skip
        return todo[:limit]

    def add_embeddings(self, model, vectors):
        self.embeddings.update({(i, model): v for i, v in vectors.items()})


class FakeEmbeddings:
    model = "m"

    def __init__(self):
        self.calls = []

    def embed(self, texts):
        self.calls.append(texts)
        return [[float(len(t))] for t in texts]


# --- task 1


def test_list_documents_registers_pdfs_relative_to_the_folder(tmp_path):
    (tmp_path / "a.pdf").write_bytes(b"")
    (tmp_path / "sub").mkdir()
    (tmp_path / "sub" / "B.PDF").write_bytes(b"")
    (tmp_path / "notes.txt").write_text("x")
    store = FakeStore()

    assert ListDocumentsTask(store, tmp_path).run() == 2
    assert sorted(store.documents) == ["a.pdf", "sub/B.PDF"]
    assert ListDocumentsTask(store, tmp_path).run() == 0


# --- task 2


def test_chunk_documents_makes_one_chunk_per_page_and_skips_blank_pages(tmp_path):
    store = FakeStore(["a.pdf"])
    pages = ["first", "   ", "third\x00 page "]
    task = ChunkDocumentsTask(store, tmp_path, read_pages=lambda path: pages)

    assert task.run() == (2, [])
    assert sorted((n, c) for _, n, c in store.chunks.values()) == [(1, "first"), (3, "third page")]
    # Already chunked: nothing more to do.
    assert task.run() == (0, [])


def test_chunk_documents_reports_unreadable_and_textless_documents_and_goes_on(tmp_path):
    store = FakeStore(["bad.pdf", "good.pdf", "scan.pdf"])

    def read(path):
        if path.name == "bad.pdf":
            raise OSError("corrupt")
        return ["", " "] if path.name == "scan.pdf" else ["text"]

    created, failed = ChunkDocumentsTask(store, tmp_path, read_pages=read).run()

    assert created == 1
    assert failed == ["bad.pdf", "scan.pdf"]


def test_clean_removes_nul_characters():
    assert clean(" a\x00b \n") == "ab"


# --- task 3


def test_embed_chunks_embeds_everything_in_batches_then_nothing():
    store = FakeStore(["a.pdf"])
    store.add_chunks(store.documents["a.pdf"], [(n, f"page {n}") for n in range(1, 6)])
    embeddings = FakeEmbeddings()
    task = EmbedChunksTask(store, embeddings, batch_size=2)

    assert task.run() == 5
    assert [len(batch) for batch in embeddings.calls] == [2, 2, 1]
    assert len(store.embeddings) == 5
    assert task.run() == 0


def test_embed_chunks_embeds_again_with_another_model():
    store = FakeStore(["a.pdf"])
    store.add_chunks(store.documents["a.pdf"], [(1, "page")])
    embeddings = FakeEmbeddings()
    EmbedChunksTask(store, embeddings).run()
    embeddings.model = "other"

    assert EmbedChunksTask(store, embeddings).run() == 1
    assert {model for _, model in store.embeddings} == {"m", "other"}


# --- orchestrator


def test_orchestrator_runs_each_task_on_all_documents_before_the_next():
    calls = []

    def task(name, result):
        return SimpleNamespace(run=lambda: calls.append(name) or result)

    orchestrator = IngestionOrchestrator(
        list_documents=task("list", 3),
        chunk_documents=task("chunk", (40, ["x.pdf"])),
        embed_chunks=task("embed", 40),
    )

    assert orchestrator.run() == IngestionReport(3, 40, 40, ["x.pdf"])
    assert calls == ["list", "chunk", "embed"]


# --- store helpers and embedding service


def test_vector_is_written_in_pgvector_text_form():
    assert vector_literal([0.5, 1.0, -2.0]) == "[0.5,1.0,-2.0]"


def test_store_creates_its_client_lazily(monkeypatch):
    from backend.ingestion import store as module

    monkeypatch.setattr(module.DatabaseClient, "from_env", classmethod(lambda cls: "client"))
    assert IngestionStore().client == "client"


class FakeOpenAI:
    def __init__(self):
        self.calls = []
        self.embeddings = SimpleNamespace(create=self._create)

    def _create(self, **kwargs):
        self.calls.append(kwargs)
        # Answered in reverse order on purpose: the service must sort by index.
        data = [SimpleNamespace(index=i, embedding=[float(i)]) for i in range(len(kwargs["input"]))]
        return SimpleNamespace(data=data[::-1])


def test_embedding_service_returns_one_vector_per_text_in_order():
    client = FakeOpenAI()
    vectors = EmbeddingService(client=client, model="emb").embed(["a", "b", "c"])

    assert vectors == [[0.0], [1.0], [2.0]]
    assert client.calls == [{"model": "emb", "input": ["a", "b", "c"], "dimensions": DIMENSIONS}]


def test_embedding_service_truncates_very_long_texts():
    client = FakeOpenAI()
    EmbeddingService(client=client, model="emb").embed(["x" * 100000])

    assert len(client.calls[0]["input"][0]) < 100000


@pytest.mark.parametrize("texts", [[], [""], ["ok", "  "]])
def test_embedding_service_refuses_no_text_or_blank_text(texts):
    with pytest.raises(EmbeddingError):
        EmbeddingService(client=FakeOpenAI(), model="emb").embed(texts)


def test_embedding_service_model_comes_from_env_with_a_default(monkeypatch):
    monkeypatch.delenv("OPENAI_EMBEDDING_MODEL", raising=False)
    assert EmbeddingService(client=FakeOpenAI()).model == "text-embedding-3-large"
    monkeypatch.setenv("OPENAI_EMBEDDING_MODEL", "custom")
    assert EmbeddingService(client=FakeOpenAI()).model == "custom"


@pytest.mark.parametrize("model", ["text-embedding-3-small", "text-embedding-ada-002"])
def test_embedding_service_refuses_a_model_too_small_for_the_column(model):
    client = FakeOpenAI()
    with pytest.raises(EmbeddingError, match="text-embedding-3-large"):
        EmbeddingService(client=client, model=model).embed(["a"])
    assert client.calls == []
