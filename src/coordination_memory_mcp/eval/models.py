"""Strict, immutable models that describe an evaluation experiment's inputs."""

from __future__ import annotations

import re
from collections.abc import Mapping
from datetime import UTC, datetime
from decimal import Decimal, InvalidOperation
from enum import StrEnum
from math import isfinite
from pathlib import PurePosixPath
from types import MappingProxyType
from typing import Annotated, Literal

from pydantic import (
    BaseModel,
    BeforeValidator,
    ConfigDict,
    Field,
    PlainSerializer,
    WithJsonSchema,
    field_serializer,
    field_validator,
    model_validator,
)

Sha256 = Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")]
GitCommit = Annotated[str, Field(pattern=r"^(?:[0-9a-f]{40}|[0-9a-f]{64})$")]
_POSITIVE_DECIMAL_PATTERN = (
    r"^(?:[1-9][0-9]*|0\.[0-9]*[1-9]|[1-9][0-9]*\.[0-9]*[1-9])$"
)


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


class StrictModel(BaseModel):
    """Base model which disallows unknown fields and mutation."""

    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)


def _strip_nonblank(value: str) -> str:
    stripped = value.strip()
    if not stripped:
        raise ValueError("must not be blank")
    return stripped


def _canonicalize_entries(values: tuple[str, ...], field_name: str) -> tuple[str, ...]:
    entries = tuple(_strip_nonblank(value) for value in values)
    if len(set(entries)) != len(entries):
        raise ValueError(f"{field_name} must be unique")
    return tuple(sorted(entries))


def _parse_enum(value: object, enum_type: type[StrEnum]) -> object:
    if isinstance(value, str):
        return enum_type(value)
    return value


def _parse_collection(value: object) -> object:
    if isinstance(value, list):
        return tuple(value)
    return value


def _decimal_wire(value: Decimal) -> str:
    normalized = value.normalize()
    rendered = format(normalized, "f")
    return "0" if normalized == 0 else rendered


def _parse_canonical_decimal(value: object) -> Decimal:
    if isinstance(value, Decimal):
        parsed = value
    elif isinstance(value, str):
        try:
            parsed = Decimal(value)
        except (InvalidOperation, ValueError) as exc:
            raise ValueError("value must be a valid decimal string") from exc
        if parsed.is_finite() and value != _decimal_wire(parsed):
            raise ValueError("value must use the canonical decimal string format")
    else:
        raise ValueError("value must use the canonical decimal string format")
    if not parsed.is_finite():
        raise ValueError("value must be a finite valid decimal string")
    return parsed.normalize()


CanonicalDecimal = Annotated[
    Decimal,
    BeforeValidator(_parse_canonical_decimal),
    PlainSerializer(_decimal_wire, return_type=str, when_used="json"),
    WithJsonSchema({"type": "string", "pattern": _POSITIVE_DECIMAL_PATTERN}),
]


def _parse_datetime(value: object, field_name: str) -> object:
    if isinstance(value, str):
        try:
            value = datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError as exc:
            raise ValueError(f"{field_name} must be an ISO-8601 timestamp") from exc
    if isinstance(value, datetime):
        return _timezone_aware(value, field_name).astimezone(UTC)
    return value


class AgentConfig(StrictModel):
    product: AgentProduct
    agent_version: str
    package_sha256: Sha256
    model: str
    effort: str
    provider: str

    @field_validator("product", mode="before")
    @classmethod
    def parse_product(cls, value: object) -> object:
        return _parse_enum(value, AgentProduct)

    @field_validator("agent_version", "model", "effort", "provider")
    @classmethod
    def validate_text(cls, value: str) -> str:
        return _strip_nonblank(value)


