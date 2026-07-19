from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal

import pytest
from pydantic import ValidationError

from coordination_memory_mcp.eval.models import (
    AgentConfig,
    AgentProduct,
    BaselineBinding,
    BaselineDataKind,
    BaselineMatch,
    BaselineRecord,
    BenchmarkName,
    BenchmarkRef,
    BudgetBasis,
    BudgetConfig,
    BudgetMode,
    CohortKind,
    ComparabilityGrade,
    ComparisonKind,
    CoordinationMetrics,
    ExperimentManifest,
    FailureCategory,
    LimitKind,
    NetworkPolicy,
    ResourcePolicy,
    RunnerConfig,
    RunnerName,
    TokenUsage,
    TreatmentConfig,
    TrialResult,
    TrialStatus,
    WorkspaceMode,
)

SHA_A = "a" * 64
SHA_B = "b" * 64
SHA_C = "c" * 64


def valid_manifest() -> ExperimentManifest:
    return ExperimentManifest(
        schema_version=1,
        cohort=CohortKind.FORMAL,
        created_at=datetime(2026, 7, 19, tzinfo=UTC),
        baseline=BaselineBinding(
            baseline_id="aa-v1.1-codex-deepswe",
            source_version="1.1",
            retrieved_at=datetime(2026, 7, 19, tzinfo=UTC),
            source_sha256=SHA_A,
            comparison_kind=ComparisonKind.AGGREGATE_EXTERNAL,
        ),
        agent=AgentConfig(
            product=AgentProduct.CODEX,
            agent_version="0.42.0",
            package_sha256=SHA_A,
            model="gpt-5.3-codex",
            effort="high",
            provider="openai",
        ),
        benchmark=BenchmarkRef(
            name=BenchmarkName.DEEPSWE,
            version="1.1",
            task_ids=("task-b", "task-a"),
            task_count=2,
            task_revision_or_commit="deepswe-v1.1",
            task_manifest_sha256=SHA_B,
        ),
        runner=RunnerConfig(
            name=RunnerName.PIER,
            version="0.3.0",
            image_digest=SHA_B,
            verifier_digest=SHA_C,
        ),
        resource_policy=ResourcePolicy(
            wall_time_seconds=7200,
            cpu_cores=4,
            memory_mb=16384,
            network_policy=NetworkPolicy.ALLOWLIST,
            network_allowlist=("api.openai.com",),
        ),
        budget=BudgetConfig(
            mode=BudgetMode.BUDGET_MATCHED,
            basis=BudgetBasis.OBSERVED_EX_POST,
            limit_kind=LimitKind.NONE,
            limit_value=None,
            aggregate_multiplier=Decimal("1"),
        ),
        treatment=TreatmentConfig(
            topology_name="one_integrator_three_workers",
            integrator_count=1,
            worker_slots=3,
            workspace_mode=WorkspaceMode.GIT_WORKTREE,
            heartbeat_seconds=60,
            lease_ttl_seconds=180,
            lease_grace_seconds=60,
            shutdown_grace_seconds=30,
            max_infrastructure_restarts=1,
            comem_commit_sha=SHA_A,
            prompt_sha256=SHA_C,
        ),
        trials_per_task=3,
        trial_count=6,
        pricing_snapshot_sha256=SHA_C,
    )


def test_manifest_is_frozen_strict_and_canonicalizes_sets() -> None:
    manifest = valid_manifest()
    assert manifest.benchmark.task_ids == ("task-a", "task-b")
    assert manifest.resource_policy.network_allowlist == ("api.openai.com",)
    with pytest.raises(ValidationError, match="frozen"):
        manifest.trial_count = 9
    with pytest.raises(ValidationError, match="extra_forbidden"):
        ExperimentManifest.model_validate(
            {**manifest.model_dump(), "unregistered_setting": True}
        )


def test_models_reject_numeric_strings() -> None:
    benchmark = valid_manifest().benchmark
    with pytest.raises(ValidationError):
        BenchmarkRef.model_validate({**benchmark.model_dump(), "task_count": "2"})


