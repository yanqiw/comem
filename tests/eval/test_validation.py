from __future__ import annotations

from contextlib import suppress
from decimal import Decimal
from pathlib import Path

import pytest
import yaml

import coordination_memory_mcp.eval.validation as validation
from coordination_memory_mcp.eval.baseline_registry import sync_snapshot
from coordination_memory_mcp.eval.manifest import experiment_id, load_manifest
from coordination_memory_mcp.eval.models import (
    BenchmarkName,
    BudgetMode,
    ComparabilityGrade,
    ExperimentDraft,
    RunnerName,
    WorkspaceMode,
)
from coordination_memory_mcp.eval.validation import (
    build_manifest,
    validate_manifest_against_baseline,
)

from .factories import SHA_B, valid_manifest
from .test_baseline_registry import record_matching_manifest, write_baseline_jsonl


def manifest_for_benchmark(
    *, benchmark: BenchmarkName, runner: RunnerName, workspace: WorkspaceMode
):
    manifest = valid_manifest()
    version = "1.1" if benchmark is BenchmarkName.DEEPSWE else "2.1"
    return manifest.model_copy(
        update={
            "benchmark": manifest.benchmark.model_copy(update={"name": benchmark, "version": version}),
            "runner": manifest.runner.model_copy(update={"name": runner}),
            "treatment": manifest.treatment.model_copy(update={"workspace_mode": workspace}),
        }
    )


@pytest.mark.parametrize(
    ("benchmark", "runner", "workspace", "message"),
    [
        (
            BenchmarkName.DEEPSWE,
            RunnerName.HARBOR,
            WorkspaceMode.GIT_WORKTREE,
            "DeepSWE v1.1 requires Pier",
        ),
        (
            BenchmarkName.DEEPSWE,
            RunnerName.PIER,
            WorkspaceMode.SHARED_INTEGRATOR,
            "DeepSWE v1.1 requires git_worktree",
        ),
        (
            BenchmarkName.TERMINAL_BENCH,
            RunnerName.PIER,
            WorkspaceMode.SHARED_INTEGRATOR,
            "Terminal-Bench 2.1 requires Harbor",
        ),
        (
            BenchmarkName.TERMINAL_BENCH,
            RunnerName.HARBOR,
            WorkspaceMode.GIT_WORKTREE,
            "Terminal-Bench 2.1 requires shared_integrator",
        ),
    ],
)
def test_runner_workspace_contracts(
    benchmark: BenchmarkName,
    runner: RunnerName,
    workspace: WorkspaceMode,
    message: str,
) -> None:
    manifest = manifest_for_benchmark(benchmark=benchmark, runner=runner, workspace=workspace)

    with pytest.raises(ValueError, match=message):
        validate_manifest_against_baseline(manifest, record_matching_manifest(manifest))


def test_deepswe_requires_pier_at_least_030() -> None:
    manifest = valid_manifest().model_copy(
        update={"runner": valid_manifest().runner.model_copy(update={"version": "0.2.9"})}
    )

    with pytest.raises(ValueError, match=r"DeepSWE requires Pier >= 0\.3\.0"):
        validate_manifest_against_baseline(manifest, record_matching_manifest(manifest))


@pytest.mark.parametrize("version", ["pier-0.3.0", "0.3.0-rc.1"])
def test_deepswe_rejects_nonnumeric_or_prerelease_pier_versions(version: str) -> None:
    manifest = valid_manifest().model_copy(
        update={"runner": valid_manifest().runner.model_copy(update={"version": version})}
    )

    with pytest.raises(ValueError, match=r"DeepSWE requires Pier >= 0\.3\.0"):
        validate_manifest_against_baseline(manifest, record_matching_manifest(manifest))


def test_formal_manifest_requires_three_workers() -> None:
    manifest = valid_manifest()
    treatment = manifest.treatment.model_copy(update={"worker_slots": 2})

    with pytest.raises(ValueError, match="formal treatment requires three worker slots"):
        validate_manifest_against_baseline(
            manifest.model_copy(update={"treatment": treatment}),
            record_matching_manifest(manifest),
        )


