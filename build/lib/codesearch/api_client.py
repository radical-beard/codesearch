"""HTTP client for the codesearch API server."""

from __future__ import annotations

import requests

from .config import CODESEARCH_API_URL

_TIMEOUT = 30


def api_code_search(
    query: str,
    mode: str = "semantic",
    limit: int = 10,
    repo: str | None = None,
    language: str | None = None,
) -> dict:
    body: dict = {"query": query, "mode": mode, "limit": limit}
    if repo:
        body["repo"] = repo
    if language:
        body["language"] = language
    resp = requests.post(f"{CODESEARCH_API_URL}/code/search", json=body, timeout=_TIMEOUT)
    resp.raise_for_status()
    return resp.json()


def api_project_list() -> dict:
    resp = requests.get(f"{CODESEARCH_API_URL}/projects", timeout=_TIMEOUT)
    resp.raise_for_status()
    return resp.json()


def api_project_activate(name: str, path: str) -> dict:
    resp = requests.post(
        f"{CODESEARCH_API_URL}/projects/activate",
        json={"name": name, "path": path},
        timeout=_TIMEOUT,
    )
    resp.raise_for_status()
    return resp.json()


def api_project_deactivate(name: str, delete_chunks: bool = False) -> dict:
    resp = requests.post(
        f"{CODESEARCH_API_URL}/projects/deactivate",
        json={"name": name, "delete_chunks": delete_chunks},
        timeout=_TIMEOUT,
    )
    resp.raise_for_status()
    return resp.json()


def api_project_index(name: str | None = None, force: bool = False) -> dict:
    body: dict = {}
    if name:
        body["name"] = name
    if force:
        body["force"] = True
    resp = requests.post(f"{CODESEARCH_API_URL}/projects/index", json=body, timeout=300)
    resp.raise_for_status()
    return resp.json()


def api_health() -> dict:
    resp = requests.get(f"{CODESEARCH_API_URL}/health", timeout=5)
    resp.raise_for_status()
    return resp.json()
