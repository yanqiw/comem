"""Fail-closed policy validation and atomic manifest construction."""

from __future__ import annotations

import os
import re
import tempfile
from contextlib import suppress
from decimal import Decimal
from pathlib import Path
from types import MappingProxyType

import yaml
from pydantic import ValidationError

from coordination_memory_mcp.eval.baseline_registry import (
    assess_baseline,
    find_baseline,
    load_registry,
)
from coordination_memory_mcp.eval.manifest import experiment_id, write_manifest
from coordination_memory_mcp.eval.models import (
    BaselineDataKind,
    BaselineRecord,
    BenchmarkName,
    BudgetBasis,
    BudgetMode,
    ComparabilityGrade,
    ComparisonKind,
    ExperimentDraft,
    ExperimentManifest,
    RunnerName,
    ValidationReport,
    WorkspaceMode,
)

SUPPORTED_BENCHMARKS = MappingProxyType(
    {
        (BenchmarkName.DEEPSWE, "1.1"): (RunnerName.PIER, WorkspaceMode.GIT_WORKTREE),
        (BenchmarkName.TERMINAL_BENCH, "2.1"): (
            RunnerName.HARBOR,
            WorkspaceMode.SHARED_INTEGRATOR,
        ),
    }
)

_MOVING_ALIASES = frozenset({"latest", "main", "master", "head"})
_PIER_VERSION = re.compile(r"^(\d+)\.(\d+)\.(\d+)(?:\+[0-9A-Za-z.-]+)?$")


def _reject_moving_alias(field_name: str, value: str) -> None:
    if value.strip().casefold() in _MOVING_ALIASES:
        raise ValueError(f"{field_name} must not use moving alias {value!r}")


def _validate_pins(manifest: ExperimentManifest) -> None:
    for field_name, value in (
        ("agent version", manifest.agent.agent_version),
        ("model", manifest.agent.model),
        ("benchmark version", manifest.benchmark.version),
        ("benchmark task revision", manifest.benchmark.task_revision_or_commit),
        ("runner version", manifest.runner.version),
        ("baseline source version", manifest.baseline.source_version),
    ):
        _reject_moving_alias(field_name, value)


def _validate_runner_and_workspace(manifest: ExperimentManifest) -> None:
    key = (manifest.benchmark.name, manifest.benchmark.version)
    supported = SUPPORTED_BENCHMARKS.get(key)
    if supported is None:
        raise ValueError(
            "unsupported benchmark/version "
            f"{manifest.benchmark.name.value} {manifest.benchmark.version}"
        )
    required_runner, required_workspace = supported
    benchmark_label = (
        "DeepSWE v1.1"
        if manifest.benchmark.name is BenchmarkName.DEEPSWE
        else "Terminal-Bench 2.1"
    )
    if manifest.runner.name is not required_runner:
        raise ValueError(f"{benchmark_label} requires {required_runner.value.title()}")
    if manifest.treatment.workspace_mode is not required_workspace:
        raise ValueError(f"{benchmark_label} requires {required_workspace.value}")
    if manifest.benchmark.name is BenchmarkName.DEEPSWE:
        match = _PIER_VERSION.fullmatch(manifest.runner.version)
        if match is None or tuple(int(part) for part in match.groups()[:3]) < (0, 3, 0):
            raise ValueError("DeepSWE requires Pier >= 0.3.0")


def _validate_treatment_and_budget(manifest: ExperimentManifest) -> None:
    if manifest.cohort.value in {"formal", "pilot"} and manifest.treatment.worker_slots != 3:
        raise ValueError(f"{manifest.cohort.value} treatment requires three worker slots")
    expected_multiplier = (
        Decimal("1")
        if manifest.budget.mode is BudgetMode.BUDGET_MATCHED
        else Decimal("4")
    )
    if manifest.budget.aggregate_multiplier != expected_multiplier:
        raise ValueError(
            f"{manifest.budget.mode.value} aggregate multiplier must equal {expected_multiplier}"
        )


def _expected_comparison_kind(record: BaselineRecord) -> ComparisonKind:
    return (
        ComparisonKind.PAIRED_TASK_LEVEL
        if record.data_kind is BaselineDataKind.TASK_LEVEL
        else ComparisonKind.AGGREGATE_EXTERNAL
    )