class BenchmarkRef(StrictModel):
    name: BenchmarkName
    version: str
    task_ids: tuple[str, ...]
    task_count: int = Field(gt=0)
    task_revision_or_commit: str
    task_manifest_sha256: Sha256

    @field_validator("name", mode="before")
    @classmethod
    def parse_name(cls, value: object) -> object:
        return _parse_enum(value, BenchmarkName)

    @field_validator("task_ids", mode="before")
    @classmethod
    def parse_task_ids(cls, value: object) -> object:
        return _parse_collection(value)

    @field_validator("version", "task_revision_or_commit")
    @classmethod
    def validate_text(cls, value: str) -> str:
        return _strip_nonblank(value)

    @field_validator("task_ids")
    @classmethod
    def validate_task_ids(cls, values: tuple[str, ...]) -> tuple[str, ...]:
        return _canonicalize_entries(values, "task_ids")

    @model_validator(mode="after")
    def validate_task_count(self) -> BenchmarkRef:
        if self.task_count != len(self.task_ids):
            raise ValueError("task_count must equal len(task_ids)")
        return self


class RunnerConfig(StrictModel):
    name: RunnerName
    version: str
    image_digest: Sha256
    verifier_digest: Sha256

    @field_validator("name", mode="before")
    @classmethod
    def parse_name(cls, value: object) -> object:
        return _parse_enum(value, RunnerName)

    @field_validator("version")
    @classmethod
    def validate_text(cls, value: str) -> str:
        return _strip_nonblank(value)


class ResourcePolicy(StrictModel):
    wall_time_seconds: int = Field(gt=0)
    cpu_cores: int = Field(gt=0)
    memory_mb: int = Field(gt=0)
    network_policy: NetworkPolicy
    network_allowlist: tuple[str, ...] = ()

    @field_validator("network_policy", mode="before")
    @classmethod
    def parse_network_policy(cls, value: object) -> object:
        return _parse_enum(value, NetworkPolicy)

    @field_validator("network_allowlist", mode="before")
    @classmethod
    def parse_network_allowlist(cls, value: object) -> object:
        return _parse_collection(value)

    @field_validator("network_allowlist")
    @classmethod
    def validate_network_allowlist(cls, values: tuple[str, ...]) -> tuple[str, ...]:
        entries = tuple(_strip_nonblank(value).casefold() for value in values)
        if len(set(entries)) != len(entries):
            raise ValueError(
                "network_allowlist must be unique after case-insensitive normalization"
            )
        return tuple(sorted(entries))

    @model_validator(mode="after")
    def validate_network_policy(self) -> ResourcePolicy:
        if self.network_policy is NetworkPolicy.DENIED and self.network_allowlist:
            raise ValueError("denied network policy requires an empty network_allowlist")
        return self


class BudgetConfig(StrictModel):
    mode: BudgetMode
    basis: BudgetBasis
    limit_kind: LimitKind
    limit_value: CanonicalDecimal | None
    aggregate_multiplier: CanonicalDecimal = Field(gt=0)

    @field_validator("mode", mode="before")
    @classmethod
    def parse_mode(cls, value: object) -> object:
        return _parse_enum(value, BudgetMode)

    @field_validator("basis", mode="before")
    @classmethod
    def parse_basis(cls, value: object) -> object:
        return _parse_enum(value, BudgetBasis)

    @field_validator("limit_kind", mode="before")
    @classmethod
    def parse_limit_kind(cls, value: object) -> object:
        return _parse_enum(value, LimitKind)

    @model_validator(mode="after")
    def validate_limit(self) -> BudgetConfig:
        if self.basis is BudgetBasis.OBSERVED_EX_POST:
            if self.limit_kind is not LimitKind.NONE or self.limit_value is not None:
                raise ValueError("observed_ex_post requires limit kind none and no value")
        elif self.limit_kind is LimitKind.NONE or self.limit_value is None or self.limit_value <= 0:
            raise ValueError("hard or estimated budgets require a positive token or cost limit")
        return self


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

    @field_validator("workspace_mode", mode="before")
    @classmethod
    def parse_workspace_mode(cls, value: object) -> object:
        return _parse_enum(value, WorkspaceMode)

    @model_validator(mode="after")
    def validate_lease_timing(self) -> TreatmentConfig:
        if self.lease_ttl_seconds <= self.heartbeat_seconds:
            raise ValueError("lease TTL must exceed heartbeat seconds")
        if self.lease_grace_seconds > self.lease_ttl_seconds:
            raise ValueError("lease grace must not exceed lease TTL")
        return self


