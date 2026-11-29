#!/usr/bin/env bash
# Worktree setup: T3 runs `[ ! -f setup-worktree.sh ] || bash setup-worktree.sh` in each new worktree.
# Installs what .github/workflows/test.yml installs, into .venv and control/ui/node_modules.
# Safe to re-run by hand. Refuses the main checkout, logs to .t3-setup.log.
set -euo pipefail
cd "$(dirname "$0")"
gitdir=$(git rev-parse --absolute-git-dir)
if [ "$(cd "$gitdir" && pwd -P)" = "$(cd "$(git rev-parse --git-common-dir)" && pwd -P)" ]; then
  echo "setup-worktree: $PWD is the main checkout, not a worktree; refusing" >&2
  exit 1
fi
exec > >(tee -a .t3-setup.log) 2>&1
echo "== setup start $(date -Is) pid $$"
trap 'echo "== setup exit $? $(date -Is)"' EXIT
[ -x .venv/bin/python ] || python3 -m venv .venv
.venv/bin/python -m pip install -q --disable-pip-version-check -e "./sprite[test]" -r control/requirements.txt
(cd control/ui && npm ci --no-audit --no-fund --loglevel=error)
