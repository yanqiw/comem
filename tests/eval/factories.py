"""Reusable test-only factories for evaluation models."""

from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal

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
