"""Code search — semantic and exact matching on code_chunks."""

from __future__ import annotations

from dataclasses import dataclass

import psycopg

from .embedder import embed_texts


@dataclass
class CodeResult:
    repo: str
    path: str
    chunk_index: int
    content: str
    language: str | None
    score: float


def semantic_search(
    conn: psycopg.Connection,
    query: str,
    *,
    limit: int = 10,
    repo: str | None = None,
    language: str | None = None,
) -> list[CodeResult]:
    """Semantic vector search on code_chunks."""
    vector = embed_texts([query])[0]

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


def exact_search(
    conn: psycopg.Connection,
    query: str,
    *,
    limit: int = 10,
    repo: str | None = None,
    language: str | None = None,
) -> list[CodeResult]:
    """Exact substring search using trigram index."""
    where_parts = ["content ILIKE %s"]
    params: list = [f"%{query}%"]

    if repo:
        where_parts.append("repo = %s")
        params.append(repo)
    if language:
        where_parts.append("language = %s")
        params.append(language)

    params.append(limit)

    with conn.cursor() as cur:
        cur.execute(
            f"SELECT repo, path, chunk_index, content, language, "
            f"0.0 AS distance "
            f"FROM code_chunks WHERE {' AND '.join(where_parts)} "
            f"LIMIT %s",
            params,
        )
        return [
            CodeResult(
                repo=r[0], path=r[1], chunk_index=r[2],
                content=r[3], language=r[4], score=r[5],
            )
            for r in cur.fetchall()
        ]
