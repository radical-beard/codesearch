"""CLI for codesearch — semantic code search and project management."""

from __future__ import annotations

import sys

import click


def _get_api():
    from .api_client import api_health
    try:
        api_health()
        return True
    except Exception:
        return False


@click.group()
def main():
    """Semantic code search with opt-in directory indexing."""
    pass


@main.command()
@click.argument("query")
@click.option("--mode", type=click.Choice(["semantic", "exact"]), default="semantic")
@click.option("--repo", help="Filter by project/repo name")
@click.option("--language", help="Filter by language")
@click.option("--limit", default=10, type=int)
@click.option("--local", is_flag=True, help="Force direct DB access")
def search(query, mode, repo, language, limit, local):
    """Search indexed code."""
    if not local and _get_api():
        from .api_client import api_code_search
        data = api_code_search(query, mode=mode, limit=limit, repo=repo, language=language)
        results = data.get("results", [])
    else:
        from .db import ensure_schema, get_conn
        from .search import exact_search, semantic_search
        conn = get_conn()
        ensure_schema(conn)
        kwargs = {}
        if repo:
            kwargs["repo"] = repo
        if language:
            kwargs["language"] = language
        if mode == "semantic":
            results = [vars(r) for r in semantic_search(conn, query, limit=limit, **kwargs)]
        else:
            results = [vars(r) for r in exact_search(conn, query, limit=limit, **kwargs)]
        conn.close()

    if not results:
        click.echo("No results found.")
        return

    for i, r in enumerate(results, 1):
        score = f" (distance: {r['score']:.4f})" if mode == "semantic" else ""
        click.echo(f"\n{i}. [{r['repo']}] {r['path']}:{r.get('chunk_index', 0)}{score}")
        lang = r.get("language", "")
        if lang:
            click.echo(f"   Language: {lang}")
        content = r["content"]
        if len(content) > 300:
            content = content[:300] + "..."
        click.echo(content)


@main.command()
def projects():
    """List registered projects."""
    if _get_api():
        from .api_client import api_project_list
        data = api_project_list()
        projs = data.get("projects", [])
    else:
        from .projects import load_projects
        projs = [{"name": p.name, "path": p.path, "active": p.active, "last_indexed": p.last_indexed}
                 for p in load_projects()]

    if not projs:
        click.echo("No projects registered.")
        return

    for p in projs:
        status = "active" if p["active"] else "inactive"
        indexed = p.get("last_indexed", "never") or "never"
        click.echo(f"  {p['name']} ({status}) — {p['path']}  [indexed: {indexed[:19] if indexed != 'never' else indexed}]")


@main.command()
@click.argument("name")
@click.argument("path")
def activate(name, path):
    """Activate a project for code indexing."""
    if _get_api():
        from .api_client import api_project_activate
        data = api_project_activate(name, path)
        click.echo(f"Activated: {data['project']['name']} at {data['project']['path']}")
    else:
        from .projects import activate_project
        p = activate_project(name, path)
        click.echo(f"Activated: {p.name} at {p.path}")


@main.command()
@click.argument("name")
@click.option("--delete-chunks", is_flag=True, help="Also delete indexed chunks")
def deactivate(name, delete_chunks):
    """Deactivate a project."""
    if _get_api():
        from .api_client import api_project_deactivate
        data = api_project_deactivate(name, delete_chunks=delete_chunks)
        click.echo(f"Deactivated: {data['project']['name']}")
        if data.get("chunks_deleted", 0):
            click.echo(f"Deleted {data['chunks_deleted']} chunks.")
    else:
        from .projects import deactivate_project
        p = deactivate_project(name)
        if p:
            click.echo(f"Deactivated: {p.name}")
        else:
            click.echo(f"Project '{name}' not found.", err=True)


@main.command()
@click.option("--name", help="Index specific project (default: all active)")
@click.option("--force", is_flag=True)
def index(name, force):
    """Trigger code indexing for active projects."""
    if _get_api():
        from .api_client import api_project_index
        data = api_project_index(name=name, force=force)
        click.echo(f"Indexed: {data}")
    else:
        from .code_indexer import index_all_projects, index_project as do_index
        from .projects import get_project
        if name:
            proj = get_project(name)
            if not proj:
                click.echo(f"Project '{name}' not found.", err=True)
                return
            do_index(proj.name, proj.path, force=force)
        else:
            index_all_projects(force=force)
        click.echo("Done.")
