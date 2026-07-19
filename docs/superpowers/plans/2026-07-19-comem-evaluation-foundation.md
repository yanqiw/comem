# Comem Evaluation Foundation Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build the immutable, API-free foundation that turns a pinned public product baseline into a validated comem experiment manifest with deterministic identifiers and versioned schemas.

**Architecture:** Add a self-contained `coordination_memory_mcp.eval` package. Strict frozen Pydantic models define all versioned inputs and outputs; canonical serialization supplies content hashes and IDs; an append-only filesystem registry stores user-supplied Artificial Analysis snapshots; validation is fail-closed for benchmark, task, runner, workspace, budget, and baseline mismatches; a thin `comem eval` CLI exposes only local, non-paid foundation operations.

**Tech Stack:** Python 3.11+, Pydantic 2.13, PyYAML 6, argparse, hashlib, pathlib, pytest, Ruff, mypy, uv.

## Global Constraints

- The approved design is `docs/superpowers/specs/2026-07-19-comem-coding-agent-evaluation-design.md`; the phase roadmap is `docs/superpowers/plans/2026-07-19-comem-evaluation-roadmap.md`.
- This phase makes no network requests, installs no coding-agent CLI, starts no Docker container, and makes no paid model call.
- Artificial Analysis v1.1 data enters only through an explicit local JSONL snapshot. No command accepts `latest`, silently upgrades v1.1, or scrapes a moving page.
- Only official task rewards may populate `TrialResult.official_reward`; this phase merely defines and validates that contract.
- Pydantic input is strict and frozen: unknown keys fail, collection order is canonicalized where order has no meaning, and formal schema versions are integer `1`.
- SHA-256 values are lowercase 64-character hexadecimal strings. UTC timestamps must be timezone-aware.
- DeepSWE v1.1 is valid only with Pier and `git_worktree`; Terminal-Bench 2.1 is valid only with Harbor and `shared_integrator`.
- `budget_matched` uses aggregate multiplier `1`; `team_scaled` uses aggregate multiplier `4` and is never eligible for a same-budget headline claim.
- `pilot` and `formal` manifests have exactly three trials per task. `oracle` and `smoke` may have one to three.
- Formal treatment topology is exactly one integrator and three worker slots. Oracle and smoke manifests may use one to three worker slots.
- A baseline must assess as Grade A or B before manifest build succeeds. Grade C is context only.
- Large raw artifacts stay out of Git. This phase adds the ignore rule but does not create run artifacts.
- Preserve all unrelated user changes in the worktree. Each commit stages only the files named by its task.
- Every production change is test-first: run the focused test and observe the specified failure before implementation.

---

### Task 1: Strict immutable experiment input models

**Files:**
- Modify: `pyproject.toml`
- Modify: `uv.lock`
- Create: `src/coordination_memory_mcp/eval/__init__.py`
- Create: `src/coordination_memory_mcp/eval/models.py`
- Create: `tests/eval/__init__.py`
- Create: `tests/eval/test_models.py`

**Interfaces:**
- Produces enums `AgentProduct`, `BenchmarkName`, `RunnerName`, `WorkspaceMode`, `NetworkPolicy`, `BudgetMode`, `BudgetBasis`, `LimitKind`, and `CohortKind`.
- Produces immutable models `AgentConfig`, `BenchmarkRef`, `RunnerConfig`, `ResourcePolicy`, `BudgetConfig`, `TreatmentConfig`, `BaselineBinding`, `ExperimentDraft`, and `ExperimentManifest`.
- Establishes the `StrictModel` rule `extra="forbid"` and `frozen=True` for every evaluation model.

- [ ] **Step 1: Write failing strictness and invariant tests**

Create `tests/eval/__init__.py` as an empty package marker. In `tests/eval/test_models.py`, construct valid data through functions rather than mutable shared dictionaries:

```python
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
```

- [ ] **Step 2: Run the focused model test and verify RED**

Run: `uv run pytest tests/eval/test_models.py -q`

Expected: collection fails with `ModuleNotFoundError: No module named 'coordination_memory_mcp.eval'`.

- [ ] **Step 3: Declare direct dependencies and refresh the lockfile**

Change the production dependency list to:

```toml
dependencies = [
  "mcp>=1.27.0",
  "pydantic>=2.13,<3",
  "PyYAML>=6.0,<7",
]
```

Run: `uv lock`

Expected: exit code 0; Pydantic and PyYAML remain resolved as direct project dependencies without an unrelated major upgrade.

- [ ] **Step 4: Implement the input enums and models**

Create `src/coordination_memory_mcp/eval/__init__.py` with a package docstring. Implement these exact serialized enum values in `models.py`:

```python
class AgentProduct(StrEnum):
    CODEX = "codex"
    CLAUDE_CODE = "claude_code"
    OPENCODE = "opencode"


class BenchmarkName(StrEnum):
    DEEPSWE = "deepswe"
    TERMINAL_BENCH = "terminal_bench"


class RunnerName(StrEnum):
    PIER = "pier"
    HARBOR = "harbor"


class WorkspaceMode(StrEnum):
    GIT_WORKTREE = "git_worktree"
    SHARED_INTEGRATOR = "shared_integrator"


class NetworkPolicy(StrEnum):
    DENIED = "denied"
    ALLOWLIST = "allowlist"


class BudgetMode(StrEnum):
    BUDGET_MATCHED = "budget_matched"
    TEAM_SCALED = "team_scaled"


class BudgetBasis(StrEnum):
    CONFIGURED_HARD_LIMIT = "configured_hard_limit"
    DERIVED_ESTIMATE = "derived_estimate"
    OBSERVED_EX_POST = "observed_ex_post"


class LimitKind(StrEnum):
    NONE = "none"
    TOKENS = "tokens"
    COST_USD = "cost_usd"


class CohortKind(StrEnum):
    ORACLE = "oracle"
    SMOKE = "smoke"
    PILOT = "pilot"
    FORMAL = "formal"


class ComparisonKind(StrEnum):
    AGGREGATE_EXTERNAL = "aggregate_external"
    PAIRED_TASK_LEVEL = "paired_task_level"
```

Use the following field contract. Define `Sha256` with `Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")]` and `GitCommit` with `Annotated[str, Field(pattern=r"^(?:[0-9a-f]{40}|[0-9a-f]{64})$")]`; positive numeric fields use `Field(gt=0)`. Validate timezone awareness for both draft and manifest timestamps.

