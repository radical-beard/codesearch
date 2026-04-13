"""Extract import relationships from source code.

Supports Python (via ast) and JavaScript/TypeScript (via regex).
Only resolves intra-repo imports — external/third-party imports are skipped.
"""

from __future__ import annotations

import ast
import logging
import os
import re
from pathlib import Path

log = logging.getLogger(__name__)


def extract_imports(content: str, rel_path: str, repo_root: str, language: str) -> list[str]:
    """Extract resolved intra-repo import targets from a source file.

    Args:
        content: File content.
        rel_path: Path relative to repo root (e.g. "src/codesearch/db.py").
        repo_root: Absolute path to the repo root directory.
        language: Language identifier ("python", "javascript", "typescript").

    Returns:
        List of resolved relative file paths within the repo.
    """
    if language == "python":
        return _extract_python_imports(content, rel_path, repo_root)
    elif language in ("javascript", "typescript"):
        return _extract_js_imports(content, rel_path, repo_root)
    return []


# ---------------------------------------------------------------------------
# Python
# ---------------------------------------------------------------------------

def _resolve_python_module(module_name: str, rel_path: str, repo_root: str, level: int = 0) -> str | None:
    """Try to resolve a Python module name to a file path within the repo.

    Args:
        module_name: Dotted module path (e.g. "codesearch.db").
        rel_path: Relative path of the importing file.
        repo_root: Absolute repo root.
        level: Number of leading dots for relative imports (0 = absolute).

    Returns:
        Relative file path if found in repo, else None.
    """
    root = Path(repo_root)

    if level > 0:
        # Relative import — resolve from the importing file's package
        pkg_dir = Path(rel_path).parent
        for _ in range(level - 1):
            pkg_dir = pkg_dir.parent
        if module_name:
            parts = module_name.split(".")
            base = pkg_dir / "/".join(parts)
        else:
            base = pkg_dir
    else:
        # Absolute import
        if not module_name:
            return None
        parts = module_name.split(".")
        base = Path("/".join(parts))

    # Try: base.py, base/__init__.py
    # Search in common source directories
    search_bases = [Path(""), Path("src")]
    for search_base in search_bases:
        candidate_file = search_base / f"{base}.py"
        candidate_pkg = search_base / base / "__init__.py"

        if (root / candidate_file).is_file():
            return str(candidate_file)
        if (root / candidate_pkg).is_file():
            return str(candidate_pkg)

    return None


def _extract_python_imports(content: str, rel_path: str, repo_root: str) -> list[str]:
    """Extract intra-repo imports from Python source using ast."""
    try:
        tree = ast.parse(content)
    except SyntaxError:
        return []

    targets = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                resolved = _resolve_python_module(alias.name, rel_path, repo_root)
                if resolved:
                    targets.append(resolved)
        elif isinstance(node, ast.ImportFrom):
            module = node.module or ""
            level = node.level or 0
            resolved = _resolve_python_module(module, rel_path, repo_root, level)
            if resolved:
                targets.append(resolved)

    return list(dict.fromkeys(targets))  # deduplicate, preserve order


# ---------------------------------------------------------------------------
# JavaScript / TypeScript
# ---------------------------------------------------------------------------

# Matches: import ... from './path'  |  require('./path')  |  import('./path')
_JS_IMPORT_RE = re.compile(
    r"""(?:from|require\(|import\()\s*['"]([.][^'"]+)['"]""",
    re.MULTILINE,
)


def _resolve_js_import(specifier: str, rel_path: str, repo_root: str) -> str | None:
    """Resolve a relative JS/TS import specifier to a file path."""
    root = Path(repo_root)
    importing_dir = Path(rel_path).parent
    resolved = os.path.normpath(importing_dir / specifier)

    # Try exact match, then common extensions, then index files
    suffixes = ["", ".ts", ".tsx", ".js", ".jsx", "/index.ts", "/index.tsx", "/index.js", "/index.jsx"]
    for suffix in suffixes:
        candidate = resolved + suffix
        if (root / candidate).is_file():
            return candidate

    return None


def _extract_js_imports(content: str, rel_path: str, repo_root: str) -> list[str]:
    """Extract intra-repo imports from JS/TS source using regex."""
    targets = []
    for match in _JS_IMPORT_RE.finditer(content):
        specifier = match.group(1)
        # Only resolve relative imports (starting with . or ..)
        if specifier.startswith("."):
            resolved = _resolve_js_import(specifier, rel_path, repo_root)
            if resolved:
                targets.append(resolved)
    return list(dict.fromkeys(targets))
