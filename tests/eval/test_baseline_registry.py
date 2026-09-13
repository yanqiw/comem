from __future__ import annotations

import json
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest

from coordination_memory_mcp.eval.manifest import content_sha256
from coordination_memory_mcp.eval.models import (
    BaselineDataKind,
    BudgetBasis,
    BudgetConfig,
    BudgetMode,
    ComparabilityGrade,
    LimitKind,
)

from .factories import SHA_A, SHA_B, valid_baseline_record, valid_manifest


def write_baseline_jsonl(directory: Path, records: list[Any], name: str = "input.jsonl") -> Path:
    path = directory / name
    path.write_text(
        "".join(record.model_dump_json() + "\n" for record in records), encoding="utf-8"
    )
    return path


def record_matching_manifest(manifest: Any) -> Any:
    return valid_baseline_record().model_copy(
        update={
            "agent": manifest.agent.product,
            "agent_version": manifest.agent.agent_version,
            "agent_package_sha256": manifest.agent.package_sha256,
            "model": manifest.agent.model,
            "effort": manifest.agent.effort,
            "benchmark": manifest.benchmark.name,
            "benchmark_version": manifest.benchmark.version,
            "task_count": manifest.benchmark.task_count,
            "task_ids": manifest.benchmark.task_ids,
            "task_revision_or_commit": manifest.benchmark.task_revision_or_commit,
            "task_manifest_sha256": manifest.benchmark.task_manifest_sha256,
            "runner": manifest.runner.name,
            "runner_version": manifest.runner.version,
            "environment_digest": manifest.runner.image_digest,
            "verifier_digest": manifest.runner.verifier_digest,
            "resource_policy_sha256": content_sha256(manifest.resource_policy),
            "budget_basis": manifest.budget.basis,
            "limit_kind": manifest.budget.limit_kind,
            "limit_value": manifest.budget.limit_value,
        }
    )


def test_sync_snapshot_writes_sorted_immutable_registry(tmp_path: Path) -> None:
    from coordination_memory_mcp.eval.baseline_registry import load_registry, sync_snapshot

    first = valid_baseline_record().model_copy(update={"baseline_id": "z-record"})
    second = valid_baseline_record().model_copy(update={"baseline_id": "a-record"})
    input_path = write_baseline_jsonl(tmp_path, [first, second])

    records_path = sync_snapshot(input_path, tmp_path / "registry")

    assert records_path == tmp_path / "registry" / "1.1" / "records.jsonl"
    assert [record.baseline_id for record in load_registry(records_path)] == [
        "a-record",
        "z-record",
    ]
    assert sync_snapshot(input_path, tmp_path / "registry") == records_path


def test_sync_snapshot_rejects_mutation_of_existing_version(tmp_path: Path) -> None:
    from coordination_memory_mcp.eval.baseline_registry import sync_snapshot

    input_path = write_baseline_jsonl(tmp_path, [valid_baseline_record()])
    sync_snapshot(input_path, tmp_path / "registry")
    changed = valid_baseline_record().model_copy(update={"pass_at_1": 0.75})
    changed_path = write_baseline_jsonl(tmp_path, [changed], name="changed.jsonl")

    with pytest.raises(ValueError, match=r"immutable snapshot 1\.1 already exists"):
        sync_snapshot(changed_path, tmp_path / "registry")


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("record_count", 99),
        ("source_version", "unexpected-version"),
        ("retrieved_at", "2026-07-20T00:00:00Z"),
        ("records_sha256", "f" * 64),
    ],
)
def test_sync_snapshot_rejects_tampered_existing_metadata_without_mutation(
    tmp_path: Path, field: str, value: object
) -> None:
    from coordination_memory_mcp.eval.baseline_registry import sync_snapshot

    input_path = write_baseline_jsonl(tmp_path, [valid_baseline_record()])
    records_path = sync_snapshot(input_path, tmp_path / "registry")
    metadata_path = records_path.with_name("snapshot.json")
    original_records = records_path.read_bytes()
    metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
    metadata[field] = value
    tampered_metadata = json.dumps(metadata, sort_keys=True, separators=(",", ":")).encode("utf-8")
    metadata_path.write_bytes(tampered_metadata)

    with pytest.raises(ValueError, match=r"immutable snapshot 1\.1 already exists"):
        sync_snapshot(input_path, tmp_path / "registry")

    assert records_path.read_bytes() == original_records
    assert metadata_path.read_bytes() == tampered_metadata


def test_sync_snapshot_accepts_formatting_only_reimport(tmp_path: Path) -> None:
    from coordination_memory_mcp.eval.baseline_registry import sync_snapshot

    record = valid_baseline_record()
    original = write_baseline_jsonl(tmp_path, [record])
    records_path = sync_snapshot(original, tmp_path / "registry")
    reformatted = tmp_path / "reformatted.jsonl"
    reformatted.write_text(
        json.dumps(record.model_dump(mode="json"), indent=2).replace("\n", " ") + "\n",
        encoding="utf-8",
    )

    assert sync_snapshot(reformatted, tmp_path / "registry") == records_path