class BaselineBinding(StrictModel):
    baseline_id: str
    source_version: str
    retrieved_at: datetime
    source_sha256: Sha256
    comparison_kind: ComparisonKind

    @field_validator("comparison_kind", mode="before")
    @classmethod
    def parse_comparison_kind(cls, value: object) -> object:
        return _parse_enum(value, ComparisonKind)

    @field_validator("retrieved_at", mode="before")
    @classmethod
    def parse_retrieved_at(cls, value: object) -> object:
        return _parse_datetime(value, "retrieved_at")

    @field_validator("baseline_id", "source_version")
    @classmethod
    def validate_text(cls, value: str) -> str:
        return _strip_nonblank(value)

    @field_validator("retrieved_at")
    @classmethod
    def validate_retrieved_at(cls, value: datetime) -> datetime:
        return _timezone_aware(value, "retrieved_at").astimezone(UTC)


class ExperimentInputs(StrictModel):
    schema_version: Literal[1] = 1
    cohort: CohortKind
    created_at: datetime

    @field_validator("created_at", mode="before")
    @classmethod
    def parse_created_at(cls, value: object) -> object:
        return _parse_datetime(value, "created_at")

    agent: AgentConfig
    benchmark: BenchmarkRef
    runner: RunnerConfig
    resource_policy: ResourcePolicy
    budget: BudgetConfig
    treatment: TreatmentConfig
    trials_per_task: int = Field(ge=1, le=3)
    trial_count: int = Field(gt=0)
    pricing_snapshot_sha256: Sha256

    @field_validator("cohort", mode="before")
    @classmethod
    def parse_cohort(cls, value: object) -> object:
        return _parse_enum(value, CohortKind)

    @field_validator("created_at")
    @classmethod
    def validate_created_at(cls, value: datetime) -> datetime:
        return _timezone_aware(value, "created_at").astimezone(UTC)

    @model_validator(mode="after")
    def validate_trials(self) -> ExperimentInputs:
        if self.trial_count != self.benchmark.task_count * self.trials_per_task:
            raise ValueError("trial_count must equal task_count * trials_per_task")
        if self.cohort in (CohortKind.PILOT, CohortKind.FORMAL) and self.trials_per_task != 3:
            raise ValueError("pilot and formal cohorts require exactly three trials")
        return self


class ExperimentDraft(ExperimentInputs):
    baseline_id: str

    @field_validator("baseline_id")
    @classmethod
    def validate_baseline_id(cls, value: str) -> str:
        return _strip_nonblank(value)


class ExperimentManifest(ExperimentInputs):
    baseline: BaselineBinding


def _timezone_aware(value: datetime, field_name: str) -> datetime:
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError(f"{field_name} must be timezone-aware")
    return value


