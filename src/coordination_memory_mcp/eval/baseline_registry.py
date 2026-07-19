"""Offline immutable baseline snapshots and conservative comparability grading."""

from __future__ import annotations

import hashlib
import json
import os
import tempfile
import uuid
from collections.abc import Sequence
from contextlib import suppress
from dataclasses import dataclass
from pathlib import Path
from typing import TypeVar

from pydantic import ValidationError

from coordination_memory_mcp.eval.manifest import content_sha256
from coordination_memory_mcp.eval.models import (
    BaselineDataKind,
    BaselineMatch,
    BaselineRecord,
    BaselineSnapshot,
    BudgetMode,
    ComparabilityGrade,
    ComparisonKind,
    ExperimentManifest,
)

GRADE_A_CONCLUSION = "external benchmark uplift"
GRADE_B_CONCLUSION = "directional uplift relative to a published baseline"
GRADE_C_CONCLUSION = "industry context only"
TEAM_SCALED_CONCLUSION = "capability frontier comparison; no same-budget uplift claim"

GRADE_RANK = {
    ComparabilityGrade.C: 0,
    ComparabilityGrade.B: 1,
    ComparabilityGrade.A: 2,
}

T = TypeVar("T")


@dataclass(frozen=True)
class _SyncClaim:
    """An exclusively owned, per-version synchronization claim."""

    path: Path
    owner_path: Path
    token: str


def _cap_grade(computed: ComparabilityGrade, declared: ComparabilityGrade) -> ComparabilityGrade:
    """Ensure source-declared uncertainty can only lower the assessment grade."""
    return min((computed, declared), key=GRADE_RANK.__getitem__)


def _lower_grade(current: ComparabilityGrade, cap: ComparabilityGrade) -> ComparabilityGrade:
    return min((current, cap), key=GRADE_RANK.__getitem__)


