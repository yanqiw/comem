from __future__ import annotations

import json
import operator
from datetime import UTC, datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path

import pytest
import yaml
from pydantic import ValidationError

from coordination_memory_mcp import cli as root_cli
from coordination_memory_mcp.eval.manifest import canonical_json_bytes, experiment_id
from coordination_memory_mcp.eval.models import (
    BaselineDataKind,
    BaselineRecord,
    BudgetBasis,
    BudgetConfig,
    BudgetMode,
    CoordinationMetrics,
    ExperimentDraft,
    ExperimentManifest,
    LimitKind,
    NetworkPolicy,
    ResourcePolicy,
    TrialResult,
    TrialStatus,
)

from .factories import SHA_A, SHA_B, valid_baseline_record, valid_manifest


def _task_level_baseline() -> BaselineRecord:
    payload = valid_baseline_record().model_dump()
    payload.update(
        {
            "data_kind": BaselineDataKind.TASK_LEVEL,
            "task_scores": {"task-a": 1.0, "task-b": 0.0},
        }
    )
    return BaselineRecord.model_validate(payload)


def _coordination_metrics() -> CoordinationMetrics:
    return CoordinationMetrics(
        schema_version=1,
        available_worker_slots=3,
        activated_worker_slots=2,
        handoffs_total=2,
        accepted_handoffs=1,
        worker_commits_total=2,
        worker_commits_in_final=1,
        tagged_coordination_tokens=10,
        all_agent_tokens=100,
        integrator_wait_seconds=2.0,
        team_wall_seconds=10.0,
        needs_fix_decisions=1,
        reviewed_handoffs=2,
        critical_path_seconds=8.0,
        agent_compute_seconds=16.0,
        claim_latency_seconds=(1.0, 2.0),
        assignment_count=2,
        heartbeat_gap_count=0,
        stale_lease_count=0,
        merge_conflict_count=0,
        overlapping_worker_paths=(),
        rejection_reasons=(),
        used_worker_evidence=True,
    )


def _completed_trial(*, artifact_root: str | None = None) -> TrialResult:
    return TrialResult(
        schema_version=1,
        experiment_id=SHA_A,
        trial_id=SHA_B,
        benchmark="deepswe",
        task_id="task-a",
        agent="codex",
        profile="budget_matched",
        trial_index=1,
        attempt_no=1,
        status=TrialStatus.COMPLETED,
        official_reward=1.0,
        official_reward_fields={"resolved": 1.0},
        failure_category=None,
        started_at=datetime(2026, 7, 19, 8, tzinfo=timezone(timedelta(hours=8))),
        completed_at=datetime(2026, 7, 19, 1, tzinfo=UTC),
        token_usage=None,
        api_cost_usd=None,
        team_wall_seconds=None,
        agent_compute_seconds=None,
        critical_path_seconds=None,
        coordination=_coordination_metrics(),
        artifact_root=artifact_root,
        artifact_sha256=None,
        verifier_output_sha256=None,
    )


def _schema_allows_object(field_schema: dict[str, object]) -> bool:
    branches = field_schema.get("anyOf", [field_schema])
    assert isinstance(branches, list)
    return any(isinstance(branch, dict) and branch.get("type") == "object" for branch in branches)


def test_result_mappings_are_deeply_immutable_and_serialize_as_objects() -> None:
    baseline = _task_level_baseline()
    trial = _completed_trial()

    assert baseline.task_scores == {"task-a": 1.0, "task-b": 0.0}
    assert trial.official_reward_fields == {"resolved": 1.0}
    with pytest.raises(TypeError):
        operator.setitem(baseline.task_scores, "task-a", 0.0)
    with pytest.raises(TypeError):
        operator.setitem(trial.official_reward_fields, "resolved", 0.0)

    assert json.loads(baseline.model_dump_json())["task_scores"] == {
        "task-a": 1.0,
        "task-b": 0.0,
    }
    assert json.loads(trial.model_dump_json())["official_reward_fields"] == {
        "resolved": 1.0
    }
    baseline_schema = BaselineRecord.model_json_schema()["properties"]["task_scores"]
    trial_schema = TrialResult.model_json_schema()["properties"]["official_reward_fields"]
    assert _schema_allows_object(baseline_schema)
    assert _schema_allows_object(trial_schema)


def test_official_reward_fields_reject_normalized_key_collisions() -> None:
    payload = _completed_trial().model_dump()
    payload["official_reward_fields"] = {"resolved": 1.0, " resolved": 0.0}

    with pytest.raises(ValidationError, match="unique after normalization"):
        TrialResult.model_validate(payload)


def test_equal_manifest_values_have_equal_canonical_bytes_and_ids() -> None:
    base_payload = valid_manifest().model_dump()
    base_payload["budget"] = {
        "mode": BudgetMode.BUDGET_MATCHED,
        "basis": BudgetBasis.CONFIGURED_HARD_LIMIT,
        "limit_kind": LimitKind.COST_USD,
        "limit_value": Decimal("10"),
        "aggregate_multiplier": Decimal("1"),
    }
    equivalent_payload = dict(base_payload)
    equivalent_payload["created_at"] = datetime(
        2026, 7, 19, 8, tzinfo=timezone(timedelta(hours=8))
    )
    equivalent_payload["baseline"] = {
        **base_payload["baseline"],
        "retrieved_at": datetime(2026, 7, 19, 8, tzinfo=timezone(timedelta(hours=8))),
    }
    equivalent_payload["budget"] = {
        **base_payload["budget"],
        "limit_value": Decimal("10.0"),
        "aggregate_multiplier": Decimal("1.0"),
    }

    first = ExperimentManifest.model_validate(base_payload)
    second = ExperimentManifest.model_validate(equivalent_payload)

    assert first == second
    assert canonical_json_bytes(first) == canonical_json_bytes(second)
    assert experiment_id(first) == experiment_id(second)
    assert first.created_at.tzinfo is UTC
    assert first.baseline.retrieved_at.tzinfo is UTC
    assert first.budget.limit_value == Decimal("10")
    assert second.budget.aggregate_multiplier == Decimal("1")


