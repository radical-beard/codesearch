# AGENTS.md -- codesearch

## Mandatory Reading

Read `CLAUDE.md` in this directory before making any changes. It covers architecture, module responsibilities, configuration, and coding standards.

## Commands

```bash
# Install
pip install -e .

# CLI tools
codesearch --help               # Main CLI: search, projects, activate, deactivate, index
codesearch-api --help           # HTTP API server (Flask, port 7844)
codesearch-index --help         # Batch indexer for all active projects
embed --help                    # Per-directory project management CLI

# Common operations
codesearch search "query"             # Semantic search (uses API if available, else direct DB)
codesearch search "query" --local     # Force direct DB access
codesearch search "query" --mode exact  # Exact substring match
codesearch projects                   # List all registered projects
codesearch activate myproject /path   # Register a project
codesearch index                      # Index all active projects
codesearch index --name myproject     # Index one project

# embed CLI (operates on current directory)
embed add                 # Activate cwd for indexing
embed remove              # Deactivate and delete chunks
embed pause / embed resume
embed index [--force]
embed list
embed search "query"
```

## Testing

There is no automated test suite. This is a known gap. When adding features, validate manually:

1. Start the API server: `codesearch-api --debug`
2. Check health: `curl http://localhost:7844/health`
3. Run a search: `codesearch search "test query" --local`
4. Verify project operations: `codesearch projects`

If you add tests, put them in a `tests/` directory at the repo root and use `pytest`.

## Project Structure Rules

- All source lives under `src/codesearch/`. Do not add top-level Python files (except the MCP proxy `codesearch-mcp-local.py`).
- Configuration constants and environment variable reads belong in `config.py` only.
- Database schema DDL belongs in `schema.sql` only. Apply via `ensure_schema()`.
- Graph Cypher queries belong in `graph_db.py` only. Other modules call its helpers.
- New CLI commands go in `cli.py` (for `codesearch`) or `embed_cli.py` (for `embed`).
- New API endpoints go in `api_server.py` and should have corresponding `api_client.py` methods.

## Code Style

- Python 3.11+. Use `from __future__ import annotations` in every module.
- Type hints on all function signatures. Use `str | None` not `Optional[str]`.
- `click` for CLIs, `logging` for library output, `flask` for HTTP.
- Format with standard Python conventions. No external formatter is configured.
- Persistent data under `~/.local/share/codesearch/` (XDG convention). Never next to source.

## Boundaries

- codesearch is a generic code search tool. It has no knowledge of any specific project or workflow that uses it.
- The MCP proxy (`codesearch-mcp-local.py`) is a standalone script, not part of the installed package. It communicates with the API server over HTTP.
- The `embed` CLI is designed for end users managing their own projects. The `codesearch` CLI is lower-level.
- Import graph extraction only supports Python, JavaScript, and TypeScript. Other languages get vector search only.