@pytest.mark.parametrize(
    ("mode", "multiplier"),
    [(BudgetMode.BUDGET_MATCHED, Decimal("4")), (BudgetMode.TEAM_SCALED, Decimal("1"))],
)
def test_profile_multiplier_is_fixed(mode: BudgetMode, multiplier: Decimal) -> None:
    manifest = valid_manifest()
    budget = manifest.budget.model_copy(update={"mode": mode, "aggregate_multiplier": multiplier})

    with pytest.raises(ValueError, match="aggregate multiplier"):
        validate_manifest_against_baseline(
            manifest.model_copy(update={"budget": budget}), record_matching_manifest(manifest)
        )


def test_unsupported_benchmark_version_is_rejected() -> None:
    manifest = valid_manifest().model_copy(
        update={"benchmark": valid_manifest().benchmark.model_copy(update={"version": "1.2"})}
    )

    with pytest.raises(ValueError, match="unsupported benchmark/version"):
        validate_manifest_against_baseline(manifest, record_matching_manifest(manifest))


@pytest.mark.parametrize(
    ("path", "alias"),
    [
        ("agent.agent_version", "latest"),
        ("agent.model", "MAIN"),
        ("benchmark.version", "master"),
        ("benchmark.task_revision_or_commit", "HEAD"),
        ("runner.version", "latest"),
        ("baseline.source_version", "main"),
    ],
)
def test_moving_pin_aliases_are_rejected(path: str, alias: str) -> None:
    manifest = valid_manifest()
    section, field = path.split(".")
    current = getattr(manifest, section)
    changed = current.model_copy(update={field: alias})
    changed_manifest = manifest.model_copy(update={section: changed})

    with pytest.raises(ValueError, match="moving alias"):
        validate_manifest_against_baseline(
            changed_manifest, record_matching_manifest(changed_manifest)
        )


def test_binding_must_exactly_match_registry_evidence() -> None:
    manifest = valid_manifest()
    mismatched_binding = manifest.baseline.model_copy(update={"source_sha256": SHA_B})

    with pytest.raises(ValueError, match="baseline binding source SHA"):
        validate_manifest_against_baseline(
            manifest.model_copy(update={"baseline": mismatched_binding}),
            record_matching_manifest(manifest),
        )


def test_grade_c_baseline_is_rejected_with_reasons() -> None:
    manifest = valid_manifest()
    record = record_matching_manifest(manifest).model_copy(
        update={"comparability_grade": ComparabilityGrade.C}
    )

    with pytest.raises(ValueError, match="registry record declares Grade C"):
        validate_manifest_against_baseline(manifest, record)


def test_task_identity_must_have_exact_intersection_or_frozen_proof() -> None:
    manifest = valid_manifest()
    record = record_matching_manifest(manifest).model_copy(
        update={"task_ids": ("other-a", "other-b")}
    )

    with pytest.raises(ValueError, match="Grade C"):
        validate_manifest_against_baseline(manifest, record)


def test_validation_accepts_frozen_task_identity_proof() -> None:
    manifest = valid_manifest()
    record = record_matching_manifest(manifest).model_copy(update={"task_ids": None})

    report = validate_manifest_against_baseline(manifest, record)

    assert report.baseline_match.grade is ComparabilityGrade.B
    assert report.baseline_match.exact_task_intersection == manifest.benchmark.task_ids


