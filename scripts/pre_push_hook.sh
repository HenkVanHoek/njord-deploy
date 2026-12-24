#!/usr/bin/env bash
# NjordDeploy Pre-Push Verification Gate (CMMI Niveau 5)
set -u

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
if [ "$(basename "$SCRIPT_DIR")" = "hooks" ]; then
    REPO_ROOT="$(cd "$SCRIPT_DIR/../.." && pwd)"
else
    REPO_ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"
fi
cd "$REPO_ROOT" || exit 1

echo "🛡️ [NjordDeploy Pre-Push Gate] Controleren van secrets, SAST, lint, dependencies en security-tests..."

VENV_BIN="$REPO_ROOT/.venv/bin"

# 1. Waarschuw bij ongetrackte Python-bestanden of key-artefacten
untracked_py=$(git status --porcelain | grep -E '^\?\? .*\.(py|key|pem|p12|pfx)$' | wc -l)
if [ "$untracked_py" -gt 0 ]; then
    echo "⚠️ Let op: Er zijn $untracked_py ongetrackte Python- of key-bestanden aanwezig:"
    git status --porcelain | grep -E '^\?\? .*\.(py|key|pem|p12|pfx)$'
fi

# 2. Secret & Key Hygiene Gate (getrackte bestanden)
if [ -x "$VENV_BIN/python" ]; then
    "$VENV_BIN/python" scripts/check_secrets.py $(git ls-files) || {
        echo "❌ Pre-push gate gefaald: secret of strategie-lek gedetecteerd."
        exit 1
    }
fi

# 3. Ruff Security SAST Gate
if [ -x "$VENV_BIN/ruff" ]; then
    "$VENV_BIN/ruff" check --select S102,S103,S105,S106,S301,S307,S501,S506,S602,S605,S608,S701,F823 src/ || {
        echo "❌ Pre-push gate gefaald: Ruff SAST bevindingen in src/."
        exit 1
    }
    "$VENV_BIN/ruff" check --select S102,S301,S307,S506,S602,S608,S701 . --exclude tests,scripts_oud,docker || {
        echo "❌ Pre-push gate gefaald: Ruff SAST bevindingen."
        exit 1
    }
fi

# 4. Flake8 linting check
if [ -x "$VENV_BIN/flake8" ]; then
    "$VENV_BIN/flake8" src tests --max-line-length=88 || {
        echo "❌ Pre-push gate gefaald: flake8 linter fouten gevonden."
        exit 1
    }
fi

# 5. Dependency CVE Audit
if [ -x "$VENV_BIN/pip-audit" ]; then
    "$VENV_BIN/pip-audit" --progress-spinner off || {
        echo "❌ Pre-push gate gefaald: kwetsbare dependency of pip-audit fout."
        exit 1
    }
fi

# 6. Snelle security/auth & docs-sync unit tests
if [ -x "$VENV_BIN/pytest" ]; then
    "$VENV_BIN/pytest" \
        tests/test_security_utils.py \
        tests/test_auth_utils.py \
        tests/test_auth_routes.py \
        tests/test_edit_secrets.py \
        tests/test_docs_sync_guardrails.py -q || {
        echo "❌ Pre-push gate gefaald: security/auth of docs-sync tests falen. Push geblokkeerd."
        exit 1
    }
fi

echo "✅ NjordDeploy pre-push gate geslaagd. Code is veilig om te pushen."
exit 0
