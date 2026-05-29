"""HTTP API server for codesearch — code indexing and search.

Run on the mac-mini, binds to 0.0.0.0:7844.
Proxied via Tailscale Serve at /codesearch path.

Endpoints:
    POST /embed                 — Generic embeddings (proxies to Ollama)
    POST /code/search           — Semantic or exact code search
    GET  /projects              — List registered projects
    POST /projects/activate     — Activate a project for indexing
    POST /projects/deactivate   — Deactivate a project
    POST /projects/index        — Trigger indexing
    GET  /health                — Health check
"""

from __future__ import annotations

import logging

from flask import Flask, jsonify, request

from .code_indexer import delete_project_chunks, index_all_projects, index_project
from .db import ensure_schema, get_conn
from .embedder import embed_texts
from .projects import (
    activate_project as _activate_project,
    active_projects,
    deactivate_project as _deactivate_project,
    get_project,
    load_projects,
)
from .graph_search import get_file_graph, graph_search
from .search import exact_search, semantic_search

log = logging.getLogger(__name__)

app = Flask(__name__)


def _bounded_int(value, *, default: int, minimum: int, maximum: int) -> int:
    try:
        parsed = int(value)
    except (TypeError, ValueError):
        parsed = default
    return max(minimum, min(maximum, parsed))


# ---------------------------------------------------------------------------
# Embeddings
# ---------------------------------------------------------------------------

@app.route("/embed", methods=["POST"])
def embed():
    data = request.get_json(force=True)
    inp = data.get("input")
    if inp is None:
        return jsonify({"error": "missing 'input' field"}), 400

    if isinstance(inp, str):
        inp = [inp]
    if not isinstance(inp, list) or not inp:
        return jsonify({"error": "'input' must be a string or list of strings"}), 400

    model = data.get("model")
    kwargs = {}
    if model:
        kwargs["model"] = model

    try:
        embeddings = embed_texts(inp, **kwargs)
    except Exception as e:
        log.exception("Embedding failed")
        return jsonify({"error": str(e)}), 502

    return jsonify({
        "embeddings": embeddings,
        "model": model or "default",
        "count": len(embeddings),
    })


# ---------------------------------------------------------------------------
# Code search
# ---------------------------------------------------------------------------

def _result_to_dict(r):
    return {
        "repo": r.repo,
        "path": r.path,
        "chunk_index": r.chunk_index,
        "content": r.content,
        "language": r.language,
        "score": round(r.score, 4),
    }


@app.route("/code/search", methods=["POST"])
def code_search():
    """Search code.

    Request body:
        {"query": "...", "mode": "semantic|exact", "repo": null, "language": null, "limit": 10}
    """
    data = request.get_json(force=True)
    query = data.get("query")
    if not query:
        return jsonify({"error": "missing 'query' field"}), 400

    mode = data.get("mode", "semantic")
    limit = data.get("limit", 10)
    filters = {}
    for key in ("repo", "language"):
        if data.get(key):
            filters[key] = data[key]

    conn = get_conn()
    ensure_schema(conn)
    try:
        if mode == "semantic":
            results = semantic_search(conn, query, limit=limit, **filters)
        elif mode == "exact":
            results = exact_search(conn, query, limit=limit, **filters)
        else:
            return jsonify({"error": f"unknown mode: {mode}"}), 400
    finally:
        conn.close()

    return jsonify({
        "query": query,
        "mode": mode,
        "count": len(results),
        "results": [_result_to_dict(r) for r in results],
    })


# ---------------------------------------------------------------------------
# Graph search
# ---------------------------------------------------------------------------

@app.route("/code/graph-search", methods=["POST"])
def code_graph_search():
    """Hybrid vector + graph search.

    Request body:
        {"query": "...", "repo": null, "language": null, "limit": 10, "hops": 1}
    """
    data = request.get_json(force=True)
    query = data.get("query")
    if not query:
        return jsonify({"error": "missing 'query' field"}), 400

    limit = data.get("limit", 10)
    hops = _bounded_int(data.get("hops", 1), default=1, minimum=1, maximum=5)
    filters = {}
    for key in ("repo", "language"):
        if data.get(key):
            filters[key] = data[key]

    from .graph_db import get_graph_conn
    try:
        conn = get_graph_conn()
    except Exception as e:
        log.warning("Graph connection failed, falling back to vector search: %s", e)
        conn = get_conn()
        ensure_schema(conn)
        try:
            results = semantic_search(conn, query, limit=limit, **filters)
        finally:
            conn.close()
        return jsonify({
            "query": query, "mode": "semantic_fallback",
            "count": len(results),
            "results": [_result_to_dict(r) for r in results],
        })

    try:
        results = graph_search(conn, query, limit=limit, hops=hops, **filters)
    finally:
        conn.close()

    return jsonify({
        "query": query,
        "mode": "graph",
        "hops": hops,
        "count": len(results),
        "results": [_result_to_dict(r) for r in results],
    })


