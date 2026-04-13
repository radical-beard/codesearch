import os
from pathlib import Path

PGHOST = os.environ.get("CODESEARCH_PGHOST", "localhost")
PGPORT = int(os.environ.get("CODESEARCH_PGPORT", "5433"))
PGDATABASE = os.environ.get("CODESEARCH_PGDB", "semantic_search")
PGUSER = os.environ.get("CODESEARCH_PGUSER", os.environ.get("USER", ""))

OLLAMA_BASE_URL = os.environ.get("CODESEARCH_OLLAMA_URL", "http://localhost:11434")
EMBEDDING_MODEL = os.environ.get("CODESEARCH_EMBEDDING_MODEL", "qwen3-embedding:0.6b")
EMBEDDING_DIM = 1024
EMBEDDING_BATCH_SIZE = 32

# Remote API server (the mac-mini HTTP endpoint)
CODESEARCH_API_URL = os.environ.get(
    "CODESEARCH_API_URL", "https://jacobs-mac-mini.tail4052cc.ts.net/codesearch"
)

# Active-projects registry (XDG convention)
PROJECTS_FILE = Path(os.path.expanduser("~/.local/share/codesearch/active-projects.json"))

MANIFEST_ROOT = Path(
    os.environ.get(
        "CODESEARCH_MANIFEST_ROOT",
        os.path.expanduser("~/.config/opencode/.runtime/index-refresh/manifests"),
    )
)

# Chunking parameters for code files
MAX_CHUNK_CHARS = 2000
TARGET_CHUNK_CHARS = 1500
CHUNK_OVERLAP_CHARS = 200

# Mirror roots on mac-mini (where rsync puts code files)
MIRROR_ROOTS = {
    "workplace": Path(os.path.expanduser("~/Mirror/workplace")),
    "opencode": Path(os.path.expanduser("~/Mirror/opencode")),
    "dotfiles": Path(os.path.expanduser("~/Mirror/dotfiles")),
}

# Directories always excluded from code indexing (even without .gitignore)
ALWAYS_EXCLUDE_DIRS = {
    ".git", ".hg", ".svn",
    "node_modules", "dist", "build", "target", "out",
    "coverage", ".venv", "venv", "vendor", "third_party",
    ".idea", ".vscode", ".next", ".turbo",
    ".cache", ".runtime",
    "__pycache__", ".mypy_cache", ".pytest_cache", ".tox", ".eggs",
    "test", "tests", "spec", "specs", "__tests__", "__test__",
    "fixtures", "testdata", "test_data", "testing",
    ".gradle", ".maven", ".cargo", ".npm",
}

# Files always excluded from code indexing
ALWAYS_EXCLUDE_FILES = {
    "package-lock.json", "yarn.lock", "pnpm-lock.yaml",
    "Cargo.lock", "Gemfile.lock", "poetry.lock", "composer.lock",
    "go.sum", "flake.lock", "Pipfile.lock",
    ".DS_Store", "Thumbs.db",
}

# File extensions to include for code indexing
CODE_INCLUDE_EXTENSIONS = {
    ".py", ".rs", ".go", ".js", ".ts", ".tsx", ".jsx",
    ".c", ".cpp", ".h", ".hpp",
    ".java", ".kt", ".swift",
    ".rb", ".lua", ".sh", ".bash", ".zsh",
    ".sql", ".graphql",
    ".yaml", ".yml", ".toml", ".json", ".xml",
    ".md", ".txt", ".rst",
    ".html", ".css", ".scss",
    ".dockerfile", ".tf", ".hcl",
    ".el", ".vim",
}

# Also include files with no extension that match these names
CODE_INCLUDE_NAMES = {
    "Makefile", "Dockerfile", "Containerfile",
    "Rakefile", "Gemfile", "Justfile",
    ".gitignore", ".dockerignore", ".editorconfig",
}

# Max file size to index (skip very large files)
CODE_MAX_FILE_BYTES = 512 * 1024  # 512 KB
