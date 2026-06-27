from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_pointer_smoke_script_runs_real_lab_campaign() -> None:
    script = (ROOT / "scripts" / "run_pointer_smoke.sh").read_text(encoding="utf-8")

    assert "examples/pointer_corpus.json" in script
    assert "--execute-lab" in script
    assert "generated_case_attempts.json" in script
    assert "generated_invocation_results.json" in script
