"""Apache AGE graph database helpers.

Provides connection setup, Cypher query execution, and vertex/edge
operations for the 'opencode' property graph.
"""

from __future__ import annotations

import json
import logging

import psycopg

from .db import get_conn

log = logging.getLogger(__name__)

GRAPH_NAME = "opencode"


def get_graph_conn() -> psycopg.Connection:
    """Get a connection configured for both AGE (Cypher) and pgvector."""
    conn = get_conn()
    with conn.cursor() as cur:
        cur.execute("LOAD 'age'")
        cur.execute("SET search_path = ag_catalog, \"$user\", public")
    return conn


def ensure_graph(conn: psycopg.Connection) -> None:
    """Create the 'opencode' graph if it doesn't exist."""
    with conn.cursor() as cur:
        cur.execute("LOAD 'age'")
        cur.execute("SET search_path = ag_catalog, \"$user\", public")
        cur.execute(
            "SELECT 1 FROM ag_catalog.ag_graph WHERE name = %s", (GRAPH_NAME,)
        )
        if not cur.fetchone():
            cur.execute("SELECT create_graph(%s)", (GRAPH_NAME,))
    conn.commit()


def _cypher_literal(value: str) -> str:
    """Escape a string for embedding in a Cypher query literal."""
    return json.dumps(value)


def cypher_query(conn: psycopg.Connection, cypher: str, cols: str = "v agtype"):
    """Execute a Cypher query and return all rows.

    Args:
        conn: A graph-ready connection (from get_graph_conn or after ensure_graph).
        cypher: Cypher query string (no $$ delimiters needed).
        cols: Column definition for the FROM clause, e.g. "v agtype" or "a agtype, b agtype".
    """
    sql = f"SELECT * FROM cypher('{GRAPH_NAME}', $$ {cypher} $$) AS ({cols})"
    with conn.cursor() as cur:
        cur.execute(sql)
        return cur.fetchall()


def upsert_file_vertex(conn: psycopg.Connection, repo: str, path: str, language: str):
    """Create or update a File vertex."""
    r, p, lang = _cypher_literal(repo), _cypher_literal(path), _cypher_literal(language)
    cypher_query(
        conn,
        f"MERGE (f:File {{repo: {r}, path: {p}}}) "
        f"SET f.language = {lang} "
        f"RETURN f",
    )


def upsert_directory_vertex(conn: psycopg.Connection, repo: str, path: str):
    """Create or update a Directory vertex."""
    r, p = _cypher_literal(repo), _cypher_literal(path)
    cypher_query(
        conn,
        f"MERGE (d:Directory {{repo: {r}, path: {p}}}) RETURN d",
    )


def upsert_import_edge(conn: psycopg.Connection, repo: str, source: str, target: str):
    """Create an IMPORTS edge between two File vertices (idempotent)."""
    r = _cypher_literal(repo)
    s, t = _cypher_literal(source), _cypher_literal(target)
    cypher_query(
        conn,
        f"MATCH (a:File {{repo: {r}, path: {s}}}), (b:File {{repo: {r}, path: {t}}}) "
        f"MERGE (a)-[:IMPORTS]->(b) "
        f"RETURN a, b",
        cols="a agtype, b agtype",
    )


def upsert_contains_edge(conn: psycopg.Connection, repo: str, dir_path: str, file_path: str):
    """Create a CONTAINS edge from Directory to File (idempotent)."""
    r = _cypher_literal(repo)
    d, f = _cypher_literal(dir_path), _cypher_literal(file_path)
    cypher_query(
        conn,
        f"MATCH (d:Directory {{repo: {r}, path: {d}}}), (f:File {{repo: {r}, path: {f}}}) "
        f"MERGE (d)-[:CONTAINS]->(f) "
        f"RETURN d, f",
        cols="d agtype, f agtype",
    )


def delete_file_graph(conn: psycopg.Connection, repo: str, path: str):
    """Delete all edges for a file vertex (the vertex itself stays for now)."""
    r, p = _cypher_literal(repo), _cypher_literal(path)
    # Delete all relationships (both directions) for this file
    cypher_query(
        conn,
        f"MATCH (f:File {{repo: {r}, path: {p}}})-[e]-() DELETE e RETURN count(e)",
        cols="c agtype",
    )


def get_file_imports(conn: psycopg.Connection, repo: str, path: str) -> list[str]:
    """Get paths of files that this file imports."""
    r, p = _cypher_literal(repo), _cypher_literal(path)
    rows = cypher_query(
        conn,
        f"MATCH (f:File {{repo: {r}, path: {p}}})-[:IMPORTS]->(target:File) "
        f"RETURN target.path",
        cols="path agtype",
    )
    return [json.loads(str(row[0])) for row in rows]


def get_file_importers(conn: psycopg.Connection, repo: str, path: str) -> list[str]:
    """Get paths of files that import this file."""
    r, p = _cypher_literal(repo), _cypher_literal(path)
    rows = cypher_query(
        conn,
        f"MATCH (source:File)-[:IMPORTS]->(f:File {{repo: {r}, path: {p}}}) "
        f"RETURN source.path",
        cols="path agtype",
    )
    return [json.loads(str(row[0])) for row in rows]


def get_neighbors(conn: psycopg.Connection, repo: str, path: str, hops: int = 1) -> list[str]:
    """Get all file paths within N hops via IMPORTS edges (both directions)."""
    try:
        hops = int(hops)
    except (TypeError, ValueError):
        hops = 1
    hops = max(1, min(5, hops))
    r, p = _cypher_literal(repo), _cypher_literal(path)
    rows = cypher_query(
        conn,
        f"MATCH (f:File {{repo: {r}, path: {p}}})-[:IMPORTS*1..{hops}]-(neighbor:File) "
        f"WHERE neighbor.path <> {p} "
        f"RETURN DISTINCT neighbor.path",
        cols="path agtype",
    )
    return [json.loads(str(row[0])) for row in rows]