```python
class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class AgentConfig(StrictModel):
    product: AgentProduct
    agent_version: str
    package_sha256: Sha256
    model: str
    effort: str
    provider: str


class BenchmarkRef(StrictModel):
    name: BenchmarkName
    version: str
    task_ids: tuple[str, ...]
    task_count: int = Field(gt=0)
    task_revision_or_commit: str
    task_manifest_sha256: Sha256


class RunnerConfig(StrictModel):
    name: RunnerName
    version: str
    image_digest: Sha256
    verifier_digest: Sha256


class ResourcePolicy(StrictModel):
    wall_time_seconds: int = Field(gt=0)
    cpu_cores: int = Field(gt=0)
    memory_mb: int = Field(gt=0)
    network_policy: NetworkPolicy
    network_allowlist: tuple[str, ...] = ()


class BudgetConfig(StrictModel):
    mode: BudgetMode
    basis: BudgetBasis
    limit_kind: LimitKind
    limit_value: Decimal | None
    aggregate_multiplier: Decimal = Field(gt=0)


class TreatmentConfig(StrictModel):
    topology_name: Literal["one_integrator_three_workers"]
    integrator_count: Literal[1] = 1
    worker_slots: int = Field(ge=1, le=3)
    workspace_mode: WorkspaceMode
    heartbeat_seconds: int = Field(gt=0)
    lease_ttl_seconds: int = Field(gt=0)
    lease_grace_seconds: int = Field(gt=0)
    shutdown_grace_seconds: int = Field(gt=0)
    max_infrastructure_restarts: Literal[1] = 1
    comem_commit_sha: GitCommit
    prompt_sha256: Sha256


class BaselineBinding(StrictModel):
    baseline_id: str
    source_version: str
    retrieved_at: datetime
    source_sha256: Sha256
    comparison_kind: ComparisonKind


class ExperimentInputs(StrictModel):
    schema_version: Literal[1] = 1
    cohort: CohortKind
    created_at: datetime
    agent: AgentConfig
    benchmark: BenchmarkRef
    runner: RunnerConfig
    resource_policy: ResourcePolicy
    budget: BudgetConfig
    treatment: TreatmentConfig
    trials_per_task: int = Field(ge=1, le=3)
    trial_count: int = Field(gt=0)
    pricing_snapshot_sha256: Sha256


class ExperimentDraft(ExperimentInputs):
    baseline_id: str


class ExperimentManifest(ExperimentInputs):
    baseline: BaselineBinding
```

Validators must perform all of these operations:

- Strip every free-text identity/version field and reject blank values.
- Convert task IDs and network allowlist entries to sorted tuples; reject blank or duplicate entries.
- Require `task_count == len(task_ids)` and `trial_count == task_count * trials_per_task`.
- Require timezone-aware `created_at` and `retrieved_at`.
- For `configured_hard_limit` and `derived_estimate`, require token or cost kind plus a positive value. For `observed_ex_post`, require kind `none` and value `None`.
- Require lease TTL to be greater than heartbeat seconds, and lease grace not to exceed lease TTL.
- Require exactly three trials for pilot/formal cohorts.

Do not put Pier/Harbor, workspace, profile multiplier, or formal worker-count policy into Pydantic validators; Task 5 owns cross-object experiment policy.

- [ ] **Step 5: Run model tests and static checks**

Run: `uv run pytest tests/eval/test_models.py -q`

Expected: PASS.

Run: `uv run ruff check src/coordination_memory_mcp/eval tests/eval/test_models.py`

Expected: `All checks passed!`

Run: `uv run mypy`

Expected: `Success: no issues found`.

- [ ] **Step 6: Commit the immutable input contract**

```bash
git add pyproject.toml uv.lock src/coordination_memory_mcp/eval/__init__.py src/coordination_memory_mcp/eval/models.py tests/eval/__init__.py tests/eval/test_models.py
git commit -m "feat(eval): define immutable experiment inputs"
```

---

### Task 2: Stable baseline, trial-result, and coordination models

**Files:**
- Modify: `src/coordination_memory_mcp/eval/models.py`
- Modify: `tests/eval/test_models.py`

**Interfaces:**
- Produces `ComparabilityGrade`, `BaselineDataKind`, `FailureCategory`, and `TrialStatus`.
- Produces `BaselineRecord`, `BaselineSnapshot`, `BaselineMatch`, `TokenUsage`, `CoordinationMetrics`, and `TrialResult`.
- Keeps rate calculations reconstructible from raw counters and durations.

- [ ] **Step 1: Add failing baseline-model tests**

Append tests covering reward bounds, aggregate versus task-level data, immutable source identity, and timezone-aware retrieval:

```python
def test_baseline_record_validates_data_granularity() -> None:
    common = {
        "schema_version": 1,
        "baseline_id": "aa-v1.1-codex-deepswe",
        "source_version": "1.1",
        "retrieved_at": datetime(2026, 7, 19, tzinfo=UTC),
        "agent": AgentProduct.CODEX,
        "agent_version": "0.42.0",
        "agent_package_sha256": SHA_A,
        "model": "gpt-5.3-codex",
        "effort": "high",
        "benchmark": BenchmarkName.DEEPSWE,
        "benchmark_version": "1.1",
        "task_count": 2,
        "task_ids": ("task-a", "task-b"),
        "task_revision_or_commit": "deepswe-v1.1",
        "task_manifest_sha256": SHA_B,
        "runner": RunnerName.PIER,
        "runner_version": "0.3.0",
        "environment_digest": SHA_B,
        "verifier_digest": SHA_C,
        "resource_policy_sha256": SHA_A,
        "budget_basis": BudgetBasis.OBSERVED_EX_POST,
        "limit_kind": LimitKind.NONE,
        "limit_value": None,
        "pass_at_1": 0.5,
        "tokens_per_task": 1000.0,
        "cost_per_task": 2.5,
        "time_per_task_seconds": 600.0,
        "source_url": "https://artificialanalysis.ai/agents/coding-agents/",
        "source_sha256": SHA_A,
        "comparability_grade": ComparabilityGrade.A,
    }
    with pytest.raises(ValidationError, match="task_scores"):
        BaselineRecord(
            **common,
            data_kind=BaselineDataKind.TASK_LEVEL,
            task_scores=None,
        )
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
```

Define `valid_baseline_record()` in the test module using the valid `common` values and `data_kind=AGGREGATE_ONLY`, `task_scores=None`; reuse it in later tasks.

- [ ] **Step 2: Add failing trial and coordination tests**

```python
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
        )


def test_completed_trial_requires_reward_and_completion_time() -> None:
    fields = valid_trial_result_fields()
    with pytest.raises(ValidationError, match="completed trial"):
        TrialResult(
            **fields,
            status=TrialStatus.COMPLETED,
            official_reward=None,
            completed_at=None,
        )
```

`valid_trial_result_fields()` returns every required field except `status`, `official_reward`, `failure_category`, and `completed_at`, avoiding duplicate keyword arguments.

- [ ] **Step 3: Run the new model tests and verify RED**

Run: `uv run pytest tests/eval/test_models.py -q`

Expected: collection fails because `BaselineRecord`, `CoordinationMetrics`, or their enums are not defined.

- [ ] **Step 4: Implement baseline and comparison records**

Add the exact serialized enum values:

```python
class ComparabilityGrade(StrEnum):
    A = "A"
    B = "B"
    C = "C"


class BaselineDataKind(StrEnum):
    AGGREGATE_ONLY = "aggregate_only"
    TASK_LEVEL = "task_level"


class FailureCategory(StrEnum):
    SOLUTION_INCORRECT = "solution_incorrect"
    COORDINATION_FAILURE = "coordination_failure"
    BUDGET_EXHAUSTED = "budget_exhausted"
    DEADLINE_EXCEEDED = "deadline_exceeded"
    AGENT_PROCESS_ERROR = "agent_process_error"
    HUMAN_DEPENDENCY = "human_dependency"
    INFRASTRUCTURE_ERROR = "infrastructure_error"
    VERIFIER_ERROR = "verifier_error"


class TrialStatus(StrEnum):
    SCHEDULED = "scheduled"
    STARTING = "starting"
    RUNNING = "running"
    COLLECTING = "collecting"
    COMPLETED = "completed"
    INVALID_INFRASTRUCTURE = "invalid_infrastructure"
```

