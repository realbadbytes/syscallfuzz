from __future__ import annotations

import platform
from dataclasses import dataclass
from pathlib import Path

from syscallfuzz.domain.models import DoctorCheck, DoctorReport


@dataclass(frozen=True)
class DoctorProbe:
    bpf_filesystem: Path = Path("/sys/fs/bpf")
    btf_vmlinux: Path = Path("/sys/kernel/btf/vmlinux")
    unprivileged_bpf_disabled: Path = Path("/proc/sys/kernel/unprivileged_bpf_disabled")

    def system_name(self) -> str:
        return platform.system()

    def kernel_release(self) -> str:
        return platform.release()

    def path_exists(self, path: Path) -> bool:
        return path.exists()

    def read_text(self, path: Path) -> str | None:
        try:
            return path.read_text(encoding="utf-8").strip()
        except OSError:
            return None


def check_environment(probe: DoctorProbe) -> DoctorReport:
    system_name = probe.system_name()
    checks = (
        _linux_check(system_name=system_name, kernel_release=probe.kernel_release()),
        _path_check(probe=probe, name="bpffs", path=probe.bpf_filesystem),
        _path_check(probe=probe, name="kernel BTF", path=probe.btf_vmlinux),
        _unprivileged_bpf_check(probe),
    )
    return DoctorReport(checks=checks)


def _linux_check(*, system_name: str, kernel_release: str) -> DoctorCheck:
    if system_name == "Linux":
        return DoctorCheck(name="linux", supported=True, detail=f"kernel {kernel_release}")
    return DoctorCheck(name="linux", supported=False, detail=f"found {system_name}")


def _path_check(*, probe: DoctorProbe, name: str, path: Path) -> DoctorCheck:
    if probe.path_exists(path):
        return DoctorCheck(name=name, supported=True, detail=str(path))
    return DoctorCheck(name=name, supported=False, detail=f"{path} not found")


def _unprivileged_bpf_check(probe: DoctorProbe) -> DoctorCheck:
    raw_value = probe.read_text(probe.unprivileged_bpf_disabled)
    if raw_value is None:
        return DoctorCheck(
            name="unprivileged BPF policy",
            supported=False,
            detail=f"{probe.unprivileged_bpf_disabled} not readable",
        )
    if raw_value in {"0", "1", "2"}:
        return DoctorCheck(
            name="unprivileged BPF policy",
            supported=True,
            detail=f"value {raw_value}; privileged loader may still be required",
        )
    return DoctorCheck(
        name="unprivileged BPF policy",
        supported=False,
        detail=f"unexpected value {raw_value!r}",
    )
