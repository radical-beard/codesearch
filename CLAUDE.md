# CLAUDE.md -- codesearch

## Overview

Codesearch is a semantic code search engine. It indexes source code from opt-in project directories, generates vector embeddings via Ollama, stores them in PostgreSQL with pgvector, and provides semantic, exact, and graph-aware search. An Apache AGE property graph tracks import relationships between files.

## Architecture

```
CLI (codesearch, embed)
        |
        v
  HTTP API server (Flask, port 7844)      <-- or direct DB access in local mode
        |
        +---> PostgreSQL (pgvector + AGE)
        +---> Ollama (embedding model)
```

Two deployment modes:
- **Local mode**: CLI connects directly to PostgreSQL and Ollama on the same machine.
- **Remote mode**: CLI hits the HTTP API server, which handles DB and Ollama access. Set `CODESEARCH_API_URL` to enable.

## Module Reference

| Module | Purpose |
|---|---|
| `config.py` | All configuration: env vars, defaults, constants, exclusion lists |
| `db.py` | PostgreSQL connection, schema creation, AGE graph setup |
| `search.py` | Semantic (vector) and exact (trigram) search on `code_chunks` |
| `graph_search.py` | Hybrid vector + graph search, file graph neighbor queries |
| `graph_db.py` | Apache AGE Cypher helpers: vertices, edges, neighbor traversal |
| `graph_extract.py` | Import extraction from Python (ast) and JS/TS (regex) source |
| `code_indexer.py` | Indexing pipeline: walk, chunk, embed, store; manifest-based incremental |
| `file_walker.py` | Gitignore-aware directory traversal with extension/size/binary filters |
| `embedder.py` | Embedding client: calls Ollama directly or via HTTP API |
| `projects.py` | Active-projects registry (`~/.local/share/codesearch/active-projects.json`) |
| `api_server.py` | Flask HTTP API server exposing all search and project operations |
| `api_client.py` | HTTP client for the API server (used by CLI in remote mode) |
| `cli.py` | `codesearch` CLI: search, projects, activate, deactivate, index |
| `embed_cli.py` | `embed` CLI: per-directory project management (add, remove, pause, resume, index) |
| `schema.sql` | DDL for `code_chunks` table, pgvector/pg_trgm/AGE extensions |

## Indexing Pipeline

1. **Walk** -- `file_walker.walk_directory()` traverses the project root, respecting `.gitignore`, `ALWAYS_EXCLUDE_DIRS`, extension allowlists, size limits, and binary detection.
2. **Chunk** -- `code_indexer._chunk_file()` splits large files at ~1500 chars with 200-char overlap, breaking on newlines. Small files become a single chunk.
3. **Embed** -- `embedder.embed_texts()` sends chunks to Ollama in batches of 32, producing 1024-dim vectors.
4. **Store** -- Chunks are upserted into the `code_chunks` table with `ON CONFLICT` dedup via `(repo, path, chunk_index, content_hash)`.
5. **Graph** -- For Python/JS/TS files, `graph_extract.extract_imports()` resolves intra-repo imports. `code_indexer._update_file_graph()` writes File vertices and IMPORTS edges into the AGE graph.

Incremental indexing uses file-based manifests (size + mtime) to skip unchanged files. A file-lock prevents concurrent indexer runs.

## Search Modes

- **Semantic** (`search.semantic_search`): Embeds the query, finds nearest neighbors via `<=>` (cosine distance) on the `embedding` column. Filterable by repo and language.
- **Exact** (`search.exact_search`): `ILIKE` substring match accelerated by a GIN trigram index (`pg_trgm`). Filterable by repo and language.
- **Graph-aware** (`graph_search.graph_search`): Runs semantic search, then expands each hit along IMPORTS edges (configurable hop depth), fetches neighbor chunks, and re-ranks by distance.

## Import Graph Extraction

`graph_extract.py` resolves intra-repo imports only (external packages are ignored):
- **Python**: Uses `ast` to parse `import` and `from ... import` statements. Handles relative imports and searches `src/` prefixes.
- **JavaScript/TypeScript**: Regex-based extraction of `import ... from`, `require()`, and dynamic `import()` with relative specifiers. Tries common extensions and index files.

## Project Management

Projects are opt-in. The registry lives at `~/.local/share/codesearch/active-projects.json`. Each project has a name, filesystem path, active flag, and last-indexed timestamp. Only active projects are indexed.

## Configuration

| Variable | Default | Purpose |
|---|---|---|
| `CODESEARCH_PGHOST` | `localhost` | PostgreSQL host |
| `CODESEARCH_PGPORT` | `5433` | PostgreSQL port |
| `CODESEARCH_PGDB` | `semantic_search` | Database name |
| `CODESEARCH_PGUSER` | (system user) | Database user |
| `CODESEARCH_OLLAMA_URL` | `http://localhost:11434` | Ollama API endpoint |
| `CODESEARCH_EMBEDDING_MODEL` | `qwen3-embedding:0.6b` | Embedding model name |
| `CODESEARCH_API_URL` | (none) | Remote API URL; enables remote mode |
| `CODESEARCH_USE_API` | (auto) | Force embedding via API (`1`) or Ollama (`0`) |
| `CODESEARCH_MANIFEST_ROOT` | `~/.config/opencode/.runtime/index-refresh/manifests` | Manifest storage for incremental indexing |

## Building and Testing

```bash
pip install -e .          # Install in editable mode
codesearch --help         # Verify CLI works
codesearch-api --help     # Verify API server
```

There is no automated test suite. Validate manually:
```bash
codesearch-api --debug    # Start server, check /health
codesearch projects       # List projects
codesearch search "some query" --local  # Direct DB search
```

## Coding Standards

- Python 3.11+. Type hints via `from __future__ import annotations`.
- Use `click` for CLIs. Use `logging` (not print) in library code.
- All persistent data under `~/.local/share/codesearch/` (XDG convention).
- Database schema changes go in `schema.sql` and are applied idempotently via `ensure_schema()`.
- New search modes follow the pattern in `search.py`: function takes `(conn, query, *, limit, repo, language)` and returns `list[CodeResult]`.
- Graph operations use the helpers in `graph_db.py`; never write raw Cypher outside that module.
- Keep `config.py` as the single source of truth for all constants and env vars.