def _validate_binding(manifest: ExperimentManifest, baseline: BaselineRecord) -> None:
    binding = manifest.baseline
    if binding.baseline_id != baseline.baseline_id:
        raise ValueError("baseline binding ID does not match registry record")
    if binding.source_version != baseline.source_version:
        raise ValueError("baseline binding source version does not match registry record")
    if binding.retrieved_at != baseline.retrieved_at:
        raise ValueError("baseline binding retrieval timestamp does not match registry record")
    if binding.source_sha256 != baseline.source_sha256:
        raise ValueError("baseline binding source SHA does not match registry record")
    if binding.comparison_kind is not _expected_comparison_kind(baseline):
        raise ValueError("baseline binding comparison kind does not match registry record")


def _warnings(manifest: ExperimentManifest, grade: ComparabilityGrade) -> tuple[str, ...]:
    warnings: list[str] = []
    if grade is ComparabilityGrade.B:
        warnings.append("baseline comparability is Grade B")
    if manifest.baseline.comparison_kind is ComparisonKind.AGGREGATE_EXTERNAL:
        warnings.append("baseline comparison is aggregate-only")
    if manifest.budget.basis is BudgetBasis.OBSERVED_EX_POST:
        warnings.append("budget is observed-ex-post")
    if manifest.budget.mode is BudgetMode.TEAM_SCALED:
        warnings.append("team_scaled is capability-frontier only")
    return tuple(sorted(set(warnings)))


def validate_manifest_against_baseline(
    manifest: ExperimentManifest, baseline: BaselineRecord
) -> ValidationReport:
    """Validate all cross-object policies before a manifest is persisted."""
    _validate_pins(manifest)
    _validate_runner_and_workspace(manifest)
    _validate_treatment_and_budget(manifest)
    _validate_binding(manifest, baseline)

    baseline_match = assess_baseline(baseline, manifest)
    if baseline_match.grade is ComparabilityGrade.C:
        reasons = "; ".join(baseline_match.reasons)
        raise ValueError(f"baseline assessed Grade C: {reasons}")
    if baseline_match.exact_task_intersection != manifest.benchmark.task_ids:
        raise ValueError("baseline task identity lacks an exact task intersection or frozen proof")

    return ValidationReport(
        experiment_id=experiment_id(manifest),
        baseline_match=baseline_match,
        task_count=manifest.benchmark.task_count,
        warnings=_warnings(manifest, baseline_match.grade),
    )


def _load_draft(path: str | Path) -> ExperimentDraft:
    draft_path = Path(path)
    try:
        raw = yaml.safe_load(draft_path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, yaml.YAMLError) as exc:
        raise ValueError(f"cannot load draft {draft_path}: {exc}") from exc
    if not isinstance(raw, dict):
        raise ValueError(f"draft {draft_path} must contain a YAML object")
    try:
        return ExperimentDraft.model_validate(raw)
    except ValidationError as exc:
        raise ValueError(f"invalid draft {draft_path}: {exc}") from exc


def _atomic_write_manifest(output_path: str | Path, manifest: ExperimentManifest) -> None:
    destination = Path(output_path)
    temporary_path: Path | None = None
    try:
        destination.parent.mkdir(parents=True, exist_ok=True)
        descriptor, name = tempfile.mkstemp(
            prefix=f".{destination.name}.", suffix=".tmp", dir=destination.parent
        )
        temporary_path = Path(name)
        try:
            os.close(descriptor)
        except OSError:
            with suppress(OSError):
                os.close(descriptor)
            raise
        write_manifest(temporary_path, manifest)
        os.replace(temporary_path, destination)
        temporary_path = None
    finally:
        if temporary_path is not None:
            with suppress(FileNotFoundError):
                temporary_path.unlink()


def build_manifest(
    draft_path: str | Path,
    records_path: str | Path,
    output_path: str | Path,
) -> tuple[ExperimentManifest, ValidationReport]:
    """Bind a draft to immutable evidence, validate it, then write it atomically."""
    draft = _load_draft(draft_path)
    baseline = find_baseline(load_registry(records_path), draft.baseline_id)
    binding = {
        "baseline_id": baseline.baseline_id,
        "source_version": baseline.source_version,
        "retrieved_at": baseline.retrieved_at,
        "source_sha256": baseline.source_sha256,
        "comparison_kind": _expected_comparison_kind(baseline),
    }
    payload = draft.model_dump(exclude={"baseline_id"})
    manifest = ExperimentManifest.model_validate({**payload, "baseline": binding})
    report = validate_manifest_against_baseline(manifest, baseline)
    _atomic_write_manifest(output_path, manifest)
    return manifest, report
