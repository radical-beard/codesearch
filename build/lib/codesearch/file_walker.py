"""Gitignore-aware file walker for code indexing.

Walks a directory tree, respecting .gitignore files at each level and
always excluding known junk directories (node_modules, target, etc.).
"""

from __future__ import annotations

from pathlib import Path

import pathspec

from .config import (
    ALWAYS_EXCLUDE_DIRS,
    ALWAYS_EXCLUDE_FILES,
    CODE_INCLUDE_EXTENSIONS,
    CODE_INCLUDE_NAMES,
    CODE_MAX_FILE_BYTES,
)


def _load_gitignore(directory: Path) -> pathspec.PathSpec | None:
    gi = directory / ".gitignore"
    if gi.is_file():
        try:
            return pathspec.PathSpec.from_lines("gitwildmatch", gi.read_text().splitlines())
        except Exception:
            return None
    return None


def _is_binary(path: Path) -> bool:
    try:
        with open(path, "rb") as f:
            chunk = f.read(4096)
        return b"\x00" in chunk
    except (OSError, PermissionError):
        return True


def _should_include(path: Path) -> bool:
    if path.name in CODE_INCLUDE_NAMES:
        return True
    return path.suffix.lower() in CODE_INCLUDE_EXTENSIONS


def walk_directory(root: Path) -> list[Path]:
    """Walk a directory tree yielding indexable file paths.

    Respects .gitignore, ALWAYS_EXCLUDE_DIRS, file extension filters,
    size limits, and binary detection.
    """
    root = root.resolve()
    if not root.is_dir():
        return []

    results: list[Path] = []
    stack: list[tuple[Path, list[pathspec.PathSpec]]] = [(root, [])]

    while stack:
        current, parent_specs = stack.pop()

        local_spec = _load_gitignore(current)
        specs = parent_specs + [local_spec] if local_spec else parent_specs

        try:
            entries = sorted(current.iterdir())
        except (OSError, PermissionError):
            continue

        subdirs = []
        for entry in entries:
            try:
                rel = entry.relative_to(root)
            except ValueError:
                continue
            rel_str = str(rel)

            if entry.is_dir():
                if entry.name in ALWAYS_EXCLUDE_DIRS:
                    continue
                dir_rel = rel_str + "/"
                if any(spec.match_file(dir_rel) for spec in specs):
                    continue
                subdirs.append((entry, specs))
            elif entry.is_file():
                if entry.name in ALWAYS_EXCLUDE_FILES:
                    continue
                if any(spec.match_file(rel_str) for spec in specs):
                    continue
                if not _should_include(entry):
                    continue
                try:
                    if entry.stat().st_size > CODE_MAX_FILE_BYTES:
                        continue
                except OSError:
                    continue
                if _is_binary(entry):
                    continue
                results.append(entry)

        stack.extend(reversed(subdirs))

    return results