def test_sync_snapshot_fails_safely_when_another_writer_holds_version_claim(
    tmp_path: Path,
) -> None:
    from coordination_memory_mcp.eval.baseline_registry import sync_snapshot

    registry_root = tmp_path / "registry"
    claim_dir = registry_root / ".1.1.sync-lock"
    claim_dir.mkdir(parents=True)
    owner_path = claim_dir / "owner"
    owner_path.write_text("other-writer", encoding="utf-8")

    with pytest.raises(ValueError, match="synchronization is already in progress"):
        sync_snapshot(write_baseline_jsonl(tmp_path, [valid_baseline_record()]), registry_root)

    assert not (registry_root / "1.1").exists()
    assert owner_path.read_text(encoding="utf-8") == "other-writer"


@pytest.mark.parametrize(
    "payload",
    [b"", b"not json\n", b'{"baseline_id": "missing fields"}\n'],
)
def test_sync_snapshot_rejects_invalid_sources_without_partial_directory(
    tmp_path: Path, payload: bytes
) -> None:
    from coordination_memory_mcp.eval.baseline_registry import sync_snapshot

    input_path = tmp_path / "input.jsonl"
    input_path.write_bytes(payload)

    with pytest.raises(ValueError):
        sync_snapshot(input_path, tmp_path / "registry")

    assert not (tmp_path / "registry" / "1.1").exists()


def test_sync_snapshot_rejects_duplicate_ids_mixed_versions_and_partial_snapshot(
    tmp_path: Path,
) -> None:
    from coordination_memory_mcp.eval.baseline_registry import sync_snapshot

    record = valid_baseline_record()
    duplicate_path = write_baseline_jsonl(tmp_path, [record, record])
    with pytest.raises(ValueError, match="duplicate baseline_id"):
        sync_snapshot(duplicate_path, tmp_path / "registry")
    assert not (tmp_path / "registry" / "1.1").exists()

    other_version = record.model_copy(update={"baseline_id": "other", "source_version": "1.2"})
    mixed_path = write_baseline_jsonl(tmp_path, [record, other_version], "mixed.jsonl")
    with pytest.raises(ValueError, match="exactly one source_version"):
        sync_snapshot(mixed_path, tmp_path / "registry")
    assert not (tmp_path / "registry" / "1.1").exists()

    partial_dir = tmp_path / "registry" / "1.1"
    partial_dir.mkdir(parents=True)
    (partial_dir / "records.jsonl").write_text(record.model_dump_json() + "\n", encoding="utf-8")
    path = write_baseline_jsonl(tmp_path, [record], "valid.jsonl")
    with pytest.raises(ValueError, match="partial"):
        sync_snapshot(path, tmp_path / "registry")


def test_load_registry_rejects_hand_edited_records_or_snapshot(tmp_path: Path) -> None:
    from coordination_memory_mcp.eval.baseline_registry import load_registry, sync_snapshot

    records_path = sync_snapshot(
        write_baseline_jsonl(tmp_path, [valid_baseline_record()]), tmp_path / "registry"
    )
    records_path.write_text(valid_baseline_record().model_dump_json() + "\n", encoding="utf-8")
    with pytest.raises(ValueError, match="hash"):
        load_registry(records_path)


def test_sync_snapshot_rejects_latest_and_empty_input(tmp_path: Path) -> None:
    from coordination_memory_mcp.eval.baseline_registry import sync_snapshot

    empty_path = tmp_path / "empty.jsonl"
    empty_path.write_text("", encoding="utf-8")
    with pytest.raises(ValueError, match="at least one"):
        sync_snapshot(empty_path, tmp_path / "registry")

    latest = valid_baseline_record().model_copy(update={"source_version": "LATEST"})
    latest_path = write_baseline_jsonl(tmp_path, [latest], "latest.jsonl")
    with pytest.raises(ValueError, match="moving baseline version 'latest' is forbidden"):
        sync_snapshot(latest_path, tmp_path / "registry")


def test_exact_record_is_grade_a() -> None:
    from coordination_memory_mcp.eval.baseline_registry import assess_baseline

    manifest = valid_manifest()
    record = record_matching_manifest(manifest)
    match = assess_baseline(record, manifest)

    assert match.grade is ComparabilityGrade.A
    assert match.usable_for_uplift is True
    assert match.exact_task_intersection == ("task-a", "task-b")


@pytest.mark.parametrize(
    ("field", "value", "reason"),
    [
        ("model", "different-model", "model mismatch"),
        ("effort", "medium", "effort mismatch"),
        ("benchmark_version", "2.0", "benchmark version mismatch"),
        ("task_count", 3, "task count mismatch"),
    ],
)
def test_material_mismatch_is_grade_c(field: str, value: object, reason: str) -> None:
    from coordination_memory_mcp.eval.baseline_registry import assess_baseline

    manifest = valid_manifest()
    record = record_matching_manifest(manifest).model_copy(update={field: value})
    match = assess_baseline(record, manifest)

    assert match.grade is ComparabilityGrade.C
    assert match.usable_for_uplift is False
    assert reason in match.reasons