@pytest.mark.parametrize(
    "model",
    [
        _task_level_baseline(),
        _coordination_metrics(),
        valid_manifest(),
        _completed_trial(artifact_root="artifacts/trial-a"),
    ],
)
def test_all_exported_models_round_trip_through_json(model: object) -> None:
    model_type = type(model)
    serialized = json.loads(model.model_dump_json())  # type: ignore[attr-defined]
    assert model_type.model_validate(serialized) == model  # type: ignore[attr-defined]


def test_decimal_wire_format_and_schema_are_string_only() -> None:
    budget = BudgetConfig(
        mode=BudgetMode.BUDGET_MATCHED,
        basis=BudgetBasis.CONFIGURED_HARD_LIMIT,
        limit_kind=LimitKind.COST_USD,
        limit_value=Decimal("10.00"),
        aggregate_multiplier=Decimal("1.0"),
    )

    assert budget.model_dump(mode="json") == {
        "mode": "budget_matched",
        "basis": "configured_hard_limit",
        "limit_kind": "cost_usd",
        "limit_value": "10",
        "aggregate_multiplier": "1",
    }
    properties = BudgetConfig.model_json_schema()["properties"]
    assert properties["aggregate_multiplier"]["type"] == "string"
    assert {branch["type"] for branch in properties["limit_value"]["anyOf"]} == {
        "string",
        "null",
    }
    with pytest.raises(ValidationError):
        BudgetConfig.model_validate(
            {
                "mode": "budget_matched",
                "basis": "configured_hard_limit",
                "limit_kind": "cost_usd",
                "limit_value": 10,
                "aggregate_multiplier": 1,
            }
        )
    with pytest.raises(ValidationError, match="canonical decimal string"):
        BudgetConfig.model_validate(
            {
                "mode": "budget_matched",
                "basis": "configured_hard_limit",
                "limit_kind": "cost_usd",
                "limit_value": "10.0",
                "aggregate_multiplier": "1",
            }
        )
    with pytest.raises(ValidationError, match="valid decimal string"):
        BudgetConfig.model_validate(
            {
                "mode": "budget_matched",
                "basis": "configured_hard_limit",
                "limit_kind": "cost_usd",
                "limit_value": "not-a-decimal",
                "aggregate_multiplier": "1",
            }
        )


def test_cli_reports_malformed_decimal_without_traceback(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    manifest = valid_manifest()
    draft = ExperimentDraft(
        **{key: value for key, value in manifest.model_dump().items() if key != "baseline"},
        baseline_id=manifest.baseline.baseline_id,
    )
    payload = draft.model_dump(mode="json")
    payload["budget"]["aggregate_multiplier"] = "not-a-decimal"
    draft_path = tmp_path / "draft.yaml"
    draft_path.write_text(yaml.safe_dump(payload), encoding="utf-8")

    with pytest.raises(SystemExit) as exc:
        root_cli.main(
            [
                "eval",
                "manifest",
                "build",
                "--draft",
                str(draft_path),
                "--registry",
                str(tmp_path / "records.jsonl"),
                "--output",
                str(tmp_path / "manifest.yaml"),
            ]
        )

    assert exc.value.code == 2
    error = capsys.readouterr().err
    assert "valid decimal string" in error
    assert "Traceback" not in error


def test_network_policy_is_canonical_and_fail_closed() -> None:
    common = {
        "wall_time_seconds": 60,
        "cpu_cores": 1,
        "memory_mb": 512,
    }
    policy = ResourcePolicy(
        **common,
        network_policy=NetworkPolicy.ALLOWLIST,
        network_allowlist=("API.OpenAI.COM", "example.COM"),
    )
    assert policy.network_allowlist == ("api.openai.com", "example.com")

    with pytest.raises(ValidationError, match="denied network policy"):
        ResourcePolicy(
            **common,
            network_policy=NetworkPolicy.DENIED,
            network_allowlist=("api.openai.com",),
        )
    with pytest.raises(ValidationError, match="unique after case-insensitive normalization"):
        ResourcePolicy(
            **common,
            network_policy=NetworkPolicy.ALLOWLIST,
            network_allowlist=("API.OpenAI.COM", "api.openai.com"),
        )


@pytest.mark.parametrize(
    "artifact_root",
    [".", r"artifacts\trial-a", "C:/artifacts/trial-a", "C:artifacts/trial-a"],
)
def test_artifact_root_rejects_non_posix_or_ambiguous_paths(artifact_root: str) -> None:
    with pytest.raises(ValidationError, match="artifact_root"):
        _completed_trial(artifact_root=artifact_root)


def test_artifact_root_returns_canonical_relative_posix_form() -> None:
    trial = _completed_trial(artifact_root="artifacts//./trial-a")
    assert trial.artifact_root == "artifacts/trial-a"