Implement the baseline records with these fields:

```python
class BaselineRecord(StrictModel):
    schema_version: Literal[1] = 1
    baseline_id: str
    source_version: str
    retrieved_at: datetime
    agent: AgentProduct
    agent_version: str | None
    agent_package_sha256: Sha256 | None
    model: str
    effort: str
    benchmark: BenchmarkName
    benchmark_version: str
    task_count: int = Field(gt=0)
    task_ids: tuple[str, ...] | None
    task_revision_or_commit: str | None
    task_manifest_sha256: Sha256 | None
    runner: RunnerName | None
    runner_version: str | None
    environment_digest: Sha256 | None
    verifier_digest: Sha256 | None
    resource_policy_sha256: Sha256 | None
    budget_basis: BudgetBasis | None
    limit_kind: LimitKind | None
    limit_value: Decimal | None
    pass_at_1: float = Field(ge=0, le=1)
    tokens_per_task: float | None = Field(default=None, ge=0)
    cost_per_task: float | None = Field(default=None, ge=0)
    time_per_task_seconds: float | None = Field(default=None, ge=0)
    source_url: str
    source_sha256: Sha256
    comparability_grade: ComparabilityGrade
    data_kind: BaselineDataKind
    task_scores: dict[str, float] | None


class BaselineSnapshot(StrictModel):
    schema_version: Literal[1] = 1
    source_version: str
    retrieved_at: datetime
    input_sha256: Sha256
    records_sha256: Sha256
    record_count: int = Field(gt=0)


class BaselineMatch(StrictModel):
    baseline_id: str
    grade: ComparabilityGrade
    usable_for_uplift: bool
    comparison_kind: ComparisonKind
    exact_task_intersection: tuple[str, ...]
    reasons: tuple[str, ...]
    permitted_conclusion: str
```

Baseline validation rules are:

- Canonicalize non-`None` `task_ids`; require their length to equal `task_count`.
- Require task-level records to contain `task_ids` and `task_scores` with exactly identical keys and values in `[0, 1]`.
- Require aggregate-only records to have `task_scores=None`.
- Require `source_url` to start with `https://` and all retrieval timestamps to be timezone-aware.
- Apply the same limit-kind/value consistency as `BudgetConfig` when budget metadata is present; either all budget metadata is absent or basis and kind form a valid pair.
- Strip and reject blank required identity strings.

- [ ] **Step 5: Implement trial and coordination result models**

```python
class TokenUsage(StrictModel):
    input_tokens: int = Field(ge=0)
    cached_input_tokens: int = Field(ge=0)
    output_tokens: int = Field(ge=0)
    total_tokens: int = Field(ge=0)


class CoordinationMetrics(StrictModel):
    schema_version: Literal[1] = 1
    available_worker_slots: int = Field(ge=0)
    activated_worker_slots: int = Field(ge=0)
    handoffs_total: int = Field(ge=0)
    accepted_handoffs: int = Field(ge=0)
    worker_commits_total: int = Field(ge=0)
    worker_commits_in_final: int = Field(ge=0)
    tagged_coordination_tokens: int = Field(ge=0)
    all_agent_tokens: int = Field(ge=0)
    integrator_wait_seconds: float = Field(ge=0)
    team_wall_seconds: float = Field(ge=0)
    needs_fix_decisions: int = Field(ge=0)
    reviewed_handoffs: int = Field(ge=0)
    critical_path_seconds: float = Field(ge=0)
    agent_compute_seconds: float = Field(ge=0)
    claim_latency_seconds: tuple[float, ...]
    assignment_count: int = Field(ge=0)
    heartbeat_gap_count: int = Field(ge=0)
    stale_lease_count: int = Field(ge=0)
    merge_conflict_count: int = Field(ge=0)
    overlapping_worker_paths: tuple[str, ...]
    rejection_reasons: tuple[str, ...]
    used_worker_evidence: bool

    @property
    def worker_activation_rate(self) -> float | None:
        return _ratio(self.activated_worker_slots, self.available_worker_slots)

    @property
    def accepted_handoff_rate(self) -> float | None:
        return _ratio(self.accepted_handoffs, self.handoffs_total)

    @property
    def merged_contribution_rate(self) -> float | None:
        return _ratio(self.worker_commits_in_final, self.worker_commits_total)

    @property
    def coordination_token_ratio(self) -> float | None:
        return _ratio(self.tagged_coordination_tokens, self.all_agent_tokens)

    @property
    def integrator_wait_ratio(self) -> float | None:
        return _ratio(self.integrator_wait_seconds, self.team_wall_seconds)

    @property
    def rework_rate(self) -> float | None:
        return _ratio(self.needs_fix_decisions, self.reviewed_handoffs)

    @property
    def parallel_efficiency(self) -> float | None:
        return _ratio(self.critical_path_seconds, self.agent_compute_seconds)
```

The private `_ratio(numerator, denominator)` returns `None` on a zero denominator. Model validation rejects a numerator greater than its corresponding denominator for worker activation, accepted handoffs, merged commits, cached input tokens, integrator wait time, and critical-path time. `TokenUsage.total_tokens` must equal input plus output tokens; cached input is a subset of input.

Implement the trial result contract:

```python
class TrialResult(StrictModel):
    schema_version: Literal[1] = 1
    experiment_id: Sha256
    trial_id: Sha256
    benchmark: BenchmarkName
    task_id: str
    agent: AgentProduct
    profile: BudgetMode
    trial_index: int = Field(ge=1, le=3)
    attempt_no: int = Field(ge=1)
    status: TrialStatus
    official_reward: float | None = Field(default=None, ge=0, le=1)
    official_reward_fields: dict[str, float]
    failure_category: FailureCategory | None
    started_at: datetime | None
    completed_at: datetime | None
    token_usage: TokenUsage | None
    api_cost_usd: float | None = Field(default=None, ge=0)
    team_wall_seconds: float | None = Field(default=None, ge=0)
    agent_compute_seconds: float | None = Field(default=None, ge=0)
    critical_path_seconds: float | None = Field(default=None, ge=0)
    coordination: CoordinationMetrics | None
    artifact_root: str | None
    artifact_sha256: Sha256 | None
    verifier_output_sha256: Sha256 | None
```

Trial validation rules are:

- All timestamps are timezone-aware and completion cannot precede start.
- A completed trial has start, completion, and official reward. A failure category is allowed because incorrect/treatment-failure trials still receive official reward.
- An `invalid_infrastructure` trial has start, completion, no official reward, and only `infrastructure_error` or `verifier_error`.
- Non-final states have no completion time, reward, failure category, artifact hash, or verifier hash.
- Official reward-field values are finite and in `[0, 1]`.
- Artifact root is a relative POSIX path, never absolute and never containing `..`.

- [ ] **Step 6: Run all model checks**

Run: `uv run pytest tests/eval/test_models.py -q`

Expected: PASS.

Run: `uv run ruff check src/coordination_memory_mcp/eval/models.py tests/eval/test_models.py`

Expected: `All checks passed!`

Run: `uv run mypy`

Expected: `Success: no issues found`.

- [ ] **Step 7: Commit stable evaluation outputs**

```bash
git add src/coordination_memory_mcp/eval/models.py tests/eval/test_models.py
git commit -m "feat(eval): define baseline and trial result schemas"
```

---

