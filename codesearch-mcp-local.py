# /// script
# requires-python = ">=3.11"
# dependencies = ["requests", "certifi"]
# ///
"""Local MCP server that proxies to the codesearch HTTP API on mac-mini via Tailscale."""

from __future__ import annotations

import json
import sys

import requests

API_URL = "https://jacobs-mac-mini.tail4052cc.ts.net/codesearch"

TOOLS = [
    {
        "name": "code_search",
        "description": (
            "Search indexed code repositories using semantic or exact matching. "
            "Returns relevant code snippets from opted-in projects."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "query": {
                    "type": "string",
                    "description": "Search query — natural language for semantic, literal text for exact",
                },
                "mode": {
                    "type": "string",
                    "enum": ["semantic", "exact"],
                    "description": "Search mode (default: semantic)",
                    "default": "semantic",
                },
                "repo": {
                    "type": "string",
                    "description": "Filter by project/repo name (optional)",
                },
                "language": {
                    "type": "string",
                    "description": "Filter by language (e.g. python, rust, typescript)",
                },
                "limit": {
                    "type": "integer",
                    "description": "Max results (default 10)",
                    "default": 10,
                },
            },
            "required": ["query"],
        },
    },
    {
        "name": "project_list",
        "description": "List all registered code projects and their indexing status (active/inactive, last indexed).",
        "inputSchema": {"type": "object", "properties": {}},
    },
    {
        "name": "project_activate",
        "description": (
            "Activate a directory for opt-in code indexing. "
            "Provide a short name and the absolute path on the mac-mini mirror."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "name": {"type": "string", "description": "Short project name (e.g. 'crucible-cli')"},
                "path": {"type": "string", "description": "Absolute path on mac-mini (e.g. /Users/jacobmorgan/Mirror/workplace/crucible-cli)"},
            },
            "required": ["name", "path"],
        },
    },
    {
        "name": "project_deactivate",
        "description": "Deactivate a project to stop code indexing. Optionally delete existing indexed chunks.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "name": {"type": "string", "description": "Project name"},
                "delete_chunks": {"type": "boolean", "description": "Also delete indexed chunks (default false)", "default": False},
            },
            "required": ["name"],
        },
    },
    {
        "name": "project_index",
        "description": "Trigger immediate code indexing for a specific project or all active projects.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "name": {"type": "string", "description": "Project name (omit to index all active projects)"},
                "force": {"type": "boolean", "description": "Force re-index all files (default false)", "default": False},
            },
        },
    },
    {
        "name": "code_graph_search",
        "description": (
            "Search code with graph-aware expansion. Finds code via semantic similarity, "
            "then expands results along import/dependency edges to surface structurally related files. "
            "More comprehensive than plain code_search for understanding how code connects."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "query": {
                    "type": "string",
                    "description": "Search query — natural language description of what you're looking for",
                },
                "repo": {
                    "type": "string",
                    "description": "Filter by project/repo name (optional)",
                },
                "language": {
                    "type": "string",
                    "description": "Filter by language (e.g. python, rust, typescript)",
                },
                "limit": {
                    "type": "integer",
                    "description": "Max results (default 10)",
                    "default": 10,
                },
                "hops": {
                    "type": "integer",
                    "description": "Graph traversal depth — 1 for direct imports, 2 for imports-of-imports (default 1)",
                    "default": 1,
                },
            },
            "required": ["query"],
        },
    },
    {
        "name": "code_graph_neighbors",
        "description": (
            "Get the import graph for a specific file — shows what it imports and what imports it."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "repo": {"type": "string", "description": "Project/repo name"},
                "path": {"type": "string", "description": "File path within the repo"},
            },
            "required": ["repo", "path"],
        },
    },
]


def log(msg):
    print(msg, file=sys.stderr, flush=True)


def _format_code_results(data):
    results = data.get("results", [])
    if not results:
        return f"No results found for '{data.get('query', '')}'."
    mode = data.get("mode", "semantic")
    lines = [f"Found {len(results)} results:\n"]
    for i, r in enumerate(results, 1):
        score = f" (distance: {r['score']})" if mode == "semantic" else ""
        lang = f" [{r['language']}]" if r.get("language") else ""
        lines.append(f"**{i}. [{r['repo']}] {r['path']}{lang}{score}**")
        lines.append(r["content"])
        lines.append("")
    return "\n".join(lines)


def handle_code_search(args):
    body = {"query": args["query"]}
    for k in ("mode", "limit", "repo", "language"):
        if k in args and args[k] is not None:
            body[k] = args[k]
    resp = requests.post(f"{API_URL}/code/search", json=body, timeout=30)
    resp.raise_for_status()
    return _format_code_results(resp.json())


def handle_project_list(_args):
    resp = requests.get(f"{API_URL}/projects", timeout=10)
    resp.raise_for_status()
    projects = resp.json().get("projects", [])
    if not projects:
        return "No projects registered."
    lines = ["Registered projects:\n"]
    for p in projects:
        status = "active" if p["active"] else "inactive"
        indexed = p.get("last_indexed", "never")
        if indexed and indexed != "never":
            indexed = indexed[:19]
        lines.append(f"- **{p['name']}** ({status}) -- {p['path']}\n  Last indexed: {indexed}")
    return "\n".join(lines)


