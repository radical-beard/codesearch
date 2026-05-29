"""Code file indexer for opt-in projects.

Indexes code files from activated projects into the code_chunks table.
Uses gitignore-aware file walking and manifest-based incremental indexing.
"""

from __future__ import annotations

import fcntl
import hashlib
import json
import logging
import sys
import time
from pathlib import Path

from .config import MANIFEST_ROOT, MAX_CHUNK_CHARS, TARGET_CHUNK_CHARS, CHUNK_OVERLAP_CHARS
from .db import ensure_graph, ensure_schema, get_conn
from .embedder import embed_texts
from .file_walker import walk_directory
from .graph_extract import extract_imports
from .projects import active_projects, mark_indexed

log = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# File-based manifest for incremental indexing
# ---------------------------------------------------------------------------

def _code_manifest_path(repo: str) -> Path:
    return MANIFEST_ROOT / f"code__{repo}.json"


def _load_code_manifest(repo: str) -> dict:
    p = _code_manifest_path(repo)
    if p.exists():
        try:
            return json.loads(p.read_text())
        except (json.JSONDecodeError, OSError):
            return {}
    return {}


def _save_code_manifest(repo: str, manifest: dict):
    p = _code_manifest_path(repo)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(manifest))


def _file_changed(manifest: dict, rel_path: str, file_path: Path) -> bool:
    prev = manifest.get(rel_path)
    if not prev:
        return True
    try:
        stat = file_path.stat()
        return stat.st_size != prev.get("size") or int(stat.st_mtime) != prev.get("mtime")
    except OSError:
        return True


# ---------------------------------------------------------------------------
# Chunking
# ---------------------------------------------------------------------------

