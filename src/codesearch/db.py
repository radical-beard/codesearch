"""Database connection and schema management."""

from __future__ import annotations

import logging
from pathlib import Path

import psycopg

from .config import PGDATABASE, PGHOST, PGPORT, PGUSER

log = logging.getLogger(__name__)

SCHEMA_SQL = (Path(__file__).parent / "schema.sql").read_text()


def get_conn() -> psycopg.Connection:
    kwargs: dict = {"host": PGHOST, "port": PGPORT, "dbname": PGDATABASE}
    if PGUSER:
        kwargs["user"] = PGUSER
    return psycopg.connect(**kwargs)


def ensure_schema(conn: psycopg.Connection) -> None:
    """Create the code_chunks table and indexes if they don't exist."""
    with conn.cursor() as cur:
        for statement in SCHEMA_SQL.split(";"):
            statement = statement.strip()
            if statement:
                cur.execute(statement)
    conn.commit()


def ensure_graph(conn: psycopg.Connection) -> None:
    """Load AGE and create the 'opencode' graph if it doesn't exist."""
    try:
        with conn.cursor() as cur:
            cur.execute("LOAD 'age'")
            cur.execute("SET search_path = ag_catalog, \"$user\", public")
            cur.execute(
                "SELECT 1 FROM ag_catalog.ag_graph WHERE name = %s", ("opencode",)
            )
            if not cur.fetchone():
                cur.execute("SELECT create_graph(%s)", ("opencode",))
        conn.commit()
    except Exception as e:
        log.warning("AGE graph setup failed (extension may not be installed): %s", e)
        conn.rollback()