def _ratio(numerator: float | int, denominator: float | int) -> float | None:
    if denominator == 0:
        return None
    return numerator / denominator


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
    limit_value: CanonicalDecimal | None
    pass_at_1: float = Field(ge=0, le=1)
    tokens_per_task: float | None = Field(default=None, ge=0)
    cost_per_task: float | None = Field(default=None, ge=0)
    time_per_task_seconds: float | None = Field(default=None, ge=0)
    source_url: str
    source_sha256: Sha256
    comparability_grade: ComparabilityGrade
    data_kind: BaselineDataKind
    task_scores: Mapping[str, float] | None

    @field_validator("retrieved_at", mode="before")
    @classmethod
    def parse_retrieved_at(cls, value: object) -> object:
        return _parse_datetime(value, "retrieved_at")

    @field_validator("agent", mode="before")
    @classmethod
    def parse_agent(cls, value: object) -> object:
        return _parse_enum(value, AgentProduct)

    @field_validator("benchmark", mode="before")
    @classmethod
    def parse_benchmark(cls, value: object) -> object:
        return _parse_enum(value, BenchmarkName)

    @field_validator("runner", mode="before")
    @classmethod
    def parse_runner(cls, value: object) -> object:
        return _parse_enum(value, RunnerName)

    @field_validator("budget_basis", mode="before")
    @classmethod
    def parse_budget_basis(cls, value: object) -> object:
        return _parse_enum(value, BudgetBasis)

    @field_validator("limit_kind", mode="before")
    @classmethod
    def parse_limit_kind(cls, value: object) -> object:
        return _parse_enum(value, LimitKind)

    @field_validator("comparability_grade", mode="before")
    @classmethod
    def parse_comparability_grade(cls, value: object) -> object:
        return _parse_enum(value, ComparabilityGrade)

    @field_validator("data_kind", mode="before")
    @classmethod
    def parse_data_kind(cls, value: object) -> object:
        return _parse_enum(value, BaselineDataKind)

    @field_validator("task_ids", mode="before")
    @classmethod
    def parse_task_ids(cls, value: object) -> object:
        return _parse_collection(value)

    @field_validator(
        "baseline_id",
        "source_version",
        "model",
        "effort",
        "benchmark_version",
        "source_url",
    )
    @classmethod
    def validate_required_text(cls, value: str) -> str:
        return _strip_nonblank(value)

    @field_validator("agent_version", "task_revision_or_commit", "runner_version")
    @classmethod
    def validate_optional_text(cls, value: str | None) -> str | None:
        return None if value is None else _strip_nonblank(value)

    @field_validator("retrieved_at")
    @classmethod
    def validate_retrieved_at(cls, value: datetime) -> datetime:
        return _timezone_aware(value, "retrieved_at").astimezone(UTC)

    @field_validator("task_ids")
    @classmethod
    def validate_task_ids(cls, value: tuple[str, ...] | None) -> tuple[str, ...] | None:
        return None if value is None else _canonicalize_entries(value, "task_ids")

    @field_validator("task_scores")
    @classmethod
    def validate_task_scores(
        cls, value: Mapping[str, float] | None
    ) -> Mapping[str, float] | None:
        if value is None:
            return None
        validated: dict[str, float] = {}
        for task_id, score in value.items():
            task_key = _strip_nonblank(task_id)
            if task_key in validated:
                raise ValueError("task_scores keys must be unique after normalization")
            if not isfinite(score) or not 0 <= score <= 1:
                raise ValueError("task_scores values must be finite and in [0, 1]")
            validated[task_key] = score
        return MappingProxyType(validated)

    @field_serializer("task_scores")
    def serialize_task_scores(
        self, value: Mapping[str, float] | None
    ) -> dict[str, float] | None:
        return None if value is None else dict(value)

    @model_validator(mode="after")
    def validate_baseline(self) -> BaselineRecord:
        if self.task_ids is not None and len(self.task_ids) != self.task_count:
            raise ValueError("task_count must equal len(task_ids)")
        if self.data_kind is BaselineDataKind.TASK_LEVEL:
            if self.task_ids is None or self.task_scores is None:
                raise ValueError("task-level records require task_ids and task_scores")
            if set(self.task_scores) != set(self.task_ids):
                raise ValueError("task_scores keys must exactly match task_ids")
        elif self.task_scores is not None:
            raise ValueError("aggregate-only records require task_scores=None")
        if not self.source_url.startswith("https://"):
            raise ValueError("source_url must start with https://")
        metadata = (self.budget_basis, self.limit_kind, self.limit_value)
        if any(value is not None for value in metadata):
            if self.budget_basis is None or self.limit_kind is None:
                raise ValueError("budget metadata requires basis and limit kind")
            if self.budget_basis is BudgetBasis.OBSERVED_EX_POST:
                if self.limit_kind is not LimitKind.NONE or self.limit_value is not None:
                    raise ValueError("observed_ex_post requires limit kind none and no value")
            elif (
                self.limit_kind is LimitKind.NONE
                or self.limit_value is None
                or self.limit_value <= 0
            ):
                raise ValueError("hard or estimated budgets require a positive token or cost limit")
        return self


