"""Hybrid vector + graph search for code.

Combines pgvector semantic search with Apache AGE graph traversal
to find both semantically similar code and structurally related files.
"""

from __future__ import annotations

import logging

import psycopg

from .embedder import embed_texts
from .graph_db import get_neighbors
from .search import CodeResult

log = logging.getLogger(__name__)


def graph_search(
    conn: psycopg.Connection,
    query: str,
    *,
    limit: int = 10,
    repo: str | None = None,
    language: str | None = None,
    hops: int = 1,
) -> list[CodeResult]:
    """Hybrid vector + graph search.

    1. Vector search for top candidates.
    2. Expand each result's file via import graph (N hops).
    3. Fetch best chunks from neighbor files.
    4. Merge and re-rank by distance.
    """
    vector = embed_texts([query])[0]

    # Step 1: Initial vector search (fetch more than limit to allow merging)
    initial_limit = min(limit * 2, 50)
    initial_results = _vector_search(conn, vector, limit=initial_limit, repo=repo, language=language)

    if not initial_results:
        return []

    # Step 2: Collect neighbor file paths via graph
    seen_paths: set[str] = set()
    neighbor_paths: set[str] = set()

    for r in initial_results:
        seen_paths.add((r.repo, r.path))
        try:
            neighbors = get_neighbors(conn, r.repo, r.path, hops=hops)
            for np in neighbors:
                key = (r.repo, np)
                if key not in seen_paths:
                    neighbor_paths.add(key)
        except Exception as e:
            # Graph query failures shouldn't break search
            log.debug("Graph expansion failed for %s/%s: %s", r.repo, r.path, e)

    # Step 3: Fetch best chunks from neighbor files
    neighbor_results = []
    if neighbor_paths:
        neighbor_results = _vector_search_paths(
            conn, vector, list(neighbor_paths), limit=limit
        )

    # Step 4: Merge — initial results first, then graph-expanded neighbors
    all_results = list(initial_results)
    initial_keys = {(r.repo, r.path, r.chunk_index) for r in initial_results}
    for r in neighbor_results:
        if (r.repo, r.path, r.chunk_index) not in initial_keys:
            all_results.append(r)

    # Sort by distance and trim to limit
    all_results.sort(key=lambda r: r.score)
    return all_results[:limit]


def get_file_graph(
    conn: psycopg.Connection,
    repo: str,
    path: str,
    hops: int = 1,
) -> dict:
    """Get the import graph neighborhood for a file.

    Returns a dict with 'imports' (files this file imports) and
    'imported_by' (files that import this file).
    """
    from .graph_db import get_file_imports, get_file_importers

    return {
        "file": path,
        "repo": repo,
        "imports": get_file_imports(conn, repo, path),
        "imported_by": get_file_importers(conn, repo, path),
    }


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------

def _vector_search(
    conn: psycopg.Connection,
    vector: str,
    *,
    limit: int,
    repo: str | None = None,
    language: str | None = None,
) -> list[CodeResult]:
    """Raw vector search on code_chunks."""
    where_parts: list[str] = []
    params: list = [vector]

    if repo:
        where_parts.append("repo = %s")
        params.append(repo)
    if language:
        where_parts.append("language = %s")
        params.append(language)

    where_clause = f"WHERE {' AND '.join(where_parts)}" if where_parts else ""
    params.extend([vector, limit])

    with conn.cursor() as cur:
        cur.execute(
            f"SELECT repo, path, chunk_index, content, language, "
            f"embedding <=> %s::vector AS distance "
            f"FROM code_chunks {where_clause} "
            f"ORDER BY embedding <=> %s::vector ASC LIMIT %s",
            params,
        )
        return [
            CodeResult(
                repo=r[0], path=r[1], chunk_index=r[2],
                content=r[3], language=r[4], score=r[5],
            )
            for r in cur.fetchall()
        ]


def _vector_search_paths(
    conn: psycopg.Connection,
    vector: str,
    repo_paths: list[tuple[str, str]],
    *,
    limit: int,
) -> list[CodeResult]:
    """Vector search filtered to specific (repo, path) pairs."""
    if not repo_paths:
        return []

    # Build OR conditions for each (repo, path) pair
    conditions = []
    params: list = [vector]
    for repo, path in repo_paths:
        conditions.append("(repo = %s AND path = %s)")
        params.extend([repo, path])

    where_clause = f"WHERE ({' OR '.join(conditions)})"
    params.extend([vector, limit])

    with conn.cursor() as cur:
        cur.execute(
            f"SELECT repo, path, chunk_index, content, language, "
            f"embedding <=> %s::vector AS distance "
            f"FROM code_chunks {where_clause} "
            f"ORDER BY embedding <=> %s::vector ASC LIMIT %s",
            params,
        )
        return [
            CodeResult(
                repo=r[0], path=r[1], chunk_index=r[2],
                content=r[3], language=r[4], score=r[5],
            )
            for r in cur.fetchall()
        ]