def test_manifest_accepts_serialized_enums_and_collections() -> None:
    manifest = valid_manifest()
    serialized = manifest.model_dump()
    serialized["cohort"] = "formal"
    serialized["baseline"]["comparison_kind"] = "aggregate_external"
    serialized["agent"]["product"] = "codex"
    serialized["benchmark"]["name"] = "deepswe"
    serialized["benchmark"]["task_ids"] = ["task-b", "task-a"]
    serialized["runner"]["name"] = "pier"
    serialized["resource_policy"]["network_policy"] = "allowlist"
    serialized["resource_policy"]["network_allowlist"] = ["api.openai.com"]
    serialized["budget"]["mode"] = "budget_matched"
    serialized["budget"]["basis"] = "observed_ex_post"
    serialized["budget"]["limit_kind"] = "none"
    serialized["treatment"]["workspace_mode"] = "git_worktree"

    validated = ExperimentManifest.model_validate(serialized)

    assert validated.benchmark.task_ids == ("task-a", "task-b")
    assert validated.resource_policy.network_allowlist == ("api.openai.com",)


def test_manifest_rejects_duplicate_tasks_and_wrong_trial_count() -> None:
    manifest = valid_manifest()
    benchmark = manifest.benchmark.model_copy(
        update={"task_ids": ("task-a", "task-a")}
    )
    with pytest.raises(ValidationError, match="task_ids must be unique"):
        BenchmarkRef.model_validate(benchmark.model_dump())
    with pytest.raises(ValidationError, match="trial_count must equal"):
        ExperimentManifest.model_validate(
            {**manifest.model_dump(), "trial_count": 5}
        )


def test_budget_basis_controls_limit_fields() -> None:
    with pytest.raises(ValidationError, match="hard or estimated"):
        BudgetConfig(
            mode=BudgetMode.BUDGET_MATCHED,
            basis=BudgetBasis.CONFIGURED_HARD_LIMIT,
            limit_kind=LimitKind.NONE,
            limit_value=None,
            aggregate_multiplier=Decimal("1"),
        )
    with pytest.raises(ValidationError, match="observed_ex_post"):
        BudgetConfig(
            mode=BudgetMode.BUDGET_MATCHED,
            basis=BudgetBasis.OBSERVED_EX_POST,
            limit_kind=LimitKind.COST_USD,
            limit_value=Decimal("25"),
            aggregate_multiplier=Decimal("1"),
        )


def test_formal_and_pilot_require_three_trials() -> None:
    manifest = valid_manifest()
    for cohort in (CohortKind.PILOT, CohortKind.FORMAL):
        with pytest.raises(ValidationError, match="exactly three trials"):
            ExperimentManifest.model_validate(
                {
                    **manifest.model_dump(),
                    "cohort": cohort,
                    "trials_per_task": 2,
                    "trial_count": 4,
                }
        )


def valid_baseline_record() -> BaselineRecord:
    return BaselineRecord(
        schema_version=1,
        baseline_id="aa-v1.1-codex-deepswe",
        source_version="1.1",
        retrieved_at=datetime(2026, 7, 19, tzinfo=UTC),
        agent=AgentProduct.CODEX,
        agent_version="0.42.0",
        agent_package_sha256=SHA_A,
        model="gpt-5.3-codex",
        effort="high",
        benchmark=BenchmarkName.DEEPSWE,
        benchmark_version="1.1",
        task_count=2,
        task_ids=("task-a", "task-b"),
        task_revision_or_commit="deepswe-v1.1",
        task_manifest_sha256=SHA_B,
        runner=RunnerName.PIER,
        runner_version="0.3.0",
        environment_digest=SHA_B,
        verifier_digest=SHA_C,
        resource_policy_sha256=SHA_A,
        budget_basis=BudgetBasis.OBSERVED_EX_POST,
        limit_kind=LimitKind.NONE,
        limit_value=None,
        pass_at_1=0.5,
        tokens_per_task=1000.0,
        cost_per_task=2.5,
        time_per_task_seconds=600.0,
        source_url="https://artificialanalysis.ai/agents/coding-agents/",
        source_sha256=SHA_A,
        comparability_grade=ComparabilityGrade.A,
        data_kind=BaselineDataKind.AGGREGATE_ONLY,
        task_scores=None,
    )


