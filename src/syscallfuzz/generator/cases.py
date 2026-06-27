from __future__ import annotations

import hashlib
import json
from collections.abc import Sequence
from typing import Final

from syscallfuzz.domain.models import GeneratedCase, SyscallCorpus

GENERATOR_ID: Final = "sha256-slot@1"


class CaseGeneratorError(RuntimeError):
    pass


def generate_case_stream(
    *,
    corpus: SyscallCorpus,
    seed: int,
    mutator_sequence: Sequence[str],
    max_cases: int,
) -> tuple[GeneratedCase, ...]:
    if seed < 0:
        raise CaseGeneratorError("seed must be at least 0")
    if max_cases < 1:
        raise CaseGeneratorError("max_cases must be at least 1")
    if not corpus.cases:
        raise CaseGeneratorError("corpus must contain at least one case")
    if not mutator_sequence:
        raise CaseGeneratorError("mutator_sequence must not be empty")
    if any(not mutator for mutator in mutator_sequence):
        raise CaseGeneratorError("mutator_sequence must contain only non-empty values")

    cases: list[GeneratedCase] = []
    mutators = tuple(mutator_sequence)
    for case_index in range(max_cases):
        source_case = corpus.cases[
            _case_slot(corpus=corpus, seed=seed, mutators=mutators, case_index=case_index)
        ]
        cases.append(
            GeneratedCase(
                case_index=case_index,
                stream_case_id=_stream_case_id(
                    corpus=corpus,
                    seed=seed,
                    mutators=mutators,
                    case_index=case_index,
                    source_case_id=source_case.case_id,
                ),
                source_case_id=source_case.case_id,
                case=source_case,
            )
        )
    return tuple(cases)


def _case_slot(
    *, corpus: SyscallCorpus, seed: int, mutators: tuple[str, ...], case_index: int
) -> int:
    digest = _digest(
        {
            "case_index": case_index,
            "corpus_revision": corpus.corpus_revision,
            "generator": GENERATOR_ID,
            "mutator_sequence": list(mutators),
            "seed": seed,
        }
    )
    return int(digest[:16], 16) % len(corpus.cases)


def _stream_case_id(
    *,
    corpus: SyscallCorpus,
    seed: int,
    mutators: tuple[str, ...],
    case_index: int,
    source_case_id: str,
) -> str:
    digest = _digest(
        {
            "case_index": case_index,
            "corpus_revision": corpus.corpus_revision,
            "generator": GENERATOR_ID,
            "mutator_sequence": list(mutators),
            "seed": seed,
            "source_case_id": source_case_id,
        }
    )
    return f"{corpus.corpus_revision}:{GENERATOR_ID}:case:{case_index}:{digest[:16]}"


def _digest(payload: dict[str, object]) -> str:
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()
