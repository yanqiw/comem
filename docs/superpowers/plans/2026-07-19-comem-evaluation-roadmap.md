# Comem Coding Agent Evaluation Implementation Roadmap

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Deliver the approved comem coding-agent evaluation framework through independently testable phases, from immutable data contracts to a full DeepSWE and Terminal-Bench pilot.

**Architecture:** Keep one backend-neutral `ComemTrialRuntime` at the center. Build immutable evaluation inputs first, then the API-free trial runtime, then Pier/DeepSWE integration, product adapters, Harbor/Terminal-Bench integration, and finally statistical reporting and the preregistered pilot. Each phase exposes stable interfaces consumed by the next phase and receives its own detailed execution plan before code changes begin.

**Tech Stack:** Python 3.11+, Pydantic 2, PyYAML, SQLite, pytest, Ruff, mypy, Harbor, Pier, Docker-compatible task environments, Codex CLI, Claude Code, OpenCode.

## Global Constraints

- The approved design is `docs/superpowers/specs/2026-07-19-comem-coding-agent-evaluation-design.md`.
- DeepSWE v1.1 is the primary benchmark; Terminal-Bench 2.1 is secondary.
- Pier >= 0.3.0 runs DeepSWE; Harbor runs Terminal-Bench.
- Artificial Analysis v1.1 is a pinned external-baseline cohort; moving `latest` data is forbidden.
- External baselines support external uplift claims, not strict causal claims.
- Official benchmark verifiers are the sole source of task reward.
- Baseline data, reference solutions, hidden tests, and other trials' artifacts never enter an agent environment.
- Every formal task has three independent trials; task is the statistical unit.
- The primary treatment is one integrator plus three worker slots using the same agent product, model, effort, and CLI version.
- `budget_matched` and `team_scaled` are separate cohorts and are never merged into one headline score.
- Human intervention and cross-task memory are prohibited during benchmark trials.
- Paid model calls are excluded from normal CI.
- All production behavior is developed test-first and committed in independently reviewable increments.

---

## Phase map

| Phase | Detailed plan | Independently testable deliverable | Exit gate |
|---|---|---|---|
| 1. Evaluation foundation | `docs/superpowers/plans/2026-07-19-comem-evaluation-foundation.md` | Versioned schemas, baseline registry, deterministic manifests and IDs, `comem eval` validation CLI | Unit tests, schema snapshots, Ruff, mypy, full Python suite pass |
| 2. Trial runtime | `docs/superpowers/plans/2026-07-19-comem-evaluation-trial-runtime.md` | Fake-agent `ComemTrialRuntime`, process supervision, budgets, deadlines, stable trial state and artifact collection | API-free success/failure/fault-injection fixtures pass |
| 3. DeepSWE vertical slice | `docs/superpowers/plans/2026-07-19-comem-evaluation-deepswe.md` | Pier wrapper, isolated verifier contract, Git worktree driver, Codex one-integrator/one-worker task | One public task travels from instruction to pristine verifier with no leakage |
| 4. Full topology and products | `docs/superpowers/plans/2026-07-19-comem-evaluation-agent-adapters.md` | One-integrator/three-worker protocol plus pinned Codex, Claude Code, and OpenCode headless adapters | Fake contract suite and one explicitly invoked paid smoke task per backend pass |
| 5. Terminal-Bench integration | `docs/superpowers/plans/2026-07-19-comem-evaluation-terminal-bench.md` | Harbor installed-agent wrapper, `shared_integrator` workspace, service/process cleanup, reward normalization | Oracle contract and two API-free fixture tasks pass |
| 6. Metrics and pilot | `docs/superpowers/plans/2026-07-19-comem-evaluation-reporting-pilot.md` | Task-cluster bootstrap, cost/latency/coordination reports, failure taxonomy, 180-trial pilot manifest | Data-quality report passes preregistered gates before any full run |

## Interface contracts between phases

### Foundation produces

```python
class BaselineRecord(BaseModel):
    """Immutable imported product-level baseline record."""

class ExperimentManifest(BaseModel):
    """Immutable inputs for one evaluation cohort."""

class TrialResult(BaseModel):
    """Official outcome and provenance for one logical trial."""

class CoordinationMetrics(BaseModel):
    """Raw counters and durations used to derive coordination rates."""

def experiment_id(manifest: ExperimentManifest) -> str:
    raise NotImplementedError

def trial_id(
    *,
    experiment_id: str,
    benchmark: str,
    task_id: str,
    agent: str,
    profile: str,
    trial_index: int,
) -> str:
    raise NotImplementedError

def assess_baseline(
    record: BaselineRecord,
    manifest: ExperimentManifest,
) -> BaselineMatch:
    raise NotImplementedError
```

Later phases must consume these types without redefining manifest fields or identifier rules.

### Trial runtime produces

```python
class AgentAdapter(Protocol):
    async def install(self, context: AgentInstallContext) -> None:
        raise NotImplementedError

    async def run(self, request: AgentRunRequest) -> AgentRunResult:
        raise NotImplementedError

    async def terminate(self, grace_seconds: float) -> None:
        raise NotImplementedError

class ComemTrialRuntime:
    async def run(
        self,
        manifest: ExperimentManifest,
        task: TaskInput,
    ) -> TrialResult:
        raise NotImplementedError
```

Runner and product phases implement adapters around these protocols. They do not own the
coordination state machine.

### Runner phases produce

```python
def normalize_runner_result(
    *, manifest: ExperimentManifest, task_id: str, runner_artifacts: Path
) -> TrialResult:
    raise NotImplementedError
```

DeepSWE and Terminal-Bench normalization must preserve official rewards and verifier outputs.

### Reporting consumes

```python
def summarize_experiment(
    manifest: ExperimentManifest,
    trials: Sequence[TrialResult],
    baseline: BaselineRecord,
) -> ExperimentSummary:
    raise NotImplementedError
```

Reporting code is read-only with respect to raw trial artifacts.

## Sequencing rules

1. Complete and review each phase exit gate before authoring or executing the next detailed plan.
2. Do not install Harbor, Pier, or paid coding-agent dependencies during Phase 1.
3. Do not use a real benchmark until fake-agent failure modes pass in Phase 2.
4. Do not add Claude Code or OpenCode until the Codex + DeepSWE vertical slice proves the shared runtime contract.
5. Do not run the 180-trial pilot until metering parity and task isolation tests pass for all three products.
6. Do not run a full benchmark cohort until the pilot report passes the approved data-quality gates.

## Roadmap completion criteria

- All six phase exit gates pass.
- The formal manifest uses a Grade A or B baseline and an exact task intersection.
- DeepSWE `budget_matched` can run three products for three independent trials per task.
- Terminal-Bench can run the same products without shared-state corruption.
- Every aggregate result links back to immutable manifests and checksummed trial artifacts.
- The final report uses only approved external-uplift language unless a same-environment control is later added.