def test_baseline_record_validates_data_granularity() -> None:
    common = {
        key: value
        for key, value in valid_baseline_record().model_dump().items()
        if key not in {"data_kind", "task_scores"}
    }
    with pytest.raises(ValidationError, match="task_scores"):
        BaselineRecord(**common, data_kind=BaselineDataKind.TASK_LEVEL, task_scores=None)
    record = BaselineRecord(
        **common,
        data_kind=BaselineDataKind.TASK_LEVEL,
        task_scores={"task-a": 1.0, "task-b": 0.0},
    )
    assert record.pass_at_1 == 0.5


def test_baseline_pass_at_1_is_bounded() -> None:
    with pytest.raises(ValidationError, match="less than or equal to 1"):
        BaselineRecord.model_validate(
            {**valid_baseline_record().model_dump(), "pass_at_1": 1.01}
        )


def test_baseline_task_scores_reject_duplicate_keys_after_normalization() -> None:
    serialized = valid_baseline_record().model_dump()
    serialized.update(
        {
            "data_kind": "task_level",
            "task_scores": {"task-a": 1.0, " task-a": 0.0, "task-b": 1.0},
        }
    )

    with pytest.raises(ValidationError, match="task_scores keys must be unique"):
        BaselineRecord.model_validate(serialized)


def test_new_models_accept_serialized_enums_and_collections() -> None:
    baseline = valid_baseline_record().model_dump()
    baseline.update(
        {
            "agent": "codex",
            "benchmark": "deepswe",
            "runner": "pier",
            "budget_basis": "observed_ex_post",
            "limit_kind": "none",
            "comparability_grade": "A",
            "data_kind": "task_level",
            "task_ids": ["task-b", "task-a"],
            "task_scores": {"task-a": 1.0, "task-b": 0.0},
        }
    )
    record = BaselineRecord.model_validate(baseline)
    match = BaselineMatch.model_validate(
        {
            "baseline_id": record.baseline_id,
            "grade": "A",
            "usable_for_uplift": True,
            "comparison_kind": "paired_task_level",
            "exact_task_intersection": ["task-b", "task-a"],
            "reasons": ["same tasks"],
            "permitted_conclusion": "paired comparison",
        }
    )
    assert record.task_ids == ("task-a", "task-b")
    assert match.exact_task_intersection == ("task-a", "task-b")


def test_trial_result_accepts_serialized_enums() -> None:
    trial = TrialResult.model_validate(
        {
            **valid_trial_result_fields(),
            "benchmark": "deepswe",
            "agent": "codex",
            "profile": "budget_matched",
            "status": "completed",
            "official_reward": 1.0,
            "failure_category": "solution_incorrect",
            "completed_at": datetime(2026, 7, 19, 1, tzinfo=UTC),
        }
    )
    assert trial.status is TrialStatus.COMPLETED


def test_nonfinal_trial_excludes_final_result_fields() -> None:
    with pytest.raises(ValidationError, match="non-final states"):
        TrialResult(
            **{**valid_trial_result_fields(), "artifact_sha256": SHA_C},
            status=TrialStatus.RUNNING,
            official_reward=None,
            failure_category=None,
            completed_at=None,
        )


def test_trial_rejects_invalid_reward_field_and_artifact_path() -> None:
    with pytest.raises(ValidationError, match="official reward-field values"):
        TrialResult(
            **{
                **valid_trial_result_fields(),
                "official_reward_fields": {"resolved": 1.1},
            },
            status=TrialStatus.COMPLETED,
            official_reward=1.0,
            failure_category=None,
            completed_at=datetime(2026, 7, 19, 1, tzinfo=UTC),
        )
    with pytest.raises(ValidationError, match="artifact_root"):
        TrialResult(
            **{**valid_trial_result_fields(), "artifact_root": "artifacts/../escape"},
            status=TrialStatus.COMPLETED,
            official_reward=1.0,
            failure_category=None,
            completed_at=datetime(2026, 7, 19, 1, tzinfo=UTC),
        )


