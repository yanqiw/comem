from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal

import pytest
from pydantic import ValidationError

from coordination_memory_mcp.eval.models import (
    AgentConfig,
    AgentProduct,
    BaselineBinding,
    BenchmarkName,
    BenchmarkRef,
    BudgetBasis,
    BudgetConfig,
    BudgetMode,
    CohortKind,
    ComparisonKind,
    ExperimentManifest,
    LimitKind,
    NetworkPolicy,
    ResourcePolicy,
    RunnerConfig,
    RunnerName,
    TreatmentConfig,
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