class BaselineSnapshot(StrictModel):
    schema_version: Literal[1] = 1
    source_version: str
    retrieved_at: datetime
    input_sha256: Sha256
    records_sha256: Sha256
    record_count: int = Field(gt=0)

    @field_validator("retrieved_at", mode="before")
    @classmethod
    def parse_retrieved_at(cls, value: object) -> object:
        return _parse_datetime(value, "retrieved_at")

    @field_validator("source_version")
    @classmethod
    def validate_source_version(cls, value: str) -> str:
        return _strip_nonblank(value)

    @field_validator("retrieved_at")
    @classmethod
    def validate_retrieved_at(cls, value: datetime) -> datetime:
        return _timezone_aware(value, "retrieved_at").astimezone(UTC)


class BaselineMatch(StrictModel):
    baseline_id: str
    grade: ComparabilityGrade
    usable_for_uplift: bool
    comparison_kind: ComparisonKind
    exact_task_intersection: tuple[str, ...]
    reasons: tuple[str, ...]
    permitted_conclusion: str

    @field_validator("grade", mode="before")
    @classmethod
    def parse_grade(cls, value: object) -> object:
        return _parse_enum(value, ComparabilityGrade)

    @field_validator("comparison_kind", mode="before")
    @classmethod
    def parse_comparison_kind(cls, value: object) -> object:
        return _parse_enum(value, ComparisonKind)

    @field_validator("exact_task_intersection", "reasons", mode="before")
    @classmethod
    def parse_collections(cls, value: object) -> object:
        return _parse_collection(value)

    @field_validator("baseline_id", "permitted_conclusion")
    @classmethod
    def validate_text(cls, value: str) -> str:
        return _strip_nonblank(value)

    @field_validator("exact_task_intersection", "reasons")
    @classmethod
    def validate_entries(cls, value: tuple[str, ...]) -> tuple[str, ...]:
        return _canonicalize_entries(value, "entries")


class ValidationReport(StrictModel):
    """Result of validating a fully pinned experiment manifest."""

    schema_version: Literal[1] = 1
    experiment_id: Sha256
    baseline_match: BaselineMatch
    task_count: int = Field(gt=0)
    warnings: tuple[str, ...]

    @field_validator("warnings", mode="before")
    @classmethod
    def parse_warnings(cls, value: object) -> object:
        return _parse_collection(value)

    @field_validator("warnings")
    @classmethod
    def validate_warnings(cls, value: tuple[str, ...]) -> tuple[str, ...]:
        return _canonicalize_entries(value, "warnings")