def test_build_manifest_binds_registry_evidence_and_writes_canonical_yaml(tmp_path: Path) -> None:
    manifest = valid_manifest()
    record = record_matching_manifest(manifest)
    records_path = write_baseline_jsonl(tmp_path, [record])
    registry_path = sync_snapshot(records_path, tmp_path / "registry")
    draft = ExperimentDraft(
        **{key: value for key, value in manifest.model_dump().items() if key != "baseline"},
        baseline_id=record.baseline_id,
    )
    draft_path = tmp_path / "draft.yaml"
    draft_path.write_text(
        yaml.safe_dump(draft.model_dump(mode="json"), sort_keys=False), encoding="utf-8"
    )
    output_path = tmp_path / "manifest.yaml"

    built, report = build_manifest(draft_path, registry_path, output_path)

    assert built.baseline.source_sha256 == record.source_sha256
    assert report.experiment_id == experiment_id(built)
    assert load_manifest(output_path) == built


def test_failed_build_does_not_replace_existing_output(tmp_path: Path) -> None:
    output_path = tmp_path / "manifest.yaml"
    output_path.write_text("preserve-me\n", encoding="utf-8")
    invalid_draft = tmp_path / "invalid.yaml"
    invalid_draft.write_text("baseline_id: missing\n", encoding="utf-8")

    with pytest.raises(ValueError):
        build_manifest(invalid_draft, tmp_path / "records.jsonl", output_path)

    assert output_path.read_text(encoding="utf-8") == "preserve-me\n"


def test_close_failure_preserves_output_and_cleans_owned_temporary_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    output_path = tmp_path / "manifest.yaml"
    output_path.write_text("preserve-me\n", encoding="utf-8")
    real_close = validation.os.close
    descriptors: list[int] = []

    def fail_first_close(descriptor: int) -> None:
        descriptors.append(descriptor)
        if len(descriptors) == 1:
            raise OSError("injected close failure")
        real_close(descriptor)

    monkeypatch.setattr(validation.os, "close", fail_first_close)
    try:
        with pytest.raises(OSError, match="injected close failure"):
            validation._atomic_write_manifest(output_path, valid_manifest())

        assert output_path.read_text(encoding="utf-8") == "preserve-me\n"
        assert not list(tmp_path.glob(".manifest.yaml.*.tmp"))
    finally:
        if len(descriptors) == 1:
            with suppress(OSError):
                real_close(descriptors[0])
        for temporary_path in tmp_path.glob(".manifest.yaml.*.tmp"):
            temporary_path.unlink()


def test_build_rejects_unknown_baseline_and_malformed_draft_root(tmp_path: Path) -> None:
    malformed = tmp_path / "malformed.yaml"
    malformed.write_text("- not a draft\n", encoding="utf-8")
    output_path = tmp_path / "manifest.yaml"

    with pytest.raises(ValueError, match="draft"):
        build_manifest(malformed, tmp_path / "records.jsonl", output_path)

    manifest = valid_manifest()
    record = record_matching_manifest(manifest)
    registry_path = sync_snapshot(write_baseline_jsonl(tmp_path, [record]), tmp_path / "registry")
    unknown = ExperimentDraft(
        **{key: value for key, value in manifest.model_dump().items() if key != "baseline"},
        baseline_id="missing",
    )
    unknown_path = tmp_path / "unknown.yaml"
    unknown_path.write_text(yaml.safe_dump(unknown.model_dump(mode="json")), encoding="utf-8")

    with pytest.raises(ValueError, match="was not found"):
        build_manifest(unknown_path, registry_path, output_path)


def test_team_scaled_capability_frontier_remains_valid_without_uplift_eligibility() -> None:
    manifest = valid_manifest()
    budget = manifest.budget.model_copy(
        update={"mode": BudgetMode.TEAM_SCALED, "aggregate_multiplier": Decimal("4")}
    )
    team_scaled = manifest.model_copy(update={"budget": budget})
    record = record_matching_manifest(team_scaled).model_copy(
        update={"agent_version": None, "agent_package_sha256": None}
    )

    report = validate_manifest_against_baseline(team_scaled, record)

    assert report.baseline_match.grade is ComparabilityGrade.B
    assert report.baseline_match.usable_for_uplift is False
    assert report.warnings == tuple(sorted(report.warnings))
    assert "team_scaled is capability-frontier only" in report.warnings