def _sha256(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def _parse_jsonl(data: bytes, source_path: Path) -> list[BaselineRecord]:
    """Parse a complete UTF-8 JSONL source before any registry write occurs."""
    if not data:
        raise ValueError("baseline input must contain at least one record")
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise ValueError(f"baseline input {source_path} is not valid UTF-8") from exc

    records: list[BaselineRecord] = []
    baseline_ids: set[str] = set()
    for line_number, line in enumerate(text.splitlines(), start=1):
        if not line.strip():
            raise ValueError(f"baseline input {source_path} has an empty line at {line_number}")
        try:
            payload = json.loads(line)
        except json.JSONDecodeError as exc:
            raise ValueError(
                f"baseline input {source_path} has invalid JSON on line {line_number}"
            ) from exc
        if not isinstance(payload, dict):
            raise ValueError(
                f"baseline input {source_path} line {line_number} must be a JSON object"
            )
        try:
            record = BaselineRecord.model_validate(payload)
        except ValidationError as exc:
            raise ValueError(
                f"baseline input {source_path} has invalid record on line {line_number}: {exc}"
            ) from exc
        if record.baseline_id in baseline_ids:
            raise ValueError(f"duplicate baseline_id {record.baseline_id!r}")
        baseline_ids.add(record.baseline_id)
        records.append(record)
    if not records:
        raise ValueError("baseline input must contain at least one record")
    return records


def _render_records(records: Sequence[BaselineRecord]) -> bytes:
    """Return deterministic JSONL bytes, including exactly one trailing newline."""
    lines = [
        json.dumps(
            record.model_dump(mode="json", by_alias=True, exclude_none=False),
            sort_keys=True,
            separators=(",", ":"),
            ensure_ascii=False,
            allow_nan=False,
        )
        for record in sorted(records, key=lambda item: item.baseline_id)
    ]
    return ("\n".join(lines) + "\n").encode("utf-8")


def _render_snapshot(snapshot: BaselineSnapshot) -> bytes:
    return (
        json.dumps(
            snapshot.model_dump(mode="json", by_alias=True, exclude_none=False),
            sort_keys=True,
            separators=(",", ":"),
            ensure_ascii=False,
            allow_nan=False,
        )
        + "\n"
    ).encode("utf-8")


def _read_snapshot(metadata_path: Path) -> BaselineSnapshot:
    try:
        raw = json.loads(metadata_path.read_text(encoding="utf-8"))
        if not isinstance(raw, dict):
            raise ValueError("snapshot metadata must be a JSON object")
        return BaselineSnapshot.model_validate(raw)
    except (OSError, UnicodeError, json.JSONDecodeError, ValidationError, ValueError) as exc:
        raise ValueError(f"invalid baseline snapshot metadata {metadata_path}: {exc}") from exc


def _validate_source_version(source_version: str) -> None:
    path = Path(source_version)
    if path.name != source_version or source_version in {".", ".."}:
        raise ValueError("source_version must be a simple directory name")
    if source_version.strip().lower() == "latest":
        raise ValueError("moving baseline version 'latest' is forbidden")


def _acquire_sync_claim(registry_root: Path, source_version: str) -> _SyncClaim:
    """Atomically reserve a version so cooperating writers cannot race its creation."""
    registry_root.mkdir(parents=True, exist_ok=True)
    claim_path = registry_root / f".{source_version}.sync-lock"
    try:
        claim_path.mkdir()
    except FileExistsError as exc:
        raise ValueError(
            f"baseline snapshot {source_version} synchronization is already in progress"
        ) from exc

    token = uuid.uuid4().hex
    owner_path = claim_path / "owner"
    try:
        owner_path.write_text(token, encoding="utf-8")
    except OSError as exc:
        with suppress(OSError):
            claim_path.rmdir()
        raise ValueError(
            f"cannot establish synchronization claim for baseline snapshot {source_version}: {exc}"
        ) from exc
    return _SyncClaim(path=claim_path, owner_path=owner_path, token=token)


def _release_sync_claim(claim: _SyncClaim) -> None:
    """Remove a claim only after confirming this process still owns it."""
    try:
        if claim.owner_path.read_text(encoding="utf-8") != claim.token:
            return
        claim.owner_path.unlink()
        claim.path.rmdir()
    except OSError:
        # A stale claim is safer than deleting another writer's claim.
        return


def _write_or_verify_snapshot(
    *,
    version_dir: Path,
    records_path: Path,
    metadata_path: Path,
    rendered_records: bytes,
    snapshot: BaselineSnapshot,
) -> None:
    """Atomically create a snapshot once, or validate its immutable contents."""
    if version_dir.exists():
        if not version_dir.is_dir() or not records_path.is_file() or not metadata_path.is_file():
            raise ValueError(f"partial immutable snapshot {snapshot.source_version} already exists")
        try:
            stored_records = records_path.read_bytes()
            stored_snapshot = _read_snapshot(metadata_path)
        except OSError as exc:
            raise ValueError(
                f"cannot read immutable snapshot {snapshot.source_version}: {exc}"
            ) from exc
        if (
            stored_records != rendered_records
            or stored_snapshot.records_sha256 != _sha256(rendered_records)
            or stored_snapshot.record_count != snapshot.record_count
            or stored_snapshot.source_version != snapshot.source_version
            or stored_snapshot.retrieved_at != snapshot.retrieved_at
        ):
            raise ValueError(
                "immutable snapshot "
                f"{snapshot.source_version} already exists with different content"
            )
        return

    registry_root = version_dir.parent
    registry_root.mkdir(parents=True, exist_ok=True)
    temporary_dir = Path(tempfile.mkdtemp(prefix=".snapshot-", dir=registry_root))
    try:
        temporary_records = temporary_dir / "records.jsonl"
        temporary_metadata = temporary_dir / "snapshot.json"
        temporary_records.write_bytes(rendered_records)
        temporary_metadata.write_bytes(_render_snapshot(snapshot))
        try:
            os.replace(temporary_dir, version_dir)
        except OSError as exc:
            raise ValueError(
                f"cannot create immutable snapshot {snapshot.source_version}: {exc}"
            ) from exc
    finally:
        if temporary_dir.exists():
            for child in temporary_dir.iterdir():
                child.unlink()
            temporary_dir.rmdir()


def sync_snapshot(input_path: str | Path, registry_root: str | Path) -> Path:
    """Validate and atomically import an immutable, user-supplied JSONL snapshot."""
    source_path = Path(input_path)
    try:
        input_bytes = source_path.read_bytes()
    except OSError as exc:
        raise ValueError(f"cannot read baseline input {source_path}: {exc}") from exc
    records = _parse_jsonl(input_bytes, source_path)
    versions = {record.source_version for record in records}
    if len(versions) != 1:
        raise ValueError("baseline snapshot must contain exactly one source_version")
    source_version = next(iter(versions))
    _validate_source_version(source_version)
    rendered_records = _render_records(records)
    snapshot = BaselineSnapshot(
        source_version=source_version,
        retrieved_at=max(record.retrieved_at for record in records),
        input_sha256=_sha256(input_bytes),
        records_sha256=_sha256(rendered_records),
        record_count=len(records),
    )
    version_dir = Path(registry_root) / source_version
    records_path = version_dir / "records.jsonl"
    claim = _acquire_sync_claim(Path(registry_root), source_version)
    try:
        _write_or_verify_snapshot(
            version_dir=version_dir,
            records_path=records_path,
            metadata_path=version_dir / "snapshot.json",
            rendered_records=rendered_records,
            snapshot=snapshot,
        )
    finally:
        _release_sync_claim(claim)
    return records_path


def load_registry(records_path: str | Path) -> list[BaselineRecord]:
    """Load only a complete, canonical record file validated against its snapshot."""
    path = Path(records_path)
    if path.name != "records.jsonl":
        raise ValueError("registry records path must be named records.jsonl")
    metadata_path = path.parent / "snapshot.json"
    if not path.is_file() or not metadata_path.is_file():
        raise ValueError("baseline registry requires both records.jsonl and snapshot.json")
    snapshot = _read_snapshot(metadata_path)
    _validate_source_version(snapshot.source_version)
    if path.parent.name != snapshot.source_version:
        raise ValueError("baseline snapshot source_version does not match its directory")
    try:
        stored_records = path.read_bytes()
    except OSError as exc:
        raise ValueError(f"cannot read baseline registry {path}: {exc}") from exc
    records = _parse_jsonl(stored_records, path)
    rendered_records = _render_records(records)
    if snapshot.records_sha256 != _sha256(stored_records):
        raise ValueError("baseline registry records hash does not match snapshot")
    if stored_records != rendered_records:
        raise ValueError("baseline registry records are not canonical")
    if snapshot.record_count != len(records):
        raise ValueError("baseline registry record count does not match snapshot")
    if {record.source_version for record in records} != {snapshot.source_version}:
        raise ValueError("baseline registry records do not match snapshot source_version")
    return records


def find_baseline(records: Sequence[BaselineRecord], baseline_id: str) -> BaselineRecord:
    """Find one baseline by immutable identifier."""
    for record in records:
        if record.baseline_id == baseline_id:
            return record
    raise ValueError(f"baseline {baseline_id!r} was not found")


def assess_baseline(record: BaselineRecord, manifest: ExperimentManifest) -> BaselineMatch:
    """Fail closed when a public baseline lacks proof of a fair comparison."""
    grade = ComparabilityGrade.A
    reasons: list[str] = []

    def mismatch(condition: bool, reason: str) -> None:
        nonlocal grade
        if condition:
            grade = _lower_grade(grade, ComparabilityGrade.C)
            reasons.append(reason)

    def minor_detail(
        value: T | None,
        expected: T,
        missing_reason: str,
        mismatch_reason: str,
    ) -> None:
        nonlocal grade
        if value is None and expected is None:
            return
        if value is None:
            grade = _lower_grade(grade, ComparabilityGrade.B)
            reasons.append(missing_reason)
        elif value != expected:
            grade = _lower_grade(grade, ComparabilityGrade.C)
            reasons.append(mismatch_reason)

    mismatch(record.agent != manifest.agent.product, "agent product mismatch")
    mismatch(record.model != manifest.agent.model, "model mismatch")
    mismatch(record.effort != manifest.agent.effort, "effort mismatch")
    mismatch(record.benchmark != manifest.benchmark.name, "benchmark mismatch")
    mismatch(record.benchmark_version != manifest.benchmark.version, "benchmark version mismatch")
    mismatch(record.task_count != manifest.benchmark.task_count, "task count mismatch")

    if record.task_ids is not None:
        mismatch(record.task_ids != manifest.benchmark.task_ids, "task IDs mismatch")
        exact_task_intersection = (
            manifest.benchmark.task_ids if record.task_ids == manifest.benchmark.task_ids else ()
        )
    else:
        matching_manifest = record.task_manifest_sha256 == manifest.benchmark.task_manifest_sha256
        matching_revision = (
            record.task_revision_or_commit == manifest.benchmark.task_revision_or_commit
        )
        if matching_manifest or matching_revision:
            grade = _lower_grade(grade, ComparabilityGrade.B)
            reasons.append("task IDs are not published; frozen task set is proven by metadata")
            exact_task_intersection = manifest.benchmark.task_ids
        else:
            grade = _lower_grade(grade, ComparabilityGrade.C)
            reasons.append("task identity is not proven")
            exact_task_intersection = ()

    minor_detail(
        record.agent_version,
        manifest.agent.agent_version,
        "agent version is not published",
        "agent version mismatch",
    )
    minor_detail(
        record.agent_package_sha256,
        manifest.agent.package_sha256,
        "agent package checksum is not published",
        "agent package checksum mismatch",
    )
    minor_detail(record.runner, manifest.runner.name, "runner is not published", "runner mismatch")
    minor_detail(
        record.runner_version,
        manifest.runner.version,
        "runner version is not published",
        "runner version mismatch",
    )
    minor_detail(
        record.environment_digest,
        manifest.runner.image_digest,
        "environment digest is not published",
        "environment digest mismatch",
    )
    minor_detail(
        record.verifier_digest,
        manifest.runner.verifier_digest,
        "verifier digest is not published",
        "verifier digest mismatch",
    )
    minor_detail(
        record.resource_policy_sha256,
        content_sha256(manifest.resource_policy),
        "resource policy fingerprint is not published",
        "resource policy fingerprint mismatch",
    )

    if manifest.budget.mode is BudgetMode.BUDGET_MATCHED:
        minor_detail(
            record.budget_basis,
            manifest.budget.basis,
            "budget basis is not published",
            "budget basis mismatch",
        )
        minor_detail(
            record.limit_kind,
            manifest.budget.limit_kind,
            "budget limit kind is not published",
            "budget limit kind mismatch",
        )
        minor_detail(
            record.limit_value,
            manifest.budget.limit_value,
            "budget limit value is not published",
            "budget limit value mismatch",
        )

    grade = _cap_grade(grade, record.comparability_grade)
    if record.comparability_grade is ComparabilityGrade.C:
        reasons.append("registry record declares Grade C")
    team_scaled = manifest.budget.mode is BudgetMode.TEAM_SCALED
    usable_for_uplift = grade is not ComparabilityGrade.C and not team_scaled
    if team_scaled:
        permitted_conclusion = TEAM_SCALED_CONCLUSION
    elif grade is ComparabilityGrade.A:
        permitted_conclusion = GRADE_A_CONCLUSION
    elif grade is ComparabilityGrade.B:
        permitted_conclusion = GRADE_B_CONCLUSION
    else:
        permitted_conclusion = GRADE_C_CONCLUSION
    comparison_kind = (
        ComparisonKind.PAIRED_TASK_LEVEL
        if record.data_kind is BaselineDataKind.TASK_LEVEL
        else ComparisonKind.AGGREGATE_EXTERNAL
    )
    return BaselineMatch(
        baseline_id=record.baseline_id,
        grade=grade,
        usable_for_uplift=usable_for_uplift,
        comparison_kind=comparison_kind,
        exact_task_intersection=exact_task_intersection,
        reasons=tuple(sorted(set(reasons))),
        permitted_conclusion=permitted_conclusion,
    )