class TokenUsage(StrictModel):
    input_tokens: int = Field(ge=0)
    cached_input_tokens: int = Field(ge=0)
    output_tokens: int = Field(ge=0)
    total_tokens: int = Field(ge=0)

    @model_validator(mode="after")
    def validate_usage(self) -> TokenUsage:
        if self.cached_input_tokens > self.input_tokens:
            raise ValueError("cached input tokens must not exceed input tokens")
        if self.total_tokens != self.input_tokens + self.output_tokens:
            raise ValueError("total tokens must equal input plus output tokens")
        return self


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

    @field_validator(
        "claim_latency_seconds", "overlapping_worker_paths", "rejection_reasons", mode="before"
    )
    @classmethod
    def parse_collections(cls, value: object) -> object:
        return _parse_collection(value)

    @field_validator("claim_latency_seconds")
    @classmethod
    def validate_claim_latencies(cls, value: tuple[float, ...]) -> tuple[float, ...]:
        if any(not isfinite(latency) or latency < 0 for latency in value):
            raise ValueError("claim latencies must be finite and non-negative")
        return value

    @model_validator(mode="after")
    def validate_counts(self) -> CoordinationMetrics:
        pairs = (
            (self.activated_worker_slots, self.available_worker_slots, "activated worker slots"),
            (self.accepted_handoffs, self.handoffs_total, "accepted handoffs"),
            (self.worker_commits_in_final, self.worker_commits_total, "worker commits in final"),
            (self.tagged_coordination_tokens, self.all_agent_tokens, "tagged coordination tokens"),
            (self.integrator_wait_seconds, self.team_wall_seconds, "integrator wait time"),
            (self.critical_path_seconds, self.agent_compute_seconds, "critical-path time"),
        )
        for numerator, denominator, name in pairs:
            if numerator > denominator:
                raise ValueError(f"{name} must not exceed its denominator")
        return self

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
    official_reward_fields: Mapping[str, float]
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

    @field_validator("benchmark", mode="before")
    @classmethod
    def parse_benchmark(cls, value: object) -> object:
        return _parse_enum(value, BenchmarkName)

    @field_validator("agent", mode="before")
    @classmethod
    def parse_agent(cls, value: object) -> object:
        return _parse_enum(value, AgentProduct)

    @field_validator("profile", mode="before")
    @classmethod
    def parse_profile(cls, value: object) -> object:
        return _parse_enum(value, BudgetMode)

    @field_validator("status", mode="before")
    @classmethod
    def parse_status(cls, value: object) -> object:
        return _parse_enum(value, TrialStatus)

    @field_validator("failure_category", mode="before")
    @classmethod
    def parse_failure_category(cls, value: object) -> object:
        return _parse_enum(value, FailureCategory)

    @field_validator("task_id")
    @classmethod
    def validate_task_id(cls, value: str) -> str:
        return _strip_nonblank(value)

    @field_validator("started_at", "completed_at", mode="before")
    @classmethod
    def parse_timestamps(cls, value: object) -> object:
        return _parse_datetime(value, "timestamp")

    @field_validator("started_at", "completed_at")
    @classmethod
    def validate_timestamps(cls, value: datetime | None) -> datetime | None:
        return None if value is None else _timezone_aware(value, "timestamp").astimezone(UTC)

    @field_validator("official_reward_fields")
    @classmethod
    def validate_reward_fields(cls, value: Mapping[str, float]) -> Mapping[str, float]:
        validated: dict[str, float] = {}
        for field_name, reward in value.items():
            name = _strip_nonblank(field_name)
            if name in validated:
                raise ValueError(
                    "official_reward_fields keys must be unique after normalization"
                )
            if not isfinite(reward) or not 0 <= reward <= 1:
                raise ValueError("official reward-field values must be finite and in [0, 1]")
            validated[name] = reward
        return MappingProxyType(validated)

    @field_serializer("official_reward_fields")
    def serialize_reward_fields(self, value: Mapping[str, float]) -> dict[str, float]:
        return dict(value)

    @field_validator("artifact_root")
    @classmethod
    def validate_artifact_root(cls, value: str | None) -> str | None:
        if value is None:
            return None
        root = _strip_nonblank(value)
        if "\\" in root or re.match(r"^[A-Za-z]:", root):
            raise ValueError("artifact_root must use relative POSIX syntax")
        path = PurePosixPath(root)
        if path.is_absolute() or ".." in path.parts or path == PurePosixPath("."):
            raise ValueError(
                "artifact_root must be a non-dot relative POSIX path without '..'"
            )
        return path.as_posix()

    @model_validator(mode="after")
    def validate_trial(self) -> TrialResult:
        if (
            self.started_at is not None
            and self.completed_at is not None
            and self.completed_at < self.started_at
        ):
            raise ValueError("completion cannot precede start")
        if self.status is TrialStatus.COMPLETED:
            if self.started_at is None or self.completed_at is None or self.official_reward is None:
                raise ValueError("completed trial requires start, completion, and official reward")
        elif self.status is TrialStatus.INVALID_INFRASTRUCTURE:
            if self.started_at is None or self.completed_at is None:
                raise ValueError("invalid infrastructure trial requires start and completion")
            if self.official_reward is not None:
                raise ValueError("invalid infrastructure trial must not have an official reward")
            if self.failure_category not in (
                FailureCategory.INFRASTRUCTURE_ERROR,
                FailureCategory.VERIFIER_ERROR,
            ):
                raise ValueError(
                    "invalid infrastructure trial requires infrastructure or verifier error"
                )
        elif any(
            value is not None
            for value in (
                self.completed_at,
                self.official_reward,
                self.failure_category,
                self.artifact_sha256,
                self.verifier_output_sha256,
            )
        ):
            raise ValueError(
                "non-final states must not have completion, reward, failure, or verifier artifacts"
            )
        return self
