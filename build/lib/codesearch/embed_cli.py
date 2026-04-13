"""embed — manage code search indexing for the current directory.

Usage:
    embed              Show status of current directory
    embed add          Activate current directory for indexing
    embed remove       Deactivate and delete all indexed chunks
    embed pause        Deactivate but keep existing chunks
    embed resume       Re-activate a paused project
    embed index        Trigger re-indexing now
    embed index --force  Force full re-index (ignore manifest)
    embed list         List all registered projects
    embed search QUERY Search indexed code
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

import click
import requests

API_URL = os.environ.get(
    "CODESEARCH_API_URL",
    "https://jacobs-mac-mini.tail4052cc.ts.net/codesearch",
)
TIMEOUT = 30
INDEX_TIMEOUT = 300

# The mac-mini mirrors ~/workplace/ to ~/Mirror/workplace/.
# Map local paths to mirror paths for the API.
_HOME = Path.home()
_MIRROR_MAP = [
    (str(_HOME / "workplace"), "/Users/jaaaacob/Mirror/workplace"),
]


def _api(method, path, **kwargs):
    kwargs.setdefault("timeout", TIMEOUT)
    resp = getattr(requests, method)(f"{API_URL}{path}", **kwargs)
    if not resp.ok:
        try:
            err = resp.json().get("error", resp.text)
        except Exception:
            err = resp.text
        click.echo(f"Error: {err}", err=True)
        sys.exit(1)
    return resp.json()


def _project_name(directory: Path) -> str:
    """Derive a short project name from a directory path."""
    return directory.name


def _mirror_path(directory: Path) -> str:
    """Convert a local path to the corresponding mirror path on mac-mini."""
    s = str(directory)
    for local_prefix, mirror_prefix in _MIRROR_MAP:
        if s.startswith(local_prefix):
            return mirror_prefix + s[len(local_prefix):]
    # If no mapping, return as-is (might be running on the mac-mini itself)
    return s


def _find_project(name: str) -> dict | None:
    """Look up a project by name from the API."""
    data = _api("get", "/projects")
    for p in data.get("projects", []):
        if p["name"] == name:
            return p
    return None


def _status_str(proj: dict) -> str:
    status = "active" if proj["active"] else "paused"
    indexed = proj.get("last_indexed")
    if indexed:
        indexed = indexed[:19]
    else:
        indexed = "never"
    return f"{proj['name']} — {status}, last indexed: {indexed}"


@click.group(invoke_without_command=True)
@click.pass_context
def main(ctx):
    """Manage code search indexing for the current directory."""
    if ctx.invoked_subcommand is None:
        # Default: show status
        ctx.invoke(status)


@main.command()
def status():
    """Show indexing status for the current directory."""
    name = _project_name(Path.cwd())
    proj = _find_project(name)
    if proj is None:
        click.echo(f"'{name}' is not registered for indexing.")
        click.echo(f"Run 'embed add' to activate it.")
    else:
        click.echo(_status_str(proj))
        click.echo(f"Path: {proj['path']}")


@main.command()
def add():
    """Activate the current directory for code search indexing."""
    cwd = Path.cwd()
    name = _project_name(cwd)
    mirror = _mirror_path(cwd)

    data = _api("post", "/projects/activate", json={"name": name, "path": mirror})
    proj = data["project"]
    click.echo(f"Activated: {proj['name']} → {proj['path']}")
    click.echo("Triggering initial index...")

    data = _api("post", "/projects/index", json={"name": name}, timeout=INDEX_TIMEOUT)
    click.echo(f"Indexed: {name}")


@main.command()
def remove():
    """Deactivate and delete all indexed chunks."""
    name = _project_name(Path.cwd())
    proj = _find_project(name)
    if proj is None:
        click.echo(f"'{name}' is not registered.", err=True)
        sys.exit(1)

    if not click.confirm(f"Remove '{name}' and delete all indexed chunks?"):
        return

    data = _api("post", "/projects/deactivate", json={"name": name, "delete_chunks": True})
    deleted = data.get("chunks_deleted", 0)
    click.echo(f"Removed: {name} ({deleted} chunks deleted)")


@main.command()
def pause():
    """Deactivate indexing but keep existing chunks."""
    name = _project_name(Path.cwd())
    proj = _find_project(name)
    if proj is None:
        click.echo(f"'{name}' is not registered.", err=True)
        sys.exit(1)

    _api("post", "/projects/deactivate", json={"name": name})
    click.echo(f"Paused: {name} (chunks preserved)")


@main.command()
def resume():
    """Re-activate a paused project."""
    cwd = Path.cwd()
    name = _project_name(cwd)
    proj = _find_project(name)
    if proj is None:
        click.echo(f"'{name}' is not registered. Use 'embed add' instead.", err=True)
        sys.exit(1)

    mirror = _mirror_path(cwd)
    data = _api("post", "/projects/activate", json={"name": name, "path": mirror})
    click.echo(f"Resumed: {name}")


@main.command()
@click.option("--force", is_flag=True, help="Force full re-index")
def index(force):
    """Trigger re-indexing for the current directory."""
    name = _project_name(Path.cwd())
    proj = _find_project(name)
    if proj is None:
        click.echo(f"'{name}' is not registered. Run 'embed add' first.", err=True)
        sys.exit(1)
    if not proj["active"]:
        click.echo(f"'{name}' is paused. Run 'embed resume' first.", err=True)
        sys.exit(1)

    body = {"name": name}
    if force:
        body["force"] = True

    click.echo(f"Indexing {name}{'  (force)' if force else ''}...")
    _api("post", "/projects/index", json=body, timeout=INDEX_TIMEOUT)
    click.echo("Done.")


@main.command("list")
def list_projects():
    """List all registered projects."""
    data = _api("get", "/projects")
    projects = data.get("projects", [])
    if not projects:
        click.echo("No projects registered.")
        return

    for p in sorted(projects, key=lambda x: x["name"]):
        click.echo(f"  {'●' if p['active'] else '○'}  {_status_str(p)}")


@main.command()
@click.argument("query")
@click.option("--limit", default=10, type=int)
@click.option("--language", help="Filter by language")
def search(query, limit, language):
    """Search indexed code."""
    name = _project_name(Path.cwd())
    body = {"query": query, "limit": limit, "repo": name}
    if language:
        body["language"] = language

    data = _api("post", "/code/search", json=body)
    results = data.get("results", [])
    if not results:
        click.echo("No results.")
        return

    for i, r in enumerate(results, 1):
        click.echo(f"\n{i}. {r['path']}:{r.get('chunk_index', 0)}  (dist: {r['score']:.4f})")
        content = r["content"]
        if len(content) > 300:
            content = content[:300] + "..."
        click.echo(content)


if __name__ == "__main__":
    main()
