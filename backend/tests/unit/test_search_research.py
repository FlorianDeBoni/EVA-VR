from types import SimpleNamespace

import pytest
from pydantic import ValidationError

from backend.services import ragService as service_module
from backend.services.errors import EmbeddingError
from backend.services.ragService import Passage, RagService
from backend.src.graph.tools.search_research import tool as tool_module
from backend.src.graph.tools.search_research.schemas import SearchResearchInput
from backend.src.graph.tools.search_research.tool import MAX_PASSAGE_CHARS, search_research


class FakeEmbeddings:
    model = "m"

    def __init__(self):
        self.texts = []

    def embed(self, texts):
        self.texts += texts
        return [[0.5, 1.0]]


class FakeConnection:
    def __init__(self, rows, queries):
        self._rows, self._queries = rows, queries

    def execute(self, sql, params):
        self._queries.append((sql, params))
        return SimpleNamespace(fetchall=lambda: self._rows)


class FakeClient:
    def __init__(self, rows):
        self.rows, self.queries = rows, []

    def connection(self):
        from contextlib import contextmanager

        @contextmanager
        def manager():
            yield FakeConnection(self.rows, self.queries)

        return manager()


ROW = {
    "filepath": "sub/Benyon-2015-Blended Spaces.pdf",
    "numpage": 4,
    "content": "text",
    "score": 0.5,
}


def test_search_embeds_the_question_and_queries_the_current_model_nearest_first():
    client, embeddings = FakeClient([ROW]), FakeEmbeddings()

    passages = RagService(client, embeddings).search("daylight", top_k=3)

    assert passages == [Passage("sub/Benyon-2015-Blended Spaces.pdf", 4, "text", 0.5)]
    assert embeddings.texts == ["daylight"]
    sql, params = client.queries[0]
    assert "FROM doc.embedded_chunk" in sql and "ORDER BY vector <=> %s::vector" in sql
    assert params == ("[0.5,1.0]", "m", "[0.5,1.0]", 3)


def test_search_refuses_a_blank_question():
    class Blank(FakeEmbeddings):
        def embed(self, texts):
            raise EmbeddingError("a text is empty")

    with pytest.raises(EmbeddingError):
        RagService(FakeClient([]), Blank()).search(" ")


def test_service_builds_its_client_and_embeddings_lazily(monkeypatch):
    monkeypatch.setattr(service_module.DatabaseClient, "from_env", classmethod(lambda c: "db"))
    monkeypatch.setattr(service_module, "get_embedding_service", lambda: "emb")
    service = RagService()

    assert (service.client, service.embeddings) == ("db", "emb")


class FakeRag:
    def __init__(self, passages=(), error=None):
        self.passages, self.error, self.calls = list(passages), error, []

    def search(self, query, top_k):
        self.calls.append((query, top_k))
        if self.error:
            raise self.error
        return self.passages


def _run(monkeypatch, rag, **args):
    monkeypatch.setattr(tool_module, "get_rag_service", lambda: rag)
    return search_research.invoke({"query": "light", **args})


def test_tool_lists_the_pages_with_source_page_and_relevance(monkeypatch):
    rag = FakeRag([Passage("Benyon-2015-Blended.pdf", 4, "First text", 0.512)])

    out = _run(monkeypatch, rag, top_k=2)

    assert rag.calls == [("light", 2)]
    assert "[1] Benyon-2015-Blended, page 4 (relevance 0.51)\nFirst text" in out


def test_tool_cuts_a_long_page(monkeypatch):
    out = _run(monkeypatch, FakeRag([Passage("a.pdf", 1, "x" * 10000, 0.4)]))

    assert "x" * MAX_PASSAGE_CHARS in out and "x" * (MAX_PASSAGE_CHARS + 1) not in out
    assert "[...]" in out


def test_tool_says_so_when_the_corpus_has_nothing(monkeypatch):
    assert "empty" in _run(monkeypatch, FakeRag([]))


def test_tool_does_not_break_the_conversation_when_the_search_fails(monkeypatch):
    out = _run(monkeypatch, FakeRag(error=RuntimeError("db down")))

    assert "unavailable" in out


def test_input_limits_the_question_and_the_number_of_pages():
    assert SearchResearchInput(query="a").top_k == 5
    for bad in ({"query": ""}, {"query": "a", "top_k": 0}, {"query": "a", "top_k": 9}):
        with pytest.raises(ValidationError):
            SearchResearchInput(**bad)
