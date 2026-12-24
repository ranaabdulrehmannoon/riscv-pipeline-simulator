#!/usr/bin/env bash
# Run every automated quality gate (POSIX shells: Linux, macOS, Git Bash).
set -euo pipefail
root="$(cd "$(dirname "$0")/.." && pwd)"

if [[ -x "$root/backend/.venv/bin/python" ]]; then
  py="$root/backend/.venv/bin/python"
else
  py="$root/backend/.venv/Scripts/python.exe"
fi

step() { printf '\n==> %s\n' "$1"; }

cd "$root/backend"
step "backend: ruff lint";   "$py" -m ruff check .
step "backend: ruff format"; "$py" -m ruff format --check .
step "backend: mypy";        "$py" -m mypy
step "backend: pytest";      "$py" -m pytest

cd "$root/frontend"
step "frontend: typecheck";  npm run -s typecheck
step "frontend: eslint";     npm run -s lint
step "frontend: prettier";   npm run -s format:check
step "frontend: vitest";     npm run -s test
step "frontend: build";      npm run -s build
step "frontend: e2e";        npm run -s test:e2e

printf '\nAll checks passed.\n'
