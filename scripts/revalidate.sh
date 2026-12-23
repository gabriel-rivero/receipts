#!/usr/bin/env bash
# Re-verify due receipts. Cron/timer entry point; exit 1 if anything turned broken.
set -uo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."
mkdir -p .revalidate
stamp="$(date -u +%Y-%m-%dT%H:%M:%SZ)"
uv run receipts revalidate --due --json > .revalidate/last.json 2> .revalidate/last.err
rc=$?
printf '%s rc=%s\n' "$stamp" "$rc" > .revalidate/last_run
if [ "$rc" -ne 0 ]; then
  echo "receipts revalidate: rc=$rc — see $(pwd)/.revalidate/last.json" >&2
fi
exit "$rc"