### Task 3: Canonical serialization and stable identifiers

**Files:**
- Create: `src/coordination_memory_mcp/eval/manifest.py`
- Create: `tests/eval/test_manifest.py`

**Interfaces:**
- Produces `canonical_json_bytes(model: BaseModel) -> bytes`.
- Produces `content_sha256(model: BaseModel) -> str`.
- Produces `experiment_id(manifest: ExperimentManifest) -> str`.
- Produces `trial_id(*, experiment_id: str, benchmark: str, task_id: str, agent: str, profile: str, trial_index: int) -> str`.
- Produces `load_manifest(path: str | Path) -> ExperimentManifest` and `write_manifest(path: str | Path, manifest: ExperimentManifest) -> None`.

- [ ] **Step 1: Write failing canonicalization tests**

Create a local `manifest_dict()` helper by calling `valid_manifest().model_dump(mode="json")`; move the reusable valid model factories from `test_models.py` into `tests/eval/factories.py` first if importing test modules causes collection coupling. The factory module is test-only and contains no pytest fixtures.

```python
from __future__ import annotations

import json

import yaml

from coordination_memory_mcp.eval.manifest import (
    canonical_json_bytes,
    content_sha256,
    experiment_id,
    load_manifest,
    trial_id,
    write_manifest,
)
from tests.eval.factories import valid_manifest


def test_canonical_json_is_independent_of_input_key_order() -> None:
    manifest = valid_manifest()
    reversed_data = dict(reversed(list(manifest.model_dump(mode="json").items())))
    reparsed = type(manifest).model_validate(reversed_data)
    assert canonical_json_bytes(manifest) == canonical_json_bytes(reparsed)
    assert json.loads(canonical_json_bytes(manifest))[
        "schema_version"
    ] == 1


def test_manifest_yaml_round_trip_preserves_content_hash(tmp_path) -> None:
    path = tmp_path / "manifest.yaml"
    manifest = valid_manifest()
    write_manifest(path, manifest)
    assert load_manifest(path) == manifest
    assert content_sha256(load_manifest(path)) == content_sha256(manifest)
    assert yaml.safe_load(path.read_text())["benchmark"]["task_ids"] == [
        "task-a",
        "task-b",
    ]


def test_ids_are_stable_and_domain_separated() -> None:
    manifest = valid_manifest()
    exp_id = experiment_id(manifest)
    first = trial_id(
        experiment_id=exp_id,
        benchmark="deepswe",
        task_id="task-a",
        agent="codex",
        profile="budget_matched",
        trial_index=1,
    )
    second = trial_id(
        experiment_id=exp_id,
        benchmark="deepswe",
        task_id="task-a",
        agent="codex",
        profile="budget_matched",
        trial_index=2,
    )
    assert len(exp_id) == 64
    assert len(first) == 64
    assert first != second
    assert exp_id == experiment_id(manifest)
```

Also test that `load_manifest` rejects a YAML list at the root, an unknown field, malformed YAML, and an absent file with an error message containing the path.

- [ ] **Step 2: Run manifest tests and verify RED**

Run: `uv run pytest tests/eval/test_manifest.py -q`

Expected: collection fails because `coordination_memory_mcp.eval.manifest` does not exist.

- [ ] **Step 3: Implement canonical JSON and identifiers**

Use one JSON implementation for all identity-bearing content:

```python
def canonical_json_bytes(model: BaseModel) -> bytes:
    data = model.model_dump(mode="json", by_alias=True, exclude_none=False)
    rendered = json.dumps(
        data,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
        allow_nan=False,
    )
    return rendered.encode("utf-8")


def content_sha256(model: BaseModel) -> str:
    return hashlib.sha256(canonical_json_bytes(model)).hexdigest()


def experiment_id(manifest: ExperimentManifest) -> str:
    return content_sha256(manifest)


def trial_id(
    *,
    experiment_id: str,
    benchmark: str,
    task_id: str,
    agent: str,
    profile: str,
    trial_index: int,
) -> str:
    if not SHA256_PATTERN.fullmatch(experiment_id):
        raise ValueError("experiment_id must be a lowercase SHA-256")
    if trial_index < 1:
        raise ValueError("trial_index must be positive")
    components = {
        "agent": _required("agent", agent),
        "benchmark": _required("benchmark", benchmark),
        "experiment_id": experiment_id,
        "profile": _required("profile", profile),
        "task_id": _required("task_id", task_id),
        "trial_index": trial_index,
    }
    payload = json.dumps(
        components,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
    ).encode("utf-8")
    return hashlib.sha256(b"comem-trial-v1\x00" + payload).hexdigest()
```

The experiment hash is exactly the SHA-256 of canonical manifest bytes. The trial hash uses a versioned domain prefix and named JSON components to avoid concatenation ambiguity. `_required` strips and rejects blank components.

- [ ] **Step 4: Implement strict YAML persistence**

```python
def load_manifest(path: str | Path) -> ExperimentManifest:
    manifest_path = Path(path)
    try:
        raw = yaml.safe_load(manifest_path.read_text(encoding="utf-8"))
    except (OSError, yaml.YAMLError) as exc:
        raise ValueError(f"cannot load manifest {manifest_path}: {exc}") from exc
    if not isinstance(raw, dict):
        raise ValueError(f"manifest {manifest_path} must contain a YAML object")
    try:
        return ExperimentManifest.model_validate(raw)
    except ValidationError as exc:
        raise ValueError(f"invalid manifest {manifest_path}: {exc}") from exc


def write_manifest(path: str | Path, manifest: ExperimentManifest) -> None:
    manifest_path = Path(path)
    manifest_path.parent.mkdir(parents=True, exist_ok=True)
    payload = manifest.model_dump(mode="json", by_alias=True, exclude_none=False)
    rendered = yaml.safe_dump(
        payload,
        allow_unicode=True,
        sort_keys=True,
        default_flow_style=False,
    )
    manifest_path.write_text(rendered, encoding="utf-8")
```

Do not preserve YAML comments or input key order because the written file is a canonical build artifact. Do not write an experiment ID into the manifest because that would make the hash self-referential.

- [ ] **Step 5: Run canonicalization tests and checks**

Run: `uv run pytest tests/eval/test_manifest.py tests/eval/test_models.py -q`

Expected: PASS.

Run: `uv run ruff check src/coordination_memory_mcp/eval tests/eval`

Expected: `All checks passed!`

Run: `uv run mypy`

Expected: `Success: no issues found`.

- [ ] **Step 6: Commit deterministic persistence and IDs**

```bash
git add src/coordination_memory_mcp/eval/manifest.py tests/eval/factories.py tests/eval/test_models.py tests/eval/test_manifest.py
git commit -m "feat(eval): add deterministic manifests and trial ids"
```

---

### Task 4: Immutable baseline registry and comparability assessment

**Files:**
- Create: `src/coordination_memory_mcp/eval/baseline_registry.py`
- Create: `tests/eval/test_baseline_registry.py`
- Create: `evals/baselines/artificial-analysis/README.md`

**Interfaces:**
- Produces `sync_snapshot(input_path: str | Path, registry_root: str | Path) -> Path`.
- Produces `load_registry(records_path: str | Path) -> list[BaselineRecord]`.
- Produces `find_baseline(records: Sequence[BaselineRecord], baseline_id: str) -> BaselineRecord`.
- Produces `assess_baseline(record: BaselineRecord, manifest: ExperimentManifest) -> BaselineMatch`.
- Registry layout is `evals/baselines/artificial-analysis/<source_version>/records.jsonl` plus `snapshot.json`.