@app.route("/code/graph/neighbors", methods=["POST"])
def code_graph_neighbors():
    """Get the import graph for a file.

    Request body:
        {"repo": "...", "path": "...", "hops": 1}
    """
    data = request.get_json(force=True)
    repo = data.get("repo")
    path = data.get("path")
    if not repo or not path:
        return jsonify({"error": "'repo' and 'path' are required"}), 400

    from .graph_db import get_graph_conn
    try:
        conn = get_graph_conn()
    except Exception as e:
        return jsonify({"error": f"Graph not available: {e}"}), 503

    try:
        result = get_file_graph(conn, repo, path)
    finally:
        conn.close()

    return jsonify(result)


# ---------------------------------------------------------------------------
# Project management
# ---------------------------------------------------------------------------

@app.route("/projects", methods=["GET"])
def list_projects():
    projects = load_projects()
    return jsonify({
        "projects": [
            {
                "name": p.name,
                "path": p.path,
                "active": p.active,
                "last_indexed": p.last_indexed,
            }
            for p in projects
        ]
    })


@app.route("/projects/activate", methods=["POST"])
def activate_project():
    data = request.get_json(force=True)
    name = data.get("name")
    path = data.get("path")
    if not name or not path:
        return jsonify({"error": "both 'name' and 'path' are required"}), 400

    proj = _activate_project(name, path)
    return jsonify({
        "status": "activated",
        "project": {"name": proj.name, "path": proj.path, "active": proj.active},
    })


@app.route("/projects/deactivate", methods=["POST"])
def deactivate_project():
    data = request.get_json(force=True)
    name = data.get("name")
    if not name:
        return jsonify({"error": "'name' is required"}), 400

    proj = _deactivate_project(name)
    if proj is None:
        return jsonify({"error": f"project '{name}' not found"}), 404

    deleted = 0
    if data.get("delete_chunks", False):
        deleted = delete_project_chunks(name)

    return jsonify({
        "status": "deactivated",
        "project": {"name": proj.name, "path": proj.path, "active": proj.active},
        "chunks_deleted": deleted,
    })


@app.route("/projects/index", methods=["POST"])
def trigger_index():
    data = request.get_json(force=True) if request.data else {}
    force = data.get("force", False)
    name = data.get("name")

    if name:
        proj = get_project(name)
        if not proj:
            return jsonify({"error": f"project '{name}' not found"}), 404
        if not proj.active:
            return jsonify({"error": f"project '{name}' is not active"}), 400
        try:
            index_project(proj.name, proj.path, force=force)
            return jsonify({"status": "indexed", "project": name})
        except Exception as e:
            log.exception("Index failed for %s", name)
            return jsonify({"error": str(e)}), 500
    else:
        try:
            index_all_projects(force=force)
            return jsonify({"status": "indexed", "projects": [p.name for p in active_projects()]})
        except Exception as e:
            log.exception("Index failed")
            return jsonify({"error": str(e)}), 500


@app.route("/health", methods=["GET"])
def health():
    return jsonify({"status": "ok", "service": "codesearch"})


def main():
    import argparse

    parser = argparse.ArgumentParser(description="Codesearch API server")
    parser.add_argument("--host", default="0.0.0.0")
    parser.add_argument("--port", type=int, default=7844)
    parser.add_argument("--debug", action="store_true")
    args = parser.parse_args()

    logging.basicConfig(level=logging.DEBUG if args.debug else logging.INFO)
    log.info(f"Starting codesearch API on {args.host}:{args.port}")
    app.run(host=args.host, port=args.port, debug=args.debug)


if __name__ == "__main__":
    main()
