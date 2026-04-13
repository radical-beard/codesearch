# Skill: Add a New Search Mode

Guide for adding a new search strategy to codesearch, following the patterns established by semantic and exact search.

## Steps

### 1. Define the search function in `src/codesearch/search.py`

Follow the existing function signature pattern:

```python
def my_new_search(
    conn: psycopg.Connection,
    query: str,
    *,
    limit: int = 10,
    repo: str | None = None,
    language: str | None = None,
) -> list[CodeResult]:
    """Description of what this search mode does."""
    # Build WHERE clauses for optional filters
    where_parts: list[str] = []
    params: list = []

    if repo:
        where_parts.append("repo = %s")
        params.append(repo)
    if language:
        where_parts.append("language = %s")
        params.append(language)

    # Add your search-specific WHERE conditions
    # ...

    # Query code_chunks, return list[CodeResult]
    # Always populate: repo, path, chunk_index, content, language, score
```

Key rules:
- Always return `list[CodeResult]`. The `score` field should be a float where lower is better (matching the cosine distance convention).
- Accept the standard filter kwargs (`repo`, `language`) even if you do not need them -- callers pass them generically.
- Use parameterized queries (`%s` placeholders) to avoid SQL injection.

### 2. Add the mode to the CLI in `src/codesearch/cli.py`

Update the `--mode` option's `click.Choice` to include your new mode:

```python
@click.option("--mode", type=click.Choice(["semantic", "exact", "mynew"]), default="semantic")
```

Add an `elif` branch in the `search` command to call your function:

```python
elif mode == "mynew":
    results = [vars(r) for r in my_new_search(conn, query, limit=limit, **kwargs)]
```

### 3. Add the mode to the API server in `src/codesearch/api_server.py`

In the `code_search()` endpoint, add an `elif` for your mode:

```python
elif mode == "mynew":
    results = my_new_search(conn, query, limit=limit, **filters)
```

### 4. Add to the API client in `src/codesearch/api_client.py`

No code changes needed -- `api_code_search()` already passes the `mode` parameter generically. Just ensure the mode string matches what the server expects.

### 5. Update the MCP proxy in `codesearch-mcp-local.py`

Add your mode to the `code_search` tool's `mode` enum in the `TOOLS` list:

```python
"enum": ["semantic", "exact", "mynew"],
```

### 6. If your search mode needs new database structures

- Add DDL to `src/codesearch/schema.sql` (idempotent `CREATE ... IF NOT EXISTS`)
- The schema is applied automatically via `ensure_schema()` on every connection
- If you need new columns on `code_chunks`, add them with `ALTER TABLE ... ADD COLUMN IF NOT EXISTS`
- If you need a separate table, follow the same pattern

### 7. If your search mode needs new data populated during indexing

- Add the population logic in `src/codesearch/code_indexer.py`, inside or after `index_file()`
- Follow the pattern of `_update_file_graph()` for optional features that may not be available

## Checklist

- [ ] Search function in `search.py` returns `list[CodeResult]`
- [ ] Mode added to CLI `--mode` choices
- [ ] Mode handled in `api_server.py` `code_search()` endpoint
- [ ] Mode added to MCP tool `mode` enum
- [ ] Any new DDL added to `schema.sql` (idempotent)
- [ ] Manual testing: search via CLI, via API, via MCP