def handle_project_activate(args):
    resp = requests.post(
        f"{API_URL}/projects/activate",
        json={"name": args["name"], "path": args["path"]},
        timeout=10,
    )
    resp.raise_for_status()
    data = resp.json()
    return f"Project '{data['project']['name']}' activated at {data['project']['path']}"


def handle_project_deactivate(args):
    resp = requests.post(
        f"{API_URL}/projects/deactivate",
        json={"name": args["name"], "delete_chunks": args.get("delete_chunks", False)},
        timeout=10,
    )
    resp.raise_for_status()
    data = resp.json()
    msg = f"Project '{data['project']['name']}' deactivated."
    if data.get("chunks_deleted", 0) > 0:
        msg += f" Deleted {data['chunks_deleted']} chunks."
    return msg


def handle_project_index(args):
    body = {}
    if "name" in args and args["name"]:
        body["name"] = args["name"]
    if args.get("force"):
        body["force"] = True
    resp = requests.post(f"{API_URL}/projects/index", json=body, timeout=300)
    resp.raise_for_status()
    data = resp.json()
    if "project" in data:
        return f"Indexed project: {data['project']}"
    return f"Indexed projects: {', '.join(data.get('projects', []))}"


def handle_graph_search(args):
    body = {"query": args["query"]}
    for k in ("limit", "repo", "language", "hops"):
        if k in args and args[k] is not None:
            body[k] = args[k]
    resp = requests.post(f"{API_URL}/code/graph-search", json=body, timeout=30)
    resp.raise_for_status()
    data = resp.json()
    mode = data.get("mode", "graph")
    results = data.get("results", [])
    if not results:
        return f"No results found for '{data.get('query', '')}'."
    lines = [f"Found {len(results)} results (mode: {mode}, hops: {data.get('hops', 1)}):\n"]
    for i, r in enumerate(results, 1):
        score = f" (distance: {r['score']})" if r.get("score") is not None else ""
        lang = f" [{r['language']}]" if r.get("language") else ""
        lines.append(f"**{i}. [{r['repo']}] {r['path']}{lang}{score}**")
        lines.append(r["content"])
        lines.append("")
    return "\n".join(lines)


def handle_graph_neighbors(args):
    resp = requests.post(
        f"{API_URL}/code/graph/neighbors",
        json={"repo": args["repo"], "path": args["path"]},
        timeout=10,
    )
    resp.raise_for_status()
    data = resp.json()
    imports = data.get("imports", [])
    imported_by = data.get("imported_by", [])
    lines = [f"**{data.get('repo')}/{data.get('file')}**\n"]
    if imports:
        lines.append(f"Imports ({len(imports)}):")
        for p in imports:
            lines.append(f"  → {p}")
    else:
        lines.append("Imports: none")
    lines.append("")
    if imported_by:
        lines.append(f"Imported by ({len(imported_by)}):")
        for p in imported_by:
            lines.append(f"  ← {p}")
    else:
        lines.append("Imported by: none")
    return "\n".join(lines)


HANDLERS = {
    "code_search": handle_code_search,
    "code_graph_search": handle_graph_search,
    "code_graph_neighbors": handle_graph_neighbors,
    "project_list": handle_project_list,
    "project_activate": handle_project_activate,
    "project_deactivate": handle_project_deactivate,
    "project_index": handle_project_index,
}


def handle_request(msg):
    method = msg.get("method", "")
    msg_id = msg.get("id")
    params = msg.get("params", {})

    if method == "initialize":
        return {"jsonrpc": "2.0", "id": msg_id, "result": {
            "protocolVersion": "2025-03-26",
            "capabilities": {"tools": {}},
            "serverInfo": {"name": "codesearch", "version": "0.1.0"},
        }}
    if method == "notifications/initialized":
        return None
    if method == "tools/list":
        return {"jsonrpc": "2.0", "id": msg_id, "result": {"tools": TOOLS}}
    if method == "tools/call":
        name = params.get("name", "")
        args = params.get("arguments", {})
        handler = HANDLERS.get(name)
        if not handler:
            return {"jsonrpc": "2.0", "id": msg_id, "result": {
                "content": [{"type": "text", "text": f"Unknown tool: {name}"}], "isError": True}}
        try:
            result = handler(args)
            return {"jsonrpc": "2.0", "id": msg_id, "result": {
                "content": [{"type": "text", "text": result}]}}
        except Exception as e:
            log(f"Error in {name}: {e}")
            return {"jsonrpc": "2.0", "id": msg_id, "result": {
                "content": [{"type": "text", "text": f"Error: {e}"}], "isError": True}}
    if method.startswith("notifications/"):
        return None
    if msg_id is not None:
        return {"jsonrpc": "2.0", "id": msg_id, "error": {"code": -32601, "message": f"Method not found: {method}"}}
    return None


def main():
    log("codesearch MCP server starting (HTTP API proxy)")
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            msg = json.loads(line)
        except json.JSONDecodeError:
            log(f"Invalid JSON: {line[:200]}")
            continue
        response = handle_request(msg)
        if response is not None:
            sys.stdout.write(json.dumps(response) + "\n")
            sys.stdout.flush()


if __name__ == "__main__":
    main()