def _content_hash(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()[:16]


def _detect_language(path: Path) -> str:
    ext_map = {
        ".py": "python", ".rs": "rust", ".go": "go",
        ".js": "javascript", ".ts": "typescript", ".tsx": "typescript",
        ".jsx": "javascript", ".java": "java", ".kt": "kotlin",
        ".swift": "swift", ".c": "c", ".cpp": "cpp", ".h": "c",
        ".rb": "ruby", ".lua": "lua", ".sh": "bash", ".bash": "bash",
        ".sql": "sql", ".yaml": "yaml", ".yml": "yaml",
        ".toml": "toml", ".json": "json", ".md": "markdown",
        ".html": "html", ".css": "css", ".scss": "scss",
    }
    return ext_map.get(path.suffix.lower(), "text")


def _chunk_file(content: str, path: Path) -> list[dict]:
    if len(content) <= MAX_CHUNK_CHARS:
        return [{
            "content": content,
            "chunk_index": 0,
            "content_hash": _content_hash(content),
            "language": _detect_language(path),
        }]

    chunks = []
    start = 0
    idx = 0
    while start < len(content):
        end = start + TARGET_CHUNK_CHARS
        if end < len(content):
            newline = content.rfind("\n", start, end + 200)
            # Only use the newline break if it produces a chunk at least
            # CHUNK_OVERLAP_CHARS long, otherwise the overlap pushes start
            # backwards and the loop never terminates.
            if newline > start + CHUNK_OVERLAP_CHARS:
                end = newline + 1

        chunk_text = content[start:end]
        chunks.append({
            "content": chunk_text,
            "chunk_index": idx,
            "content_hash": _content_hash(chunk_text),
            "language": _detect_language(path),
        })
        idx += 1
        start = end - CHUNK_OVERLAP_CHARS
        if start < 0:
            start = 0

    return chunks


# ---------------------------------------------------------------------------
# Graph helpers
# ---------------------------------------------------------------------------

_graph_available = False


def _init_graph(conn):
    """Try to enable AGE graph support on this connection."""
    global _graph_available
    try:
        ensure_graph(conn)
        _graph_available = True
    except Exception as e:
        log.info("Graph support not available, skipping: %s", e)
        _graph_available = False


def _update_file_graph(conn, repo: str, rel_path: str, content: str, root: str, language: str):
    """Extract imports and update graph edges for a file."""
    if not _graph_available:
        return
    try:
        from .graph_db import (
            delete_file_graph,
            upsert_file_vertex,
            upsert_import_edge,
        )

        # Remove old edges before re-creating
        delete_file_graph(conn, repo, rel_path)
        upsert_file_vertex(conn, repo, rel_path, language)

        imports = extract_imports(content, rel_path, root, language)
        for target in imports:
            upsert_file_vertex(conn, repo, target, _detect_language(Path(target)))
            upsert_import_edge(conn, repo, rel_path, target)
        conn.commit()
    except Exception as e:
        log.debug("Graph update failed for %s: %s", rel_path, e)
        try:
            conn.rollback()
        except Exception:
            pass


def _delete_file_index(conn, repo: str, rel_path: str):
    """Remove all indexed state for a file that is no longer indexable."""
    if _graph_available:
        try:
            from .graph_db import delete_file_graph

            delete_file_graph(conn, repo, rel_path)
        except Exception as e:
            log.debug("Graph delete failed for %s: %s", rel_path, e)
            try:
                conn.rollback()
            except Exception:
                pass

    with conn.cursor() as cur:
        cur.execute(
            "DELETE FROM code_chunks WHERE repo = %s AND path = %s",
            (repo, rel_path),
        )


# ---------------------------------------------------------------------------
# Indexing
# ---------------------------------------------------------------------------

def index_file(conn, repo: str, file_path: Path, root: Path):
    rel_path = str(file_path.relative_to(root))

    try:
        content = file_path.read_text(errors="replace")
    except (OSError, PermissionError):
        log.warning("Cannot read %s", file_path)
        _delete_file_index(conn, repo, rel_path)
        conn.commit()
        return 0

    if not content.strip():
        _delete_file_index(conn, repo, rel_path)
        conn.commit()
        return 0

    chunks = _chunk_file(content, file_path)

    _delete_file_index(conn, repo, rel_path)
    conn.commit()

    texts = [c["content"] for c in chunks]
    try:
        embeddings = embed_texts(texts)
    except Exception as e:
        log.error("Embedding failed for %s: %s", rel_path, e)
        return 0

    with conn.cursor() as cur:
        for chunk, emb in zip(chunks, embeddings):
            cur.execute(
                """INSERT INTO code_chunks (repo, path, chunk_index, content_hash, content, language, embedding)
                   VALUES (%s, %s, %s, %s, %s, %s, %s::vector)
                   ON CONFLICT (repo, path, chunk_index, content_hash) DO UPDATE
                   SET content = EXCLUDED.content, embedding = EXCLUDED.embedding""",
                (repo, rel_path, chunk["chunk_index"], chunk["content_hash"],
                 chunk["content"], chunk["language"], emb),
            )
    conn.commit()

    # Build graph edges for import relationships
    language = chunks[0]["language"] if chunks else ""
    if language in ("python", "javascript", "typescript"):
        _update_file_graph(conn, repo, rel_path, content, str(root), language)

    return len(chunks)


def index_project(
    project_name: str,
    project_path: str,
    force: bool = False,
    deadline: float | None = None,
):
    """Index a project. If deadline (time.time() value) is set, stop early when reached."""
    root = Path(project_path)
    if not root.is_dir():
        log.error("Project path does not exist: %s", root)
        return

    conn = get_conn()
    ensure_schema(conn)
    _init_graph(conn)

    files = walk_directory(root)
    log.info("Found %d indexable files in %s", len(files), project_name)

    manifest = _load_code_manifest(project_name) if not force else {}

    # Track current file set to prune deleted files from manifest later
    current_files = set()

    total_chunks = 0
    indexed_files = 0
    skipped_files = 0
    save_interval = 50
    hit_deadline = False

    for fpath in files:
        rel = str(fpath.relative_to(root))
        current_files.add(rel)

        if not force and not _file_changed(manifest, rel, fpath):
            skipped_files += 1
            continue

        # Check time budget before starting a new file
        if deadline and time.time() >= deadline:
            hit_deadline = True
            log.info("Time budget reached for %s after %d files, will resume next run",
                     project_name, indexed_files)
            break

        n = index_file(conn, project_name, fpath, root)
        if n > 0:
            stat = fpath.stat()
            manifest[rel] = {"size": stat.st_size, "mtime": int(stat.st_mtime)}
            total_chunks += n
            indexed_files += 1

            # Save manifest periodically so progress survives crashes
            if indexed_files % save_interval == 0:
                _save_code_manifest(project_name, manifest)
                log.info("Progress: %d/%d files indexed (%d chunks) for %s",
                         indexed_files, len(files) - skipped_files, total_chunks, project_name)

    # Only prune deleted files if we scanned the full file list (no early exit)
    if not hit_deadline:
        for stale_key in list(manifest.keys()):
            if stale_key not in current_files:
                del manifest[stale_key]
                _delete_file_index(conn, project_name, stale_key)
                conn.commit()

    _save_code_manifest(project_name, manifest)
    conn.close()
    if not hit_deadline:
        mark_indexed(project_name)
    log.info("Indexed %d files (%d chunks, %d unchanged) for %s",
             indexed_files, total_chunks, skipped_files, project_name)


_LOCK_PATH = MANIFEST_ROOT / "codesearch-index.lock"


RUN_TIME_BUDGET = 240  # 4 minutes total per launchd run


def index_all_projects(force: bool = False):
    _LOCK_PATH.parent.mkdir(parents=True, exist_ok=True)
    lock_fd = open(_LOCK_PATH, "w")
    try:
        fcntl.flock(lock_fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        log.warning("Another indexer is already running, skipping")
        lock_fd.close()
        return

    try:
        projects = active_projects()
        if not projects:
            log.info("No active projects to index")
            return

        # Phase 1: Full index for any project that has never been indexed.
        # No time budget — we want new projects fully indexed on first run.
        new_projects = [p for p in projects if p.last_indexed is None]
        existing_projects = [p for p in projects if p.last_indexed is not None]

        for proj in new_projects:
            log.info("First-time full index: %s at %s", proj.name, proj.path)
            index_project(proj.name, proj.path, force=force)

        # Phase 2: Incremental updates for already-indexed projects,
        # with time budget so one big project can't starve the others.
        if existing_projects:
            run_start = time.time()
            run_deadline = run_start + RUN_TIME_BUDGET
            n = len(existing_projects)

            for i, proj in enumerate(existing_projects):
                remaining = n - i
                per_project = max(30, (run_deadline - time.time()) / remaining)
                deadline = time.time() + per_project

                log.info("Indexing project: %s at %s (budget: %ds)",
                         proj.name, proj.path, int(per_project))
                index_project(proj.name, proj.path, force=force, deadline=deadline)

                if time.time() >= run_deadline:
                    log.info("Run time budget exhausted after %d/%d projects", i + 1, n)
                    break
    finally:
        fcntl.flock(lock_fd, fcntl.LOCK_UN)
        lock_fd.close()


def delete_project_chunks(project_name: str) -> int:
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute("DELETE FROM code_chunks WHERE repo = %s", (project_name,))
            deleted = cur.rowcount
        conn.commit()
        log.info("Deleted %d chunks for project %s", deleted, project_name)
        return deleted
    finally:
        conn.close()


def main():
    import argparse

    parser = argparse.ArgumentParser(description="Index code from active projects")
    parser.add_argument("--force", action="store_true", help="Force re-index everything")
    parser.add_argument("--quiet", action="store_true")
    args = parser.parse_args()

    logging.basicConfig(level=logging.WARNING if args.quiet else logging.INFO)
    index_all_projects(force=args.force)


if __name__ == "__main__":
    main()
