"""Active-projects registry for opt-in code indexing.

Stores project metadata in ~/.local/share/codesearch/active-projects.json.
"""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path

from .config import PROJECTS_FILE


@dataclass
class Project:
    name: str
    path: str
    active: bool = True
    last_indexed: str | None = None


def _ensure_dir():
    PROJECTS_FILE.parent.mkdir(parents=True, exist_ok=True)


def load_projects() -> list[Project]:
    if not PROJECTS_FILE.exists():
        return []
    data = json.loads(PROJECTS_FILE.read_text())
    return [Project(**p) for p in data.get("projects", [])]


def save_projects(projects: list[Project]):
    _ensure_dir()
    data = {"projects": [asdict(p) for p in projects]}
    PROJECTS_FILE.write_text(json.dumps(data, indent=2) + "\n")


def get_project(name: str) -> Project | None:
    for p in load_projects():
        if p.name == name:
            return p
    return None


def activate_project(name: str, path: str) -> Project:
    projects = load_projects()
    for p in projects:
        if p.name == name:
            p.path = path
            p.active = True
            save_projects(projects)
            return p

    proj = Project(name=name, path=path, active=True)
    projects.append(proj)
    save_projects(projects)
    return proj


def deactivate_project(name: str) -> Project | None:
    projects = load_projects()
    for p in projects:
        if p.name == name:
            p.active = False
            save_projects(projects)
            return p
    return None


def mark_indexed(name: str):
    projects = load_projects()
    for p in projects:
        if p.name == name:
            p.last_indexed = datetime.now(timezone.utc).isoformat()
            save_projects(projects)
            return


def active_projects() -> list[Project]:
    return [p for p in load_projects() if p.active]
