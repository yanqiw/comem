"""Strict, immutable models that describe an evaluation experiment's inputs."""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from enum import StrEnum
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

Sha256 = Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")]
GitCommit = Annotated[str, Field(pattern=r"^(?:[0-9a-f]{40}|[0-9a-f]{64})$")]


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
        return _canonicalize_entries(values, "network_allowlist")


class BudgetConfig(StrictModel):
    mode: BudgetMode
    basis: BudgetBasis
    limit_kind: LimitKind
    limit_value: Decimal | None
    aggregate_multiplier: Decimal = Field(gt=0)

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

    @field_validator("baseline_id", "source_version")
    @classmethod
    def validate_text(cls, value: str) -> str:
        return _strip_nonblank(value)

    @field_validator("retrieved_at")
    @classmethod
    def validate_retrieved_at(cls, value: datetime) -> datetime:
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("retrieved_at must be timezone-aware")
        return value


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

    @field_validator("cohort", mode="before")
    @classmethod
    def parse_cohort(cls, value: object) -> object:
        return _parse_enum(value, CohortKind)

    @field_validator("created_at")
    @classmethod
    def validate_created_at(cls, value: datetime) -> datetime:
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("created_at must be timezone-aware")
        return value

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
