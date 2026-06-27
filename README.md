# SyscallFuzz

SyscallFuzz is a small Linux syscall fuzzing harness for disposable VMs. It runs syscall cases through
`libc.syscall`, writes each attempted case to disk before execution, and records the syscall result if the
VM survives. The goal is simple: after a kernel crash, you should know the last case that was sent.

## Why

Kernel syscall fuzzing can crash the machine. If the fuzzer only keeps state in memory, the most important
case can disappear with the crash.

This project keeps the loop small:

- generate a syscall case from a JSON corpus
- write the attempted case to disk
- call the real Linux syscall
- record the result
- optionally load a kernel module that logs matching syscall entry and return events

Use it in a throwaway VM. Do not run kernel fuzzing on a machine you care about.

## Requirements

- Linux x86_64
- Python 3.12 or newer
- root privileges for loading the kernel monitor module
- matching kernel headers if you want to build `kernel/syscallfuzz_monitor`

If the package is installed in a local virtualenv, use `.venv/bin/syscallfuzz`. From a source checkout,
you can also run the CLI with:

```sh
PYTHONPATH=src python3 -m syscallfuzz.cli --help
```

## Example: Run A Real `openat` Case

This example uses `examples/minimal_corpus.json`. It calls `openat(257)` with an empty path. On Linux this
returns `errno=2` (`ENOENT`), so the CLI exits `1` because the run produced a finding.

```sh
LAB_DIR="$(mktemp -d)"

set +e
PYTHONPATH=src python3 -m syscallfuzz.cli campaign run \
  --corpus examples/minimal_corpus.json \
  --artifact-base "$LAB_DIR" \
  --artifact-root runs/openat \
  --run-id openat-smoke \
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

Expected result:

- CLI exit code: `1`
- syscall result: `status=failed`, `syscall=openat`, `syscall_nr=257`, `errno=2`
- attempted case is already on disk in `generated_case_attempts.json`

## Example: Run A Pointer Syscall

This example runs `getcwd(79)` with an output buffer pointer. It proves the harness can pass a userspace
pointer into a real syscall.

```sh
scripts/run_pointer_smoke.sh
```

Expected result:

```text
exit_code=0
result=status=completed syscall=getcwd nr=79 return_value=<positive length>
```

The script prints the temporary lab directory so you can inspect:

- `generated_case_attempts.json`
- `generated_invocation_results.json`
- `execution_summaries.json`

## Kernel Monitor

The sample monitor is an out-of-tree Linux kernel module. It uses a `kretprobe` on one syscall wrapper
symbol and logs matching entry and return events with `pr_info_ratelimited`.

Build and load it as root:

```sh
cd kernel/syscallfuzz_monitor
make
insmod syscallfuzz_monitor.ko syscall_symbol=__x64_sys_getcwd syscall_nr=79
cd ../..

scripts/run_pointer_smoke.sh
dmesg | tail -50 | grep syscallfuzz_monitor

rmmod syscallfuzz_monitor
```

Notes:

- `syscall_symbol=__x64_sys_getcwd` monitors the x86_64 kernel wrapper for `getcwd`.
- `syscall_nr=79` is only the label printed in logs.
- `target_tgid=<pid>` can narrow logging to one process group.
- Kernel headers must exist at `/lib/modules/$(uname -r)/build` for `make` to work.

## What Is In This Repo

- `src/syscallfuzz/` - Python CLI, corpus loader, generator, recorder, and syscall invoker
- `examples/minimal_corpus.json` - `openat` smoke corpus
- `examples/pointer_corpus.json` - `getcwd` output-buffer smoke corpus
- `scripts/run_pointer_smoke.sh` - easy pointer syscall smoke run
- `kernel/syscallfuzz_monitor/` - sample kprobe kernel monitor module
- `tests/` - unit and smoke tests
- `Standards/` - vendored TALUS engineering standards used for project process and review gates

## Credits

The `Standards/` directory is vendored from the TALUS Coding Standard project by `fvsion`:
`https://github.com/fvsion/TALUS_Coding_Standard`.

## Test

```sh
PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src python3 -m pytest
```