- [ ] **Step 1: Write failing immutable-sync tests**

Use JSONL input generated from `valid_baseline_record().model_dump_json()`:

```python
def test_sync_snapshot_writes_sorted_immutable_registry(tmp_path) -> None:
    first = valid_baseline_record().model_copy(
        update={"baseline_id": "z-record"}
    )
    second = valid_baseline_record().model_copy(
        update={"baseline_id": "a-record"}
    )
    input_path = tmp_path / "input.jsonl"
    input_path.write_text(
        first.model_dump_json() + "\n" + second.model_dump_json() + "\n",
        encoding="utf-8",
    )
    records_path = sync_snapshot(input_path, tmp_path / "registry")
    assert records_path == tmp_path / "registry" / "1.1" / "records.jsonl"
    assert [record.baseline_id for record in load_registry(records_path)] == [
        "a-record",
        "z-record",
    ]
    assert sync_snapshot(input_path, tmp_path / "registry") == records_path


def test_sync_snapshot_rejects_mutation_of_existing_version(tmp_path) -> None:
    input_path = write_baseline_jsonl(tmp_path, [valid_baseline_record()])
    sync_snapshot(input_path, tmp_path / "registry")
    changed = valid_baseline_record().model_copy(update={"pass_at_1": 0.75})
    changed_path = write_baseline_jsonl(tmp_path, [changed], name="changed.jsonl")
    with pytest.raises(ValueError, match="immutable snapshot 1.1 already exists"):
        sync_snapshot(changed_path, tmp_path / "registry")
```

Also test empty input, invalid JSON, duplicate baseline IDs, mixed source versions, and an existing partial snapshot directory. None may leave a newly created partial version directory behind.

- [ ] **Step 2: Write failing comparability tests**

```python
def test_exact_record_is_grade_a() -> None:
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
    manifest = valid_manifest()
    record = record_matching_manifest(manifest).model_copy(update={field: value})
    match = assess_baseline(record, manifest)
    assert match.grade is ComparabilityGrade.C
    assert match.usable_for_uplift is False
    assert reason in match.reasons


def test_missing_minor_version_detail_is_grade_b() -> None:
    manifest = valid_manifest()
    record = record_matching_manifest(manifest).model_copy(
        update={"agent_version": None, "agent_package_sha256": None}
    )
    match = assess_baseline(record, manifest)
    assert match.grade is ComparabilityGrade.B
    assert "agent version is not published" in match.reasons


def test_team_scaled_is_directional_not_same_budget_uplift() -> None:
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
```

Add tests proving these cases:

- Explicit task IDs that differ are Grade C.
- Missing task IDs are Grade B only when task count and either task-manifest SHA or task revision still prove the same frozen set; absent all task-set proof is Grade C.
- A different published agent version, runner, image, verifier, resource fingerprint, or configured hard budget is Grade C. An unpublished minor version/resource field is Grade B.
- `Terminal-Bench v2` does not match `Terminal-Bench 2.1`.
- A record declared B cannot be promoted to A; a record declared C remains C.
- Task-level records yield `paired_task_level`; aggregate records yield `aggregate_external`.

- [ ] **Step 3: Run registry tests and verify RED**

Run: `uv run pytest tests/eval/test_baseline_registry.py -q`

Expected: collection fails because `coordination_memory_mcp.eval.baseline_registry` does not exist.

- [ ] **Step 4: Implement validated JSONL loading and immutable sync**

Parse the entire source before creating directories. Canonical output is one compact, sorted-key JSON object per line, sorted by `baseline_id`, with a final newline. Compute `records_sha256` from those exact UTF-8 bytes and `input_sha256` from the original bytes.

```python
def sync_snapshot(input_path: str | Path, registry_root: str | Path) -> Path:
    source_path = Path(input_path)
    input_bytes = source_path.read_bytes()
    records = _parse_jsonl(input_bytes, source_path)
    versions = {record.source_version for record in records}
    if len(versions) != 1:
        raise ValueError("baseline snapshot must contain exactly one source_version")
    source_version = next(iter(versions))
    if source_version.strip().lower() == "latest":
        raise ValueError("moving baseline version 'latest' is forbidden")
    rendered = _render_records(records)
    snapshot = BaselineSnapshot(
        source_version=source_version,
        retrieved_at=max(record.retrieved_at for record in records),
        input_sha256=hashlib.sha256(input_bytes).hexdigest(),
        records_sha256=hashlib.sha256(rendered).hexdigest(),
        record_count=len(records),
    )
    version_dir = Path(registry_root) / source_version
    records_path = version_dir / "records.jsonl"
    metadata_path = version_dir / "snapshot.json"
    _write_or_verify_snapshot(
        version_dir=version_dir,
        records_path=records_path,
        metadata_path=metadata_path,
        rendered_records=rendered,
        snapshot=snapshot,
    )
    return records_path
```

`_write_or_verify_snapshot` follows these exact rules:

1. If the version directory is absent, create a sibling temporary directory under the registry root, write both files, then atomically rename the temporary directory to the version.
2. If the version directory exists, require both files. Return successfully only when stored record bytes equal rendered bytes and stored `BaselineSnapshot.records_sha256` equals the rendered hash.
3. Any content difference raises `ValueError("immutable snapshot <version> already exists with different content")` and changes no stored file.
4. `load_registry` accepts only a `records.jsonl` whose sibling `snapshot.json` validates as `BaselineSnapshot`; it verifies the canonical record-byte SHA and record count before returning records.
5. `load_registry` revalidates every line and rejects duplicate IDs even for hand-edited files. A missing, partial, or hash-mismatched snapshot is rejected rather than treated as a mutable registry.

- [ ] **Step 5: Implement fail-closed comparability assessment**

Use ordered grade ranks so the computed grade can never exceed `record.comparability_grade`:

```python
GRADE_RANK = {
    ComparabilityGrade.C: 0,
    ComparabilityGrade.B: 1,
    ComparabilityGrade.A: 2,
}


def _cap_grade(
    computed: ComparabilityGrade,
    declared: ComparabilityGrade,
) -> ComparabilityGrade:
    return min((computed, declared), key=GRADE_RANK.__getitem__)
```

Assessment proceeds in this order:

1. Compare agent product, model, effort, benchmark name/version, and task count. Any mismatch is C.
2. Prove task identity. Exact `task_ids` must equal the manifest tuple. Without IDs, exact manifest SHA or exact revision plus equal count is required and caps the result at B. Without proof, use C.
3. Compare known agent version/checksum, runner/version, environment/verifier digests, and `content_sha256(manifest.resource_policy)`. A known mismatch is C; an absent minor field caps at B.
4. For `budget_matched`, compare known budget basis, limit kind, and configured/estimated limit value. A material known mismatch is C; observed ex-post data is never represented as a hard cap.
5. For `team_scaled`, retain source comparability but set `usable_for_uplift=False` and permit only capability-frontier wording.
6. Cap with the record-declared grade, sort/deduplicate reasons, and set comparison kind from `data_kind`.

Permitted conclusion strings are exact constants:

```python
GRADE_A_CONCLUSION = "external benchmark uplift"
GRADE_B_CONCLUSION = "directional uplift relative to a published baseline"
GRADE_C_CONCLUSION = "industry context only"
TEAM_SCALED_CONCLUSION = "capability frontier comparison; no same-budget uplift claim"
```

- [ ] **Step 6: Document the offline snapshot format**

`evals/baselines/artificial-analysis/README.md` must state:

- v1.1 is the approved cohort and the public moving page is not a snapshot.
- The user supplies a UTF-8 JSONL file containing one complete `BaselineRecord` per line.
- `comem eval baseline sync` validates and copies it into a version directory; it does not download data.
- `source_sha256` hashes the preserved source evidence used to transcribe that record, while `snapshot.json` hashes the imported JSONL bytes and canonical record bytes.
- A source version directory is immutable. Corrections require a new explicitly named source version and approval.
- Secrets, subscriptions, hidden benchmark data, and agent trajectories do not belong in this directory.

- [ ] **Step 7: Run registry tests and checks**

Run: `uv run pytest tests/eval/test_baseline_registry.py tests/eval/test_models.py -q`

Expected: PASS.

Run: `uv run ruff check src/coordination_memory_mcp/eval tests/eval`

Expected: `All checks passed!`

Run: `uv run mypy`

Expected: `Success: no issues found`.

- [ ] **Step 8: Commit the registry and grade gate**

```bash
git add src/coordination_memory_mcp/eval/baseline_registry.py src/coordination_memory_mcp/eval/models.py tests/eval/test_baseline_registry.py tests/eval/factories.py evals/baselines/artificial-analysis/README.md
git commit -m "feat(eval): add immutable baseline registry"
```

---

### Task 5: Manifest build and cross-object policy validation

**Files:**
- Create: `src/coordination_memory_mcp/eval/validation.py`
- Create: `tests/eval/test_validation.py`

**Interfaces:**
- Produces `ValidationReport` with manifest ID, baseline match, task count, and warnings.
- Produces `validate_manifest_against_baseline(manifest: ExperimentManifest, baseline: BaselineRecord) -> ValidationReport`.
- Produces `build_manifest(draft_path: str | Path, records_path: str | Path, output_path: str | Path) -> tuple[ExperimentManifest, ValidationReport]`.
- A failed build never writes or truncates the requested output path.

- [ ] **Step 1: Write failing runner, workspace, profile, and topology tests**

```python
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
    manifest = manifest_for_benchmark(
        benchmark=benchmark,
        runner=runner,
        workspace=workspace,
    )
    with pytest.raises(ValueError, match=message):
        validate_manifest_against_baseline(
            manifest,
            record_matching_manifest(manifest),
        )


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
    [
        (BudgetMode.BUDGET_MATCHED, Decimal("4")),
        (BudgetMode.TEAM_SCALED, Decimal("1")),
    ],
)
def test_profile_multiplier_is_fixed(mode: BudgetMode, multiplier: Decimal) -> None:
    manifest = valid_manifest()
    budget = manifest.budget.model_copy(
        update={"mode": mode, "aggregate_multiplier": multiplier}
    )
    with pytest.raises(ValueError, match="aggregate multiplier"):
        validate_manifest_against_baseline(
            manifest.model_copy(update={"budget": budget}),
            record_matching_manifest(manifest),
        )
```

Add tests that reject unsupported benchmark/version pairs, any version/model field equal to `latest`, baseline binding hashes that differ from the registry record, and a baseline that assesses Grade C.
Add a test that DeepSWE with Pier `0.2.9` is rejected with `DeepSWE requires Pier >= 0.3.0`.

- [ ] **Step 2: Write failing atomic-build tests**

```python
def test_build_manifest_binds_registry_evidence_and_writes_canonical_yaml(
    tmp_path,
) -> None:
    manifest = valid_manifest()
    record = record_matching_manifest(manifest)
    records_path = write_baseline_jsonl(tmp_path, [record])
    registry_path = sync_snapshot(records_path, tmp_path / "registry")
    draft = ExperimentDraft(
        **{
            key: value
            for key, value in manifest.model_dump().items()
            if key != "baseline"
        },
        baseline_id=record.baseline_id,
    )
    draft_path = tmp_path / "draft.yaml"
    draft_path.write_text(
        yaml.safe_dump(draft.model_dump(mode="json"), sort_keys=False),
        encoding="utf-8",
    )
    output_path = tmp_path / "manifest.yaml"
    built, report = build_manifest(draft_path, registry_path, output_path)
    assert built.baseline.source_sha256 == record.source_sha256
    assert report.experiment_id == experiment_id(built)
    assert load_manifest(output_path) == built


def test_failed_build_does_not_replace_existing_output(tmp_path) -> None:
    output_path = tmp_path / "manifest.yaml"
    output_path.write_text("preserve-me\n", encoding="utf-8")
    invalid_draft = tmp_path / "invalid.yaml"
    invalid_draft.write_text("baseline_id: missing\n", encoding="utf-8")
    with pytest.raises(ValueError):
        build_manifest(invalid_draft, tmp_path / "records.jsonl", output_path)
    assert output_path.read_text(encoding="utf-8") == "preserve-me\n"
```

Also test an unknown baseline ID, malformed draft root, baseline task intersection failure, and a `team_scaled` report whose baseline is not uplift-eligible but remains valid for capability-frontier execution.

- [ ] **Step 3: Run validation tests and verify RED**

Run: `uv run pytest tests/eval/test_validation.py -q`

Expected: collection fails because `coordination_memory_mcp.eval.validation` does not exist.

- [ ] **Step 4: Define the report and policy table**

Add `ValidationReport` to `models.py`:

```python
class ValidationReport(StrictModel):
    schema_version: Literal[1] = 1
    experiment_id: Sha256
    baseline_match: BaselineMatch
    task_count: int = Field(gt=0)
    warnings: tuple[str, ...]
```

Implement the runner table as immutable module data:

```python
SUPPORTED_BENCHMARKS = {
    (BenchmarkName.DEEPSWE, "1.1"): (
        RunnerName.PIER,
        WorkspaceMode.GIT_WORKTREE,
    ),
    (BenchmarkName.TERMINAL_BENCH, "2.1"): (
        RunnerName.HARBOR,
        WorkspaceMode.SHARED_INTEGRATOR,
    ),
}
```

`validate_manifest_against_baseline` applies these checks in order:

1. All pin fields are explicit: agent version, model, benchmark version/revision, runner version, and source version must not case-insensitively equal `latest`, `main`, `master`, or `head`.
2. The benchmark/version pair exists in `SUPPORTED_BENCHMARKS`; runner and workspace equal its values.
   DeepSWE additionally parses the numeric core of the pinned Pier version and requires at least
   `(0, 3, 0)`; a nonnumeric or prerelease-only version string is rejected instead of guessed.
3. Formal and pilot treatments have three workers; formal and pilot trial counts are already enforced by the model.
4. `budget_matched` multiplier equals `Decimal("1")`; `team_scaled` equals `Decimal("4")`.
5. Binding ID, version, retrieval timestamp, and source SHA equal the registry record. Binding comparison kind equals the record data kind.
6. `assess_baseline` returns A or B. Grade C raises a `ValueError` including every reason.
7. Task identity is exact by IDs or the frozen task proof accepted by Task 4.
8. Return warnings for Grade B, aggregate-only comparison, observed-ex-post budget, and `team_scaled`. Sort and deduplicate warnings.

