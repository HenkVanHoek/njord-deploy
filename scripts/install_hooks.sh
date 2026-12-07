#!/usr/bin/env bash
# Installeer de versioned NjordDeploy pre-push gate als .git/hooks/pre-push symlink
# en herstel een eventueel legacy pre-commit hook venv-pad.
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
TARGET="$REPO_ROOT/scripts/pre_push_hook.sh"
HOOK_PATH="$REPO_ROOT/.git/hooks/pre-push"
PRE_COMMIT_PATH="$REPO_ROOT/.git/hooks/pre-commit"

chmod +x "$TARGET"
ln -sf ../../scripts/pre_push_hook.sh "$HOOK_PATH"
echo "✅ NjordDeploy pre-push gate geactiveerd via symlink: $HOOK_PATH -> ../../scripts/pre_push_hook.sh"

if [ -f "$PRE_COMMIT_PATH" ] && grep -q "PiSelfhosting/.venv/bin/python" "$PRE_COMMIT_PATH"; then
    sed -i 's|/home/hvhoek/PycharmProjects/PiSelfhosting/.venv/bin/python|/home/hvhoek/PycharmProjects/njord-deploy/.venv/bin/python|g' "$PRE_COMMIT_PATH"
    echo "✅ Legacy PiSelfhosting venv-pad in pre-commit hersteld naar njord-deploy/.venv"
fi