def test_token_and_coordination_reject_numerators_above_denominators() -> None:
    with pytest.raises(ValidationError, match="cached input tokens"):
        TokenUsage(
            input_tokens=5,
            cached_input_tokens=6,
            output_tokens=2,
            total_tokens=7,
        )
    with pytest.raises(ValidationError, match="accepted handoffs"):
        CoordinationMetrics(
            schema_version=1,
            available_worker_slots=1,
            activated_worker_slots=1,
            handoffs_total=1,
            accepted_handoffs=2,
            worker_commits_total=1,
            worker_commits_in_final=1,
            tagged_coordination_tokens=1,
            all_agent_tokens=1,
            integrator_wait_seconds=1.0,
            team_wall_seconds=1.0,
            needs_fix_decisions=0,
            reviewed_handoffs=0,
            critical_path_seconds=1.0,
            agent_compute_seconds=1.0,
            claim_latency_seconds=[],
            assignment_count=0,
            heartbeat_gap_count=0,
            stale_lease_count=0,
            merge_conflict_count=0,
            overlapping_worker_paths=[],
            rejection_reasons=[],
            used_worker_evidence=False,
        )


def valid_trial_result_fields() -> dict[str, object]:
    return {
        "schema_version": 1,
        "experiment_id": SHA_A,
        "trial_id": SHA_B,
        "benchmark": BenchmarkName.DEEPSWE,
        "task_id": "task-a",
        "agent": AgentProduct.CODEX,
        "profile": BudgetMode.BUDGET_MATCHED,
        "trial_index": 1,
        "attempt_no": 1,
        "official_reward_fields": {"resolved": 1.0},
        "started_at": datetime(2026, 7, 19, tzinfo=UTC),
        "token_usage": None,
        "api_cost_usd": None,
        "team_wall_seconds": None,
        "agent_compute_seconds": None,
        "critical_path_seconds": None,
        "coordination": None,
        "artifact_root": None,
        "artifact_sha256": None,
        "verifier_output_sha256": None,
    }


def test_coordination_metrics_derive_rates_from_raw_values() -> None:
    metrics = CoordinationMetrics(
        schema_version=1,
        available_worker_slots=3,
        activated_worker_slots=2,
        handoffs_total=4,
        accepted_handoffs=3,
        worker_commits_total=5,
        worker_commits_in_final=2,
        tagged_coordination_tokens=100,
        all_agent_tokens=1000,
        integrator_wait_seconds=10.0,
        team_wall_seconds=100.0,
        needs_fix_decisions=1,
        reviewed_handoffs=4,
        critical_path_seconds=70.0,
        agent_compute_seconds=140.0,
        claim_latency_seconds=(1.0, 2.0),
        assignment_count=4,
        heartbeat_gap_count=0,
        stale_lease_count=0,
        merge_conflict_count=0,
        overlapping_worker_paths=(),
        rejection_reasons=(),
        used_worker_evidence=True,
    )
    assert metrics.worker_activation_rate == pytest.approx(2 / 3)
    assert metrics.accepted_handoff_rate == 0.75
    assert metrics.parallel_efficiency == 0.5


def test_invalid_infrastructure_trial_has_no_official_reward() -> None:
    with pytest.raises(ValidationError, match="must not have an official reward"):
        TrialResult(
            **valid_trial_result_fields(),
            status=TrialStatus.INVALID_INFRASTRUCTURE,
            official_reward=0.0,
            failure_category=FailureCategory.INFRASTRUCTURE_ERROR,
            completed_at=datetime(2026, 7, 19, 1, tzinfo=UTC),
        )


def test_completed_trial_requires_reward_and_completion_time() -> None:
    fields = valid_trial_result_fields()
    with pytest.raises(ValidationError, match="completed trial"):
        TrialResult(
            **fields,
            status=TrialStatus.COMPLETED,
            official_reward=None,
            failure_category=None,
            completed_at=None,
        )
