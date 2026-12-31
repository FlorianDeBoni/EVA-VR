-- Research corpus for the RAG tool (backend/src/rag/documents). Safe to run again:
-- every `task local:start` / `task deploy:start` applies every script.
--
-- Everything lives in its own schema, `doc`, apart from the session tables.
-- The pipeline is: document (a PDF) -> chunk (a passage of one page) -> embedding (its vector).

CREATE EXTENSION IF NOT EXISTS vector;

CREATE SCHEMA IF NOT EXISTS doc;

-- One row per PDF. `filepath` is relative to backend/src/rag/documents, so it is the same
-- on every machine and in Docker; it is also what makes the ingestion re-runnable.
CREATE TABLE IF NOT EXISTS doc.document (
    id          UUID        PRIMARY KEY DEFAULT gen_random_uuid(),
    filepath    TEXT        NOT NULL UNIQUE,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- One row per passage. A chunk never spans two pages, so `numpage` (1-based) is exact
-- and can be cited. `content` is the text that was embedded and that the agent will read.
CREATE TABLE IF NOT EXISTS doc.chunk (
    id          UUID        PRIMARY KEY DEFAULT gen_random_uuid(),
    doc_id      UUID        NOT NULL REFERENCES doc.document(id) ON DELETE CASCADE,
    numpage     INTEGER     NOT NULL CHECK (numpage > 0),
    chunk_index INTEGER     NOT NULL CHECK (chunk_index >= 0),   -- order within the document
    content     TEXT        NOT NULL,
    UNIQUE (doc_id, chunk_index)
);

CREATE INDEX IF NOT EXISTS chunk_doc_page_idx ON doc.chunk (doc_id, numpage);

-- One row per chunk and embedding model, so a model can be replaced without losing the chunks
-- (re-embed, compare, then drop the old rows). The dimension is fixed by the column type:
-- 3072 = OpenAI text-embedding-3-large. Another size means another column or table.
CREATE TABLE IF NOT EXISTS doc.embedding (
    id          UUID        PRIMARY KEY DEFAULT gen_random_uuid(),
    chunk_id    UUID        NOT NULL REFERENCES doc.chunk(id) ON DELETE CASCADE,
    model       TEXT        NOT NULL,
    vector      vector(3072) NOT NULL,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (chunk_id, model)
);

-- A database created when the column was vector(1536) is upgraded here. A vector cannot be
-- converted to another size, so its embeddings are dropped: `task ingest:documents` makes them
-- again. The view that reads the column is dropped first, and created again below.
DO $$
BEGIN
    IF (SELECT atttypmod FROM pg_attribute
        WHERE attrelid = 'doc.embedding'::regclass AND attname = 'vector') <> 3072 THEN
        DROP VIEW IF EXISTS doc.embedded_chunk;
        DROP INDEX IF EXISTS doc.embedding_vector_idx;
        DELETE FROM doc.embedding;
        ALTER TABLE doc.embedding ALTER COLUMN vector TYPE vector(3072);
    END IF;
END $$;

-- No ANN index: pgvector indexes (HNSW, IVFFlat) stop at 2000 dimensions for `vector`, and the
-- corpus is small (about 1500 chunks), so an exact search (`ORDER BY vector <=> query`) is fast.
-- For a much larger corpus, index a half-precision copy:
--   CREATE INDEX ON doc.embedding USING hnsw ((vector::halfvec(3072)) halfvec_cosine_ops);
-- and order by `vector::halfvec(3072) <=> query::halfvec(3072)`.
DROP INDEX IF EXISTS doc.embedding_vector_idx;

-- A chunk with its source: what the search tool returns and shows as a citation.
CREATE OR REPLACE VIEW doc.chunk_source AS
SELECT
    c.id AS chunk_id,
    d.id AS doc_id,
    d.filepath,
    c.numpage,
    c.chunk_index,
    c.content
FROM doc.chunk c
JOIN doc.document d ON d.id = c.doc_id;

-- Search view: one row per embedded chunk, with its source. The query is then
--   SELECT ... FROM doc.embedded_chunk WHERE model = %s ORDER BY vector <=> %s LIMIT %s
CREATE OR REPLACE VIEW doc.embedded_chunk AS
SELECT
    e.id AS embedding_id,
    e.model,
    e.vector,
    s.chunk_id,
    s.doc_id,
    s.filepath,
    s.numpage,
    s.content
FROM doc.embedding e
JOIN doc.chunk_source s ON s.chunk_id = e.chunk_id;

-- Ingestion progress per document: `chunks` = 0 means not chunked yet, `embedded` < `chunks`
-- means not (fully) embedded. `embedded` counts chunks that have at least one embedding.
CREATE OR REPLACE VIEW doc.document_status AS
SELECT
    d.id AS doc_id,
    d.filepath,
    count(c.id)                                              AS chunks,
    count(c.id) FILTER (WHERE EXISTS (
        SELECT 1 FROM doc.embedding e WHERE e.chunk_id = c.id
    ))                                                       AS embedded,
    max(c.numpage)                                           AS last_page
FROM doc.document d
LEFT JOIN doc.chunk c ON c.doc_id = d.id
GROUP BY d.id, d.filepath;

-- Chunks that have no embedding yet: the to-do list of the embedding step.
CREATE OR REPLACE VIEW doc.chunk_to_embed AS
SELECT c.id AS chunk_id, c.content
FROM doc.chunk c
WHERE NOT EXISTS (SELECT 1 FROM doc.embedding e WHERE e.chunk_id = c.id);
