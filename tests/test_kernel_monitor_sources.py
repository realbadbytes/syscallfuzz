from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_kernel_monitor_uses_kprobes_not_syscall_table_hooks() -> None:
    source = (ROOT / "kernel" / "syscallfuzz_monitor" / "syscallfuzz_monitor.c").read_text(
        encoding="utf-8"
    )

    assert "register_kretprobe" in source
    assert "unregister_kretprobe" in source
    assert "trace_sys_enter" not in source
    assert "trace_sys_exit" not in source
    assert "sys_call_table" not in source


def test_kernel_monitor_has_operator_filters() -> None:
    source = (ROOT / "kernel" / "syscallfuzz_monitor" / "syscallfuzz_monitor.c").read_text(
        encoding="utf-8"
    )

    assert "module_param(target_tgid" in source
    assert "module_param(syscall_nr" in source
    assert "module_param_string(syscall_symbol" in source
    assert "module_param(log_args" in source
    assert "current->tgid" in source
    assert "__x64_sys_getcwd" in source


def test_kernel_monitor_synchronizes_unload() -> None:
    source = (ROOT / "kernel" / "syscallfuzz_monitor" / "syscallfuzz_monitor.c").read_text(
        encoding="utf-8"
    )

    assert "synchronize_rcu()" in source


def test_kernel_monitor_rate_limits_event_logs() -> None:
    source = (ROOT / "kernel" / "syscallfuzz_monitor" / "syscallfuzz_monitor.c").read_text(
        encoding="utf-8"
    )

    assert "pr_info_ratelimited" in source


def test_kernel_monitor_makefile_builds_external_module() -> None:
    makefile = (ROOT / "kernel" / "syscallfuzz_monitor" / "Makefile").read_text(
        encoding="utf-8"
    )

    assert "obj-m += syscallfuzz_monitor.o" in makefile
    assert "/lib/modules/$(shell uname -r)/build" in makefile
    assert "M=$(PWD) modules" in makefile