def test_missing_minor_version_detail_is_grade_b() -> None:
    from coordination_memory_mcp.eval.baseline_registry import assess_baseline

    manifest = valid_manifest()
    record = record_matching_manifest(manifest).model_copy(
        update={"agent_version": None, "agent_package_sha256": None}
    )
    match = assess_baseline(record, manifest)

    assert match.grade is ComparabilityGrade.B
    assert "agent version is not published" in match.reasons


def test_team_scaled_is_directional_not_same_budget_uplift() -> None:
    from coordination_memory_mcp.eval.baseline_registry import assess_baseline

    manifest = valid_manifest().model_copy(
        update={
            "budget": BudgetConfig(
                mode=BudgetMode.TEAM_SCALED,
                basis=BudgetBasis.OBSERVED_EX_POST,
                limit_kind=LimitKind.NONE,
                limit_value=None,
                aggregate_multiplier=Decimal("4"),
            )
        }
    )
    match = assess_baseline(record_matching_manifest(manifest), manifest)

    assert match.grade in {ComparabilityGrade.A, ComparabilityGrade.B}
    assert match.usable_for_uplift is False
    assert "capability frontier" in match.permitted_conclusion


def test_task_identity_rules_and_declared_grade_cap() -> None:
    from coordination_memory_mcp.eval.baseline_registry import assess_baseline

    manifest = valid_manifest()
    matching = record_matching_manifest(manifest)
    different_ids = matching.model_copy(update={"task_ids": ("other-a", "other-b")})
    assert assess_baseline(different_ids, manifest).grade is ComparabilityGrade.C

    proof_by_hash = matching.model_copy(update={"task_ids": None})
    assert assess_baseline(proof_by_hash, manifest).grade is ComparabilityGrade.B
    no_proof = proof_by_hash.model_copy(
        update={"task_manifest_sha256": None, "task_revision_or_commit": None}
    )
    assert assess_baseline(no_proof, manifest).grade is ComparabilityGrade.C
    declared_b = matching.model_copy(update={"comparability_grade": ComparabilityGrade.B})
    assert assess_baseline(declared_b, manifest).grade is ComparabilityGrade.B
    declared_c = matching.model_copy(update={"comparability_grade": ComparabilityGrade.C})
    declared_c_match = assess_baseline(declared_c, manifest)
    assert declared_c_match.grade is ComparabilityGrade.C
    assert "registry record declares Grade C" in declared_c_match.reasons


@pytest.mark.parametrize(
    "field,value,reason",
    [
        ("agent_version", "other", "agent version mismatch"),
        ("agent_package_sha256", SHA_B, "agent package checksum mismatch"),
        ("runner", None, "runner is not published"),
        ("runner_version", "other", "runner version mismatch"),
        ("environment_digest", SHA_A, "environment digest mismatch"),
        ("verifier_digest", SHA_A, "verifier digest mismatch"),
        ("resource_policy_sha256", SHA_A, "resource policy fingerprint mismatch"),
    ],
)
def test_execution_details_fail_closed(field: str, value: object, reason: str) -> None:
    from coordination_memory_mcp.eval.baseline_registry import assess_baseline

    manifest = valid_manifest()
    match = assess_baseline(
        record_matching_manifest(manifest).model_copy(update={field: value}), manifest
    )
    assert (match.grade is ComparabilityGrade.C) == ("mismatch" in reason)
    assert reason in match.reasons


def test_budget_comparison_and_data_kind(tmp_path: Path) -> None:
    from coordination_memory_mcp.eval.baseline_registry import (
        assess_baseline,
        load_registry,
        sync_snapshot,
    )

    manifest = valid_manifest().model_copy(
        update={
            "budget": BudgetConfig(
                mode=BudgetMode.BUDGET_MATCHED,
                basis=BudgetBasis.CONFIGURED_HARD_LIMIT,
                limit_kind=LimitKind.TOKENS,
                limit_value=Decimal("1000"),
                aggregate_multiplier=Decimal("1"),
            )
        }
    )
    record = record_matching_manifest(manifest)
    assert assess_baseline(record, manifest).comparison_kind.value == "aggregate_external"
    mismatched = record.model_copy(update={"limit_value": Decimal("999")})
    assert assess_baseline(mismatched, manifest).grade is ComparabilityGrade.C
    missing = record.model_copy(
        update={"budget_basis": None, "limit_kind": None, "limit_value": None}
    )
    assert assess_baseline(missing, manifest).grade is ComparabilityGrade.B
    task_level = record.model_copy(
        update={
            "data_kind": BaselineDataKind.TASK_LEVEL,
            "task_scores": {"task-a": 1.0, "task-b": 0.0},
        }
    )
    path = sync_snapshot(write_baseline_jsonl(tmp_path, [task_level]), tmp_path / "registry")
    assert load_registry(path)[0].data_kind is BaselineDataKind.TASK_LEVEL
    assert assess_baseline(task_level, manifest).comparison_kind.value == "paired_task_level"
