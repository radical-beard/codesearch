# codesearch

Semantic code search with opt-in directory indexing. Uses PostgreSQL with pgvector for vector similarity search, Apache AGE for import graph traversal, and Ollama for embedding generation.

## What It Does

- **Indexes** source code from directories you opt in to
- **Searches** code using natural language (semantic) or literal text (exact)
- **Tracks import relationships** between files using a property graph
- **Graph-aware search** expands results along import edges to find structurally related code
- **Incremental indexing** only re-processes changed files using manifest-based tracking

## Prerequisites

### PostgreSQL with Extensions

You need PostgreSQL with the following extensions:

- **[pgvector](https://github.com/pgvector/pgvector)** -- vector similarity search
- **[pg_trgm](https://www.postgresql.org/docs/current/pgtrgm.html)** -- trigram-based text search (included with PostgreSQL)
- **[Apache AGE](https://age.apache.org/)** -- property graph queries (optional, for graph search features)

Create the database:

```sql
CREATE DATABASE semantic_search;
```

The extensions and tables are created automatically on first use via `schema.sql`.

### Ollama

Install [Ollama](https://ollama.ai/) and pull the embedding model:

```bash
ollama pull qwen3-embedding:0.6b
```

## Installation

```bash
pip install -e .
```

This installs four CLI entry points: `codesearch`, `codesearch-api`, `codesearch-index`, and `embed`.

## Configuration

All configuration is via environment variables. Defaults work for a local setup with PostgreSQL on port 5433.

| Variable | Default | Purpose |
|---|---|---|
| `CODESEARCH_PGHOST` | `localhost` | PostgreSQL host |
| `CODESEARCH_PGPORT` | `5433` | PostgreSQL port |
| `CODESEARCH_PGDB` | `semantic_search` | Database name |
| `CODESEARCH_PGUSER` | (system user) | Database user |
| `CODESEARCH_OLLAMA_URL` | `http://localhost:11434` | Ollama API endpoint |
| `CODESEARCH_EMBEDDING_MODEL` | `qwen3-embedding:0.6b` | Embedding model name |
| `CODESEARCH_API_URL` | (none) | Remote API server URL (enables remote mode) |
| `CODESEARCH_USE_API` | (auto) | Force embedding via API (`1`/`true`) or Ollama (`0`/`false`) |
| `CODESEARCH_MANIFEST_ROOT` | `~/.config/opencode/.runtime/index-refresh/manifests` | Where incremental indexing manifests are stored |

## Deployment Modes

### Local Mode

Everything runs on one machine. The CLI connects directly to PostgreSQL and Ollama.

```
You need: PostgreSQL (with pgvector + AGE), Ollama running locally
```

```bash
# No special config needed -- defaults point to localhost
codesearch search "database connection handling"
```

### Remote Mode

The API server, PostgreSQL, and Ollama run on a server. Your local CLI and MCP proxy connect to the API server over HTTP.

```
Server:  PostgreSQL + Ollama + codesearch-api
Client:  codesearch CLI / embed CLI / MCP proxy  -->  HTTP  -->  Server
```

On the server:

```bash
pip install -e .
codesearch-api --host 0.0.0.0 --port 7844
```

On the client:

```bash
export CODESEARCH_API_URL="http://your-server:7844"
codesearch search "database connection handling"
```

The CLI automatically detects whether the API is reachable. If `CODESEARCH_API_URL` is set and the server responds to health checks, it uses the API. Otherwise it falls back to direct DB access. Use `--local` to force direct DB mode.

## Running the API Server

```bash
# Default: bind to all interfaces on port 7844
codesearch-api

# With debug logging
codesearch-api --debug

# Custom host/port
codesearch-api --host 127.0.0.1 --port 8000
```

### API Endpoints

| Method | Path | Purpose |
|---|---|---|
| `GET` | `/health` | Health check |
| `POST` | `/embed` | Proxy to Ollama for embeddings |
| `POST` | `/code/search` | Semantic or exact code search |
| `POST` | `/code/graph-search` | Hybrid vector + graph search |
| `POST` | `/code/graph/neighbors` | Import graph for a specific file |
| `GET` | `/projects` | List registered projects |
| `POST` | `/projects/activate` | Activate a project for indexing |
| `POST` | `/projects/deactivate` | Deactivate a project |
| `POST` | `/projects/index` | Trigger indexing |

### Example API Calls

```bash
# Health check
curl http://localhost:7844/health

# Semantic search
curl -X POST http://localhost:7844/code/search \
  -H 'Content-Type: application/json' \
  -d '{"query": "database connection pool", "mode": "semantic", "limit": 5}'

# Exact search filtered by repo
curl -X POST http://localhost:7844/code/search \
  -H 'Content-Type: application/json' \
  -d '{"query": "def get_conn", "mode": "exact", "repo": "codesearch"}'

# Graph search with 2-hop expansion
curl -X POST http://localhost:7844/code/graph-search \
  -H 'Content-Type: application/json' \
  -d '{"query": "import resolution", "hops": 2, "limit": 10}'

# File import graph
curl -X POST http://localhost:7844/code/graph/neighbors \
  -H 'Content-Type: application/json' \
  -d '{"repo": "codesearch", "path": "src/codesearch/search.py"}'
```

## CLI Usage

### codesearch -- Main Search CLI

```bash
# Semantic search (default)
codesearch search "error handling in database layer"

# Exact substring match
codesearch search "get_conn" --mode exact

# Filter by project and language
codesearch search "async handler" --repo myproject --language typescript

# Force direct DB access (skip API)
codesearch search "query" --local

# Limit results
codesearch search "config" --limit 5

# Project management
codesearch projects                          # List all projects
codesearch activate myproject /path/to/code  # Register a project
codesearch deactivate myproject              # Deactivate
codesearch deactivate myproject --delete-chunks  # Deactivate and remove indexed data

# Trigger indexing
codesearch index                    # Index all active projects
codesearch index --name myproject   # Index one project
codesearch index --force            # Force full re-index (ignore manifests)
```

### embed -- Per-Directory Management CLI

The `embed` command operates on the current working directory. It derives the project name from the directory name.

```bash
cd /path/to/my/project

embed              # Show indexing status for this directory
embed add          # Activate this directory and trigger initial index
embed remove       # Deactivate and delete all indexed chunks (with confirmation)
embed pause        # Deactivate but keep existing chunks
embed resume       # Re-activate a paused project
embed index        # Trigger re-indexing
embed index --force  # Force full re-index
embed list         # List all registered projects
embed search "query"  # Search within this project
embed search "query" --language python --limit 5
```

### codesearch-index -- Batch Indexer

Designed to run periodically (e.g., via cron or launchd). Indexes all active projects with a time budget.

```bash
codesearch-index             # Index all active projects (4-min budget)
codesearch-index --force     # Force full re-index
codesearch-index --quiet     # Suppress info logging
```

The indexer uses file locking to prevent concurrent runs. New projects get a full initial index without time limits. Already-indexed projects share a 4-minute time budget proportionally.

## MCP Server Setup

The MCP proxy (`codesearch-mcp-local.py`) lets AI coding assistants use codesearch as a tool. It communicates via JSON-RPC over stdio and proxies all requests to the HTTP API server.

### Configuration

Set `CODESEARCH_API_URL` in the MCP proxy script (or modify the `API_URL` constant) to point at your API server.

Add to your Claude Code MCP config:

```json
{
  "mcpServers": {
    "codesearch": {
      "command": "uv",
      "args": ["run", "--script", "/path/to/codesearch-mcp-local.py"]
    }
  }
}
```

### MCP Tools

| Tool | Purpose |
|---|---|
| `code_search` | Semantic or exact code search |
| `code_graph_search` | Hybrid vector + graph search |
| `code_graph_neighbors` | Import graph for a file |
| `project_list` | List registered projects |
| `project_activate` | Register a project for indexing |
| `project_deactivate` | Deactivate a project |
| `project_index` | Trigger indexing |

## Search Modes Explained

### Semantic Search

Converts your natural language query into a vector embedding, then finds the closest code chunks by cosine distance. Good for questions like "how does authentication work" or "database connection handling".

### Exact Search

Case-insensitive substring match using PostgreSQL's trigram index. Good for finding specific identifiers, function names, or literal strings. Example: searching for `get_conn` finds all occurrences.

### Graph-Aware Search

Combines semantic search with import graph traversal:

1. Runs a semantic search to find initial matches
2. For each match, walks the import graph (configurable hop depth) to find related files
3. Fetches the best-matching chunks from those neighbor files
4. Merges and re-ranks all results by vector distance

This is useful when you want to understand not just where something is, but what code is connected to it. A search for "database schema" might surface the schema file, the migration code, and the ORM models that import it.

Falls back to plain semantic search if the AGE extension is not available.

## Import Graph

During indexing, codesearch extracts import relationships from Python and JavaScript/TypeScript files and stores them in an Apache AGE property graph.

**Supported languages:**
- **Python**: Parsed via `ast`. Handles `import X`, `from X import Y`, and relative imports. Only resolves to files within the same repo.
- **JavaScript/TypeScript**: Regex-based extraction of `import ... from`, `require()`, and dynamic `import()`. Only resolves relative imports (starting with `.`).

**Graph structure:**
- `File` vertices with `repo`, `path`, and `language` properties
- `IMPORTS` directed edges from importer to imported file

Query the graph via the `/code/graph/neighbors` endpoint or `code_graph_neighbors` MCP tool.

## Architecture

```
src/codesearch/
  config.py          # Env vars, constants, exclusion lists
  schema.sql         # DDL: code_chunks table, extensions, indexes
  db.py              # PostgreSQL connection and schema management
  embedder.py        # Ollama embedding client (direct or via API)
  file_walker.py     # Gitignore-aware directory traversal
  code_indexer.py    # Indexing pipeline: walk -> chunk -> embed -> store
  search.py          # Semantic and exact search
  graph_db.py        # Apache AGE Cypher helpers
  graph_extract.py   # Import extraction (Python, JS/TS)
  graph_search.py    # Hybrid vector + graph search
  projects.py        # Active-projects registry
  api_server.py      # Flask HTTP API
  api_client.py      # HTTP client for remote API
  cli.py             # codesearch CLI
  embed_cli.py       # embed CLI
codesearch-mcp-local.py  # MCP proxy (standalone script)
scripts/
  sync-code.sh       # rsync helper for syncing code to a remote server
```

### Data Flow

```
Project directory
    |
    v
file_walker.walk_directory()  -- respects .gitignore, filters by extension/size
    |
    v
code_indexer._chunk_file()    -- splits into ~1500-char chunks with overlap
    |
    v
embedder.embed_texts()        -- Ollama generates 1024-dim vectors
    |
    v
PostgreSQL code_chunks table  -- upsert with dedup on (repo, path, chunk_index, hash)
    |
    v (for Python/JS/TS files)
graph_extract.extract_imports()  -- resolve intra-repo imports
    |
    v
Apache AGE graph              -- File vertices + IMPORTS edges
```

### Persistent Data

- `~/.local/share/codesearch/active-projects.json` -- project registry
- Indexing manifests at `CODESEARCH_MANIFEST_ROOT` -- track file sizes and mtimes for incremental indexing
- PostgreSQL `semantic_search` database -- all indexed chunks and embeddings
