CREATE EXTENSION IF NOT EXISTS vector;
CREATE EXTENSION IF NOT EXISTS pg_trgm;
CREATE EXTENSION IF NOT EXISTS age;

CREATE TABLE IF NOT EXISTS code_chunks (
    id SERIAL PRIMARY KEY,
    repo TEXT NOT NULL,
    path TEXT NOT NULL,
    chunk_index INTEGER NOT NULL DEFAULT 0,
    content_hash TEXT NOT NULL,
    content TEXT NOT NULL,
    language TEXT,
    embedding vector(1024),
    UNIQUE (repo, path, chunk_index, content_hash)
);

CREATE INDEX IF NOT EXISTS idx_code_chunks_repo ON code_chunks (repo);
CREATE INDEX IF NOT EXISTS idx_code_chunks_path ON code_chunks (path);
CREATE INDEX IF NOT EXISTS idx_code_chunks_content_trgm
    ON code_chunks USING gin (content gin_trgm_ops)
