#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
LAB_DIR="${1:-$(mktemp -d)}"
RUN_ID="pointer-smoke"
PYTHON="${PYTHON:-python3}"

if [ -x "$ROOT_DIR/.venv/bin/syscallfuzz" ]; then
  SYSCALLFUZZ=("$ROOT_DIR/.venv/bin/syscallfuzz")
else
  SYSCALLFUZZ=("$PYTHON" -m syscallfuzz.cli)
  export PYTHONPATH="$ROOT_DIR/src${PYTHONPATH:+:$PYTHONPATH}"
fi

set +e
"${SYSCALLFUZZ[@]}" campaign run \
  --corpus "$ROOT_DIR/examples/pointer_corpus.json" \
  --artifact-base "$LAB_DIR" \
  --artifact-root runs/pointer \
  --run-id "$RUN_ID" \
  --seed 1234 \
  --max-cases 1 \
  --timeout-ms 500 \
  --mutator boundary_integer \
  --execute-lab \
  --json
EXIT_CODE=$?
set -e

set +e
"$PYTHON" - "$LAB_DIR" "$EXIT_CODE" <<'PY'
from __future__ import annotations

import json
import sys
from pathlib import Path

lab_dir = Path(sys.argv[1])
exit_code = int(sys.argv[2])
result_path = lab_dir / "runs" / "pointer" / "generated_invocation_results.json"
attempt_path = lab_dir / "runs" / "pointer" / "generated_case_attempts.json"
results = json.loads(result_path.read_text(encoding="utf-8"))
payload = results[-1]["result"]
print(f"lab_dir={lab_dir}")
print(f"exit_code={exit_code}")
print(f"attempts={attempt_path}")
print(
    "result="
    f"status={payload['status']} syscall={payload['syscall']} "
    f"nr={payload['syscall_nr']} return_value={payload.get('return_value')}"
)
PY
POSTPROCESS_EXIT=$?
set -e
if [ "$POSTPROCESS_EXIT" -ne 0 ]; then
  echo "result_summary_failed=$POSTPROCESS_EXIT"
  if [ "$EXIT_CODE" -eq 0 ]; then
    exit "$POSTPROCESS_EXIT"
  fi
  exit "$EXIT_CODE"
fi

exit "$EXIT_CODE"