- [ ] **Step 5: Implement draft loading and atomic manifest build**

```python
def build_manifest(
    draft_path: str | Path,
    records_path: str | Path,
    output_path: str | Path,
) -> tuple[ExperimentManifest, ValidationReport]:
    draft = _load_draft(draft_path)
    baseline = find_baseline(load_registry(records_path), draft.baseline_id)
    binding = BaselineBinding(
        baseline_id=baseline.baseline_id,
        source_version=baseline.source_version,
        retrieved_at=baseline.retrieved_at,
        source_sha256=baseline.source_sha256,
        comparison_kind=(
            ComparisonKind.PAIRED_TASK_LEVEL
            if baseline.data_kind is BaselineDataKind.TASK_LEVEL
            else ComparisonKind.AGGREGATE_EXTERNAL
        ),
    )
    payload = draft.model_dump(exclude={"baseline_id"})
    manifest = ExperimentManifest.model_validate({**payload, "baseline": binding})
    report = validate_manifest_against_baseline(manifest, baseline)
    _atomic_write_manifest(output_path, manifest)
    return manifest, report
```

`_load_draft` mirrors the strict YAML error handling in `load_manifest` but validates `ExperimentDraft`. `_atomic_write_manifest` writes a uniquely named sibling temporary file, calls `write_manifest`, and replaces the output only after successful validation and serialization. On any exception it unlinks only that exact temporary file.

- [ ] **Step 6: Run validation and regression checks**

Run: `uv run pytest tests/eval/test_validation.py tests/eval/test_baseline_registry.py tests/eval/test_manifest.py -q`

Expected: PASS.

Run: `uv run ruff check src/coordination_memory_mcp/eval tests/eval`

Expected: `All checks passed!`

Run: `uv run mypy`

Expected: `Success: no issues found`.

- [ ] **Step 7: Commit the fail-closed manifest builder**

```bash
git add src/coordination_memory_mcp/eval/models.py src/coordination_memory_mcp/eval/validation.py tests/eval/test_validation.py tests/eval/factories.py
git commit -m "feat(eval): validate and build pinned manifests"
```

---

### Task 6: Local `comem eval` CLI, schema export, and repository assets

**Files:**
- Modify: `src/coordination_memory_mcp/cli.py`
- Modify: `tests/test_cli.py`
- Modify: `.gitignore`
- Create: `src/coordination_memory_mcp/eval/cli.py`
- Create: `src/coordination_memory_mcp/eval/schema_export.py`
- Create: `tests/eval/test_cli.py`
- Create: `tests/eval/test_schema_export.py`
- Create: `evals/README.md`
- Create: `evals/profiles/budget-matched.yaml`
- Create: `evals/profiles/team-scaled.yaml`
- Generate: `evals/schemas/baseline-record-v1.json`
- Generate: `evals/schemas/experiment-manifest-v1.json`
- Generate: `evals/schemas/trial-result-v1.json`
- Generate: `evals/schemas/coordination-metrics-v1.json`

**Interfaces:**
- Adds API-free commands `comem eval baseline sync`, `comem eval baseline list`, `comem eval manifest build`, `comem eval validate`, and `comem eval schema export`.
- Produces deterministic JSON on stdout; operational errors go through `argparse.ArgumentParser.error` and exit nonzero.
- Produces checked-in JSON Schema for the four approved stable models.

- [ ] **Step 1: Write failing parser and dispatch tests**

Add `"eval"` to the subcommand tuple in `tests/test_cli.py::test_help_runs`. Create `tests/eval/test_cli.py`:

```python
def test_eval_help_lists_foundation_commands(capsys) -> None:
    with pytest.raises(SystemExit) as exc:
        root_cli.main(["eval", "--help"])
    assert exc.value.code == 0
    output = capsys.readouterr().out
    assert "baseline" in output
    assert "manifest" in output
    assert "validate" in output
    assert "schema" in output


def test_baseline_sync_and_list_emit_machine_readable_json(tmp_path, capsys) -> None:
    source = write_baseline_jsonl(tmp_path, [valid_baseline_record()])
    registry = tmp_path / "registry"
    assert root_cli.main(
        [
            "eval",
            "baseline",
            "sync",
            "--input",
            str(source),
            "--registry-dir",
            str(registry),
        ]
    ) == 0
    sync_output = json.loads(capsys.readouterr().out)
    assert sync_output["source_version"] == "1.1"
    records_path = registry / "1.1" / "records.jsonl"
    assert root_cli.main(
        ["eval", "baseline", "list", "--registry", str(records_path)]
    ) == 0
    listed = json.loads(capsys.readouterr().out)
    assert listed["records"][0]["baseline_id"] == valid_baseline_record().baseline_id


def test_manifest_build_and_validate_emit_same_experiment_id(tmp_path, capsys) -> None:
    draft_path, records_path = write_valid_draft_and_registry(tmp_path)
    output_path = tmp_path / "manifest.yaml"
    assert root_cli.main(
        [
            "eval",
            "manifest",
            "build",
            "--draft",
            str(draft_path),
            "--registry",
            str(records_path),
            "--output",
            str(output_path),
        ]
    ) == 0
    built = json.loads(capsys.readouterr().out)
    assert root_cli.main(
        [
            "eval",
            "validate",
            "--manifest",
            str(output_path),
            "--registry",
            str(records_path),
        ]
    ) == 0
    validated = json.loads(capsys.readouterr().out)
    assert built["experiment_id"] == validated["experiment_id"]
```

Also test required arguments, unknown subcommands, Grade C validation failure, and that no CLI argument is named `--latest`.

- [ ] **Step 2: Run CLI tests and verify RED**

Run: `uv run pytest tests/eval/test_cli.py tests/test_cli.py::test_help_runs -q`

Expected: `test_help_runs` fails because `eval` is absent, or nested eval command collection fails because `eval.cli` is absent.

- [ ] **Step 3: Implement nested argparse configuration**

`src/coordination_memory_mcp/eval/cli.py` exposes:

```python
def configure_parser(
    subparsers: argparse._SubParsersAction[argparse.ArgumentParser],
) -> None:
    eval_parser = subparsers.add_parser(
        "eval",
        help="Build and validate reproducible coding-agent evaluations.",
    )
    commands = eval_parser.add_subparsers(dest="eval_command", required=True)
    _configure_baseline(commands)
    _configure_manifest(commands)
    _configure_validate(commands)
    _configure_schema(commands)


def run(args: argparse.Namespace) -> int:
    handler = getattr(args, "eval_handler", None)
    if handler is None:
        raise ValueError("missing eval command handler")
    payload = handler(args)
    print(json.dumps(payload, sort_keys=True, ensure_ascii=False))
    return 0
```

Each leaf parser stores a pure handler with `set_defaults(eval_handler=...)`. Use these exact flags:

```text
baseline sync  --input PATH --registry-dir DIR
baseline list  --registry RECORDS_JSONL
manifest build --draft PATH --registry RECORDS_JSONL --output PATH
validate       --manifest PATH --registry RECORDS_JSONL
schema export  --output-dir DIR
```

Handlers return these JSON shapes:

```json
{"record_count": 3, "records_path": "path", "source_version": "1.1"}
{"records": [{"baseline_id": "id", "grade": "A", "pass_at_1": 0.5}]}
{"baseline_grade": "A", "experiment_id": "sha256", "manifest_path": "path", "warnings": []}
{"baseline_grade": "A", "experiment_id": "sha256", "valid": true, "warnings": []}
{"schemas": ["path-a", "path-b", "path-c", "path-d"]}
```

