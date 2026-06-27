from __future__ import annotations

from pathlib import Path

from syscallfuzz.monitor.doctor import DoctorProbe, check_environment


class Probe(DoctorProbe):
    def system_name(self) -> str:
        return "Linux"

    def kernel_release(self) -> str:
        return "6.8.0-test"

    def path_exists(self, path: Path) -> bool:
        return path == self.bpf_filesystem

    def read_text(self, path: Path) -> str | None:
        return "unexpected"


def test_environment_check_fails_closed_on_missing_features() -> None:
    report = check_environment(Probe())

    assert report.is_supported is False
    failures = {check.name for check in report.checks if not check.supported}
    assert failures == {"kernel BTF", "unprivileged BPF policy"}
