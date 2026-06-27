# SyscallFuzz

SyscallFuzz is a small Linux syscall fuzzing harness for disposable lab VMs. It generates deterministic syscall cases, writes each attempted case to disk before invoking it, and records the result if the VM survives. Use it to reproduce the last attempted syscall after a crash, not as a general monitoring platform.

```sh
LAB_DIR="$(mktemp -d)"

set +e
.venv/bin/syscallfuzz campaign run \
  --corpus examples/minimal_corpus.json \
  --artifact-base "$LAB_DIR" \
  --artifact-root runs/openat \
  --run-id ba8b5831-a17b-5041-a1ae-bbb5e4498a05 \
  --seed 1234 \
  --max-cases 1 \
  --timeout-ms 500 \
  --mutator boundary_integer \
  --execute-lab \
  --json
EXIT_CODE=$?
set -e

echo "exit_code=$EXIT_CODE"
cat "$LAB_DIR/runs/openat/generated_case_attempts.json"
cat "$LAB_DIR/runs/openat/generated_invocation_results.json"
cat "$LAB_DIR/runs/openat/findings.json"
```

For the checked-in `openat` case, the CLI exits `1` because the case produced a finding; the syscall result
inside `generated_invocation_results.json` records `errno` as `2`.
# syscallfuzz