The root CLI imports the module as `from coordination_memory_mcp.eval import cli as eval_cli`, calls `eval_cli.configure_parser(sub)` in `build_parser`, and keeps the root parser available in `main`:

```python
def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.command == "eval":
        try:
            return eval_cli.run(args)
        except ValueError as exc:
            parser.error(str(exc))
    if args.command == "serve":
        server.main()
    elif args.command == "dashboard":
        console.serve_console(host=args.host, port=args.port, db=args.db)
    elif args.command == "init":
        _run_init(args.dir, args.tools, args.force)
    elif args.command == "loop":
        db_path = args.db or os.environ.get(
            "COORDINATION_MEMORY_DB",
            loop_runner.DEFAULT_DB_PATH,
        )
        memory = CoordinationMemory(db_path)
        config = LoopConfig(
            workspace_id=args.workspace,
            team_id=args.team,
            adapter=args.adapter,
            poll_interval=args.poll_interval,
            max_concurrent_runs=args.max_concurrent_runs,
            review_nudge_interval=args.review_nudge_interval,
            dry_run=args.dry_run,
            once=args.once,
        )
        result = loop_runner.LoopRunner(memory=memory, config=config).run_once()
        for command in result.commands:
            print(
                f"{command.command_id} {command.command_type} "
                f"{command.assignment_id or '-'}"
            )
    else:
        return 1
    return 0
```

The only behavioral change outside eval is keeping a local `parser` variable; `serve`, `dashboard`, `init`, and `loop` retain their current dispatch behavior.

Do not catch and downgrade validation failures to success. Catch `ValueError` only around the eval dispatch and call the root parser's `error(str(exc))`, which prints an actionable message and exits with code 2.

- [ ] **Step 4: Write failing deterministic schema-export tests**

```python
def test_export_schemas_is_deterministic(tmp_path) -> None:
    first = export_schemas(tmp_path / "first")
    second = export_schemas(tmp_path / "second")
    assert [path.name for path in first] == [
        "baseline-record-v1.json",
        "coordination-metrics-v1.json",
        "experiment-manifest-v1.json",
        "trial-result-v1.json",
    ]
    assert [path.read_bytes() for path in first] == [
        path.read_bytes() for path in second
    ]
    for path in first:
        schema = json.loads(path.read_text(encoding="utf-8"))
        assert schema["additionalProperties"] is False


def test_checked_in_schemas_match_generated_files(tmp_path) -> None:
    generated = export_schemas(tmp_path)
    checked_in = Path("evals/schemas")
    for generated_path in generated:
        assert generated_path.read_bytes() == (
            checked_in / generated_path.name
        ).read_bytes()
```

- [ ] **Step 5: Run schema tests and verify RED**

Run: `uv run pytest tests/eval/test_schema_export.py -q`

Expected: collection fails because `coordination_memory_mcp.eval.schema_export` does not exist.

- [ ] **Step 6: Implement deterministic schema export**

```python
SCHEMA_MODELS = {
    "baseline-record-v1.json": BaselineRecord,
    "coordination-metrics-v1.json": CoordinationMetrics,
    "experiment-manifest-v1.json": ExperimentManifest,
    "trial-result-v1.json": TrialResult,
}


def export_schemas(output_dir: str | Path) -> list[Path]:
    target = Path(output_dir)
    target.mkdir(parents=True, exist_ok=True)
    written: list[Path] = []
    for filename, model_type in sorted(SCHEMA_MODELS.items()):
        path = target / filename
        rendered = json.dumps(
            model_type.model_json_schema(),
            indent=2,
            sort_keys=True,
            ensure_ascii=False,
        ) + "\n"
        path.write_text(rendered, encoding="utf-8")
        written.append(path)
    return written
```

Run: `uv run comem eval schema export --output-dir evals/schemas`

Expected: JSON output lists exactly four schema paths; all four files are created.

Run: `uv run pytest tests/eval/test_schema_export.py -q`

Expected: PASS.

- [ ] **Step 7: Add safe profiles, repository guidance, and artifact ignore rule**

Create `evals/profiles/budget-matched.yaml`:

```yaml
aggregate_multiplier: "1"
basis: observed_ex_post
limit_kind: none
limit_value: null
mode: budget_matched
```

Create `evals/profiles/team-scaled.yaml`:

```yaml
aggregate_multiplier: "4"
basis: observed_ex_post
limit_kind: none
limit_value: null
mode: team_scaled
```

These are conservative ex-post templates, not claims that a hard published limit exists. A future manifest may replace basis/kind/value only with pinned source evidence.

`evals/README.md` documents this local workflow:

```text
1. Prepare and review an Artificial Analysis v1.1 BaselineRecord JSONL snapshot.
2. Import it with `comem eval baseline sync`.
3. Select a Grade A/B record; copy a budget profile into an explicit draft.
4. Build an immutable manifest with `comem eval manifest build`.
5. Validate the saved manifest before any later-phase run command.
```

It also states that Phase 1 performs no benchmark execution, raw artifacts live under `evals/artifacts/`, aggregate-only baselines do not support paired confidence intervals, and `team_scaled` does not support same-budget uplift language.

Append this exact root-relative ignore rule to `.gitignore`:

```gitignore
evals/artifacts/
```

- [ ] **Step 8: Run focused and full verification**

Run: `uv run pytest tests/eval tests/test_cli.py -q`

Expected: PASS.

Run: `uv run ruff check .`

Expected: `All checks passed!`

Run: `uv run mypy`

Expected: `Success: no issues found`.

Run: `uv run pytest -q`

Expected: PASS with no paid model calls, Docker use, or network access.

Run: `git diff --check`

Expected: no output.

- [ ] **Step 9: Commit the Phase 1 operator surface**

```bash
git add .gitignore src/coordination_memory_mcp/cli.py src/coordination_memory_mcp/eval/cli.py src/coordination_memory_mcp/eval/schema_export.py tests/test_cli.py tests/eval/test_cli.py tests/eval/test_schema_export.py evals/README.md evals/profiles/budget-matched.yaml evals/profiles/team-scaled.yaml evals/schemas
git commit -m "feat(eval): expose reproducible evaluation foundation"
```

---

## Phase 1 Completion Gate

- [ ] All six task commits exist and contain only their declared files.
- [ ] `uv run pytest -q`, `uv run ruff check .`, and `uv run mypy` pass.
- [ ] Re-exporting schemas produces a clean Git diff.
- [ ] Re-importing an identical v1.1 baseline is idempotent; altered v1.1 content is rejected.
- [ ] The same manifest always yields the same experiment ID; changing one pinned input changes it.
- [ ] Grade C, moving aliases, runner/workspace mismatches, and wrong profile multipliers fail before an output manifest is written.
- [ ] `team_scaled` validates only with capability-frontier wording and `usable_for_uplift=False`.
- [ ] No implementation path reads network credentials, starts a runner, or invokes an agent.
- [ ] `evals/artifacts/` is ignored while schemas, profiles, baseline metadata, and manifests remain trackable.
- [ ] The next plan, `2026-07-19-comem-evaluation-trial-runtime.md`, is not authored until this gate is reviewed and accepted.
