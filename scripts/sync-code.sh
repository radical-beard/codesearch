#!/bin/bash
# Sync code directories to mac-mini for indexing
# Run via launchd or manually: bash scripts/sync-code.sh
set -euo pipefail

REMOTE="mac-mini"

COMMON_EXCLUDES=(
    --exclude='node_modules' --exclude='target' --exclude='dist'
    --exclude='build' --exclude='out' --exclude='.git'
    --exclude='.venv' --exclude='venv' --exclude='coverage'
    --exclude='__pycache__' --exclude='.mypy_cache'
    --exclude='.next' --exclude='.turbo' --exclude='.cache'
    --exclude='.eggs' --exclude='*.egg-info'
)

sync_dir() {
    local src="$1" dest="$2"
    if [ -d "$src" ]; then
        ssh "$REMOTE" "mkdir -p $dest"
        rsync -az --delete "${COMMON_EXCLUDES[@]}" "$src/" "$REMOTE:$dest/"
    fi
}

# ~/workplace/ -> mac-mini:~/Mirror/workplace/
sync_dir "$HOME/workplace" "/Users/jacobmorgan/Mirror/workplace"

# ~/.claude/ -> mac-mini:~/Mirror/claude/ (config only, not session data)
if [ -d "$HOME/.claude" ]; then
    ssh "$REMOTE" "mkdir -p /Users/jacobmorgan/Mirror/claude"
    rsync -az --delete "${COMMON_EXCLUDES[@]}" \
        --exclude='*.jsonl' --exclude='projects/' --exclude='sessions/' \
        --exclude='backups/' --exclude='telemetry/' --exclude='cache/' \
        --exclude='file-history/' --exclude='paste-cache/' \
        --exclude='debug/' --exclude='shell-snapshots/' \
        --exclude='stats-cache.json' --exclude='history.jsonl' \
        "$HOME/.claude/" "$REMOTE:/Users/jacobmorgan/Mirror/claude/"
fi

# ~/.config/crucible/ -> mac-mini:~/Mirror/crucible/
sync_dir "$HOME/.config/crucible" "/Users/jacobmorgan/Mirror/crucible"

# ~/.config/dotfiles/ -> mac-mini:~/Mirror/dotfiles/
sync_dir "$HOME/.config/dotfiles" "/Users/jacobmorgan/Mirror/dotfiles"
