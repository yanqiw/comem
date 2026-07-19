# Comem Coding Agent Evaluation Framework Design

- **Date:** 2026-07-19
- **Status:** Approved
- **Scope:** Design only; implementation is deferred to a separate plan
- **Primary benchmark:** DeepSWE v1.1
- **Secondary benchmark:** Terminal-Bench 2.1
- **Runner family:** Harbor, with Pier for DeepSWE's Harbor-compatible isolated-verifier workflow
- **External product baseline:** Artificial Analysis Coding Agent Index v1.1 cohort

## 1. Decision summary

Build a product-level evaluation framework that measures whether Codex CLI, Claude Code,
and OpenCode complete complex engineering tasks more successfully when coordinated through
comem.

The design uses:

1. DeepSWE v1.1 as the primary long-horizon software-engineering benchmark.
2. Terminal-Bench 2.1 as a secondary benchmark for terminal workflows, planning, iteration,
   and tool coordination.
3. Harbor as the common agent-evaluation interface and Terminal-Bench runner.
4. Pier as the Harbor-compatible DeepSWE runtime required for separate verifier containers
   and per-agent network allowlists.
5. Artificial Analysis product-level results as the no-comem external baselines.
6. A custom installed agent that exposes a fixed comem team as one benchmark agent.

The framework will not fork Harbor, modify benchmark verifiers, expose hidden tests, or
claim strict causality from an external baseline alone.

## 2. Motivation

The target question is not whether one underlying model can generate a patch. It is:

> For a fixed coding-agent product, model, effort setting, benchmark version, and resource
> policy, does a comem-coordinated team outperform the corresponding published product-level
> baseline on complex programming tasks?

SWE-bench remains methodologically relevant, but it is not sufficient for this goal:

- Many published SWE-bench numbers measure a model inside a special scaffold rather than the
  complete Codex CLI, Claude Code, or OpenCode product.
- SWE-bench Verified is saturated and has contamination and task-quality concerns.
- OpenAI's July 2026 audit estimates that roughly 30% of SWE-Bench Pro tasks are broken, so
  SWE-Bench Pro must not be the primary benchmark for this project.
- The task needs product-level public baselines so that the project does not need to rerun a
  full no-comem arm before obtaining a useful comparison.

The selected stack has direct industry support:

- OpenAI has publicly reported Terminal-Bench results produced with Codex CLI in the Harbor
  harness.
- Anthropic describes Claude Code as an agent harness, identifies Harbor as an open-source
  framework for containerized agent evaluations, and notes that Terminal-Bench is distributed
  through the Harbor registry.
- Artificial Analysis publishes agent-, model-, and setting-specific coding-agent results,
  including success, cost, token use, and execution time.
- DeepSWE uses Harbor task format and program-based verifiers for original long-horizon tasks.

## 3. Goals and non-goals

### 3.1 Goals

- Evaluate complete Codex CLI, Claude Code, and OpenCode configurations.
- Preserve official benchmark instructions, environments, and verifiers.
- Use public baselines without silently treating incomparable configurations as equivalent.
- Measure capability, cost, latency, reliability, and coordination behavior.
- Produce reproducible manifests, complete trial artifacts, and auditable reports.
- Support local smoke tests and large parallel benchmark runs.
- Separate same-budget efficiency from team-scaled capability.

### 3.2 Non-goals for the MVP

- Strict causal attribution without a same-environment no-comem control.
- A custom benchmark task generator.
- Cross-task persistent memory or learning.
- Human intervention during benchmark trials.
- Dynamic model routing or stronger integrator models.
- Automatic prompt optimization after seeing benchmark results.
- A web dashboard.
- Automatic public leaderboard submission.
- Modification of DeepSWE or Terminal-Bench verifier logic.

## 4. Evaluation boundary

### 4.1 Unit under evaluation

An evaluated system is the complete tuple:

```text
agent product
+ agent version
+ model
+ reasoning/effort setting
+ benchmark and task-set revision
+ time/resource policy
+ comem topology and prompts
```

Example:

```text
Codex CLI + pinned model + pinned effort
+ DeepSWE v1.1 task manifest
+ fixed resource policy
+ 1 integrator + 3 worker slots + comem
```

Each product is compared with its own matched public baseline. Raw Codex, Claude Code, and
OpenCode scores must not be interpreted as a controlled cross-product ranking.

### 4.2 Baseline comparability grades

Every imported baseline receives one grade:

| Grade | Required match | Permitted conclusion |
|---|---|---|
| A | Agent, agent version, model, effort, task set, budget, and benchmark runner/environment policy match | External benchmark uplift |
| B | Agent, model, effort, and task set match; a minor CLI version or resource detail is unknown | Directional uplift |
| C | Model, task revision, effort, or budget materially differs | Industry context only |

Only Grade A or B records can enter a main comparison table. Grade C records must not be used
to calculate comem uplift.

### 4.3 Claims

The approved wording is:

> The comem-enabled system improved by X percentage points relative to a matched published
> product-level baseline.

The following wording is not allowed without a same-environment control:

> Comem caused an X percentage-point improvement.

Potential confounders include provider deployment changes, CLI changes, infrastructure,
sampling behavior, and undocumented baseline settings.

### 4.4 Comparison metrics

For each agent and benchmark:

```text
absolute_uplift
= comem_pass_at_1 - baseline_pass_at_1

relative_improvement
= absolute_uplift / baseline_pass_at_1

error_reduction
= absolute_uplift / (1 - baseline_pass_at_1)
```

Absolute uplift is the primary reported comparison. Error reduction supports comparisons
between agents with different starting performance.

## 5. Benchmark and baseline versioning

### 5.1 Immutable benchmark manifest

Before any paid run, create an immutable benchmark manifest containing at least:

```text
benchmark_name
benchmark_version
task_ids
task_revision_or_commit
agent_name
agent_version
model
effort
time_limit
token_or_cost_limit
CPU_and_memory
network_policy
trial_count
baseline_source
baseline_retrieval_date
```

The baseline and treatment must use the exact task intersection. If the public baseline has
only aggregate data, the result is an `aggregate external comparison` and cannot use paired
task-level statistics.

### 5.2 Artificial Analysis snapshot policy

The selected source cohort is Artificial Analysis Coding Agent Index v1.1. The public page has
already advanced to a later version, demonstrating why a moving `latest` URL cannot define a
cohort.

The baseline importer must store:

```text
baseline_id
source_version
retrieved_at
agent
agent_version
model
effort
benchmark
benchmark_version
task_count
pass_at_1
tokens_per_task
cost_per_task
time_per_task
source_url
source_sha256
comparability_grade
```

If the v1.1 run specification or exact component task set cannot be recovered, the system must
not silently substitute a later version. It must either:

1. downgrade the record to Grade C and exclude it from the main comparison, or
2. create and explicitly approve a new cohort based on the later index version.

Because Artificial Analysis labels a component as Terminal-Bench v2, the baseline validation
gate must prove whether its exact task revision matches the proposed Terminal-Bench 2.1
manifest. An ambiguous label is not an exact match.

## 6. System architecture

### 6.1 Component boundary

```text
Harbor / Pier
└── Comem installed-agent wrapper
    └── Comem trial runtime
        ├── Task bootstrapper
        ├── Multi-process supervisor
        ├── Codex / Claude Code / OpenCode adapters
        ├── Workspace driver
        └── CoordinationMemory
             ↓
        Canonical final workspace or patch
             ↓
    Official DeepSWE / Terminal-Bench verifier
             ↓
    Artifact collection, normalization, and baseline comparison
```

Harbor owns task setup, container lifecycle, resource limits, trial metadata, and verifier
execution. Comem owns coordination inside one trial. Coding-agent CLIs own code investigation
and modification. The official verifier remains the only source of task reward.

### 6.2 Harbor and Pier split

| Benchmark | Runtime | Reason |
|---|---|---|
| DeepSWE v1.1 | Pier >= 0.3.0 | Official DeepSWE workflow; separate pristine verifier container; controlled agent network access |
| Terminal-Bench 2.1 | Harbor | Official Terminal-Bench runner and installed-agent interface |
| Shared logic | `ComemTrialRuntime` | Prevent runner-specific orchestration behavior |

Pier is a Harbor-compatible runtime, not a replacement evaluation design. The shared runtime
must be a normal executable entrypoint, with thin Harbor and Pier wrappers, so future runner
API differences do not fork the treatment logic.

### 6.3 Custom installed agent

Expose three user-facing agent names:

```text
comem-codex
comem-claude-code
comem-opencode
```

They share one implementation parameterized by backend, model, effort, topology, and budget:

```text
ComemInstalledAgent(
    backend = codex | claude-code | opencode,
    model = ...,
    effort = ...,
    topology = ...,
    budget_profile = ...,
)
```

The wrapper installs the selected CLI and comem, receives the benchmark instruction, starts
`comem eval run`, waits for completion or deadline, and publishes trajectory metadata back to
the runner.

### 6.4 Relationship to the existing loop

The existing loop abstractions are designed around interactive Codex threads. The current
Codex app-server adapter is not implemented and the loop does not provide a backend-neutral,
hard-deadline benchmark supervisor.

The evaluation package should therefore:

- reuse `CoordinationMemory`, assignments, leases, handoffs, reviews, and acceptance contracts;
- generalize an agent protocol for headless CLI backends;
- create a separate `EvalOrchestrator` with explicit budget and lifecycle control;
- avoid forcing benchmark concerns into the interactive local loop.

## 7. Comem treatment protocol

### 7.1 Fixed topology

The primary treatment is:

| Role | Count | Authority |
|---|---:|---|
| Integrator | 1 | Decompose, assign, review, merge, and create final delivery |
| Worker slots | 3 | Investigate, implement, or verify scoped assignments |
| Benchmark verifier actor | 1 system actor | Record official post-run result; never participates in solving |

All agent roles use the same product, model, effort, CLI version, and initial tool boundary.
The integrator cannot use a stronger model.

Worker slots can be assigned only one of these task types:

```text
investigation
implementation
verification
```

The integrator may activate fewer than three slots, but maximum concurrency and the aggregate
budget are frozen in the manifest.

### 7.2 Root contract and assignments

Each benchmark task maps to one root acceptance contract containing the original instruction,
canonical workspace, hard deadline, budget, and official verifier requirement.

The integrator can create up to three child assignments. Each assignment must contain:

```text
title
task_type
scope
acceptance_criteria
dependencies
allowed_paths
expected_artifacts
```

The MVP stores hierarchy and dependency information in assignment metadata instead of adding
new core database tables:

```json
{
  "root_task_id": "...",
  "task_type": "implementation",
  "depends_on": ["assignment-1"],
  "allowed_paths": ["src/**"],
  "workspace_ref": "worktree/worker-2"
}
```

### 7.3 Assignment state machine

Normal flow:

```text
proposed
→ claimed
→ running
→ handoff_submitted
→ awaiting_review
→ integrator_accepted
```

Failure and repair flow:

```text
awaiting_review → needs_fix → running
running → stale → reassigned
running → blocked
any non-terminal state → cancelled | superseded
```

Workers cannot declare the benchmark solved. They submit evidence, diffs, commits, commands,
and test results. The integrator accepts or rejects those handoffs and creates the final
delivery. The integrator cannot accept the root contract because final acceptance must remain
independent. The system verifier actor records acceptance only after the official benchmark
verifier completes.

### 7.4 Communication contract

Agents receive no private inter-agent chat channel. Coordination facts must be represented as
comem events:

- assignment claims;
- heartbeat and lease updates;
- investigation evidence;
- implementation commits and diffs;
- test commands and results;
- handoffs;
- review decisions;
- blockers;
- final delivery.

Role prompts are frozen and hashed. Agents never receive the public baseline result, other
trial trajectories, hidden tests, or reference solutions.

### 7.5 Workspace drivers

#### DeepSWE: `git_worktree`

- The integrator owns the canonical workspace.
- Each implementation worker receives an isolated worktree and branch.
- A code handoff must include a commit SHA.
- The integrator reviews and cherry-picks the commit or independently applies a replacement.
- Final work must exist on the canonical branch as a committed patch for Pier extraction.

#### Terminal-Bench: `shared_integrator`

- Only the integrator can modify the canonical task environment.
- Workers receive read-only access plus independent scratch space.
- Workers can investigate, create candidate artifacts, and run isolated checks.
- The integrator alone changes final files, services, processes, and system configuration.

Workspace mode is part of the manifest and cannot be selected dynamically by an agent.

### 7.6 Lease and process defaults

Initial defaults, subject only to preregistered pilot calibration:

```text
heartbeat_interval: 60s
lease_ttl: 180s
stale_grace_period: 60s
process_shutdown_grace: 30s
max_infra_restarts_per_agent: 1
```

A stale assignment can be reassigned to an idle worker. Infrastructure-level CLI startup or
transport failure can be retried once. Reasoning errors, test failures, and bad implementations
must not trigger an implicit new trial.

### 7.7 Termination

Successful agent-side termination requires:

1. all blocking assignments are accepted or cancelled;
2. the integrator emits `final_delivery`;
3. the canonical workspace contains the final result;
4. DeepSWE has a final commit;
5. processes and the coordination database are sealed;
6. the official verifier subsequently determines pass or fail.

Failure termination includes deadline, aggregate budget exhaustion, no live agents and no
delivery, multiple stale periods without progress, unrecoverable process startup, or an
unresolvable request for human input. Human input is prohibited during benchmark trials.

### 7.8 Isolation

Every task and trial receives a fresh container, comem database, workspace/team identifier,
worktree set, and agent session. CLI local history and product memory are cleared. No comem
state can cross a benchmark task boundary.

## 8. Experiment matrix

### 8.1 Configuration generation

Generate experiment configurations from Grade A or B baseline records rather than choosing a
model first and looking for a baseline later:

```text
baseline registry
    ↓
matched agent + model + effort + benchmark record
    ↓
immutable comem experiment manifest
```

### 8.2 Budget profiles

#### `budget_matched`

The whole team shares a budget approximating the published single-agent budget while retaining
the official task wall-clock limit. This is the primary efficiency condition.

If exact per-benchmark or per-task configured limits are available, enforce a hard aggregate
token or cost cap. If the source provides only observed mean cost, do not pretend it is a
per-task hard limit. In that case:

- preregister a derived cap and label it `estimated`, or
- perform an ex-post aggregate cost comparison and avoid a same-budget claim.

#### `team_scaled`

Each of the four agents receives approximately the single-agent allowance, giving the team up
to four times the aggregate budget while retaining the same wall-clock deadline. This measures
the capability frontier, not same-budget efficiency.

The two profiles must never be merged into one headline result.

### 8.3 Trials

Run three independent trials per task to match the public methodology:

```text
3 agents
× 2 budget profiles
× 3 trials
× (DeepSWE task count + Terminal-Bench task count)
```

At 113 DeepSWE and 84 comparable Terminal-Bench tasks, both full profiles would require about
3,546 trials. Execution is therefore staged.

### 8.4 Staged rollout

#### Phase 0: environment contract

- Select two tasks per benchmark.
- Run oracle or reference solutions.
- Verify setup, patch extraction, isolated grading, and artifacts.
- Do not call a paid coding agent.

#### Phase 1: smoke test

```text
2 tasks × 2 benchmarks × 3 agents × 1 trial = 12 trials
```

This validates execution only and produces no capability claim.

#### Phase 2: preregistered pilot

```text
(10 DeepSWE + 10 Terminal-Bench) × 3 agents × 3 trials
= 180 trials per budget profile
```

Select tasks using a deterministic stratified sample across language, task type, and difficulty
without inspecting agent-specific task outcomes. Use the pilot to validate metering, tune only
preregistered operational thresholds, classify failures, and estimate full cost. Any prompt or
topology change creates a new cohort.

#### Phase 3: primary DeepSWE run

```text
113 tasks × 3 agents × 3 trials = 1,017 trials per profile
```

Run `budget_matched` first. Run a full `team_scaled` cohort only after data-quality and cost
review.

#### Phase 4: Terminal-Bench generalization

Run the exact validated task intersection for three agents and three trials. Do not combine it
with DeepSWE into an opaque overall score.

### 8.5 Interleaving and version drift

Interleave agents and tasks instead of running one product for several days before another.
Record UTC time, CLI version and checksum, model-returned identity where available, provider,
container digest, Harbor/Pier version, comem commit SHA, and prompt hashes.

If a key version changes, stop the cohort. Do not mix results across deployment versions.

## 9. Metrics and statistics

### 9.1 Official outcome metrics

The primary result is official verifier reward. No LLM judge can override it.

For three trials:

```text
task_pass_at_1 = mean(trial_rewards_for_task)
benchmark_pass_at_1 = mean(task_pass_at_1_for_all_tasks)
```

Also report `pass@3` and `pass^3` as secondary reliability metrics. They cannot replace the
pass@1 headline.

For DeepSWE, the binary task reward is primary and verifier component pass fractions are
secondary. Terminal-Bench uses its official task reward and any official partial-reward fields.

### 9.2 Efficiency metrics

```text
team_wall_time
= first agent start to final delivery

agent_compute_time
= sum of all active agent-process durations

critical_path_time
= duration of the longest dependency path to final delivery
```

Record aggregate input, cached input, output, and total tokens; API cost; cost per solved task;
and tokens per solved task. Use API token pricing rather than subscription-plan prices. Freeze
the pricing and cache-discount snapshot in the manifest.

Report:

```text
cost_multiplier = comem_cost_per_task / baseline_cost_per_task
latency_multiplier = comem_team_wall_time / baseline_time_per_task
```

Do not invent a weighted score combining pass rate, cost, and latency. Use Pareto plots.

### 9.3 Coordination metrics

```text
worker_activation_rate
= activated_worker_slots / available_worker_slots

accepted_handoff_rate
= accepted_handoffs / all_handoffs

merged_contribution_rate
= worker_commits_in_final_delivery / all_worker_commits

coordination_token_ratio
= tagged_assignment_handoff_review_tokens / all_agent_tokens

integrator_wait_ratio
= integrator_wait_time / team_wall_time

rework_rate
= needs_fix_decisions / reviewed_handoffs

parallel_efficiency
= critical_path_time / agent_compute_time
```

Also record claim latency, assignment count, heartbeat gaps, stale leases, merge conflicts,
overlapping worker paths, rejection reasons, and whether worker evidence was used in the final
solution.

A trial solved entirely by the integrator receives full benchmark reward but provides weak
evidence that coordination was the mechanism.

### 9.4 Statistical unit and confidence intervals

The task is the statistical unit. Three trials of one task form a cluster.

When task-level baseline results exist, use paired hierarchical bootstrap:

1. resample tasks with replacement;
2. retain all trials within each task;
3. compute baseline and comem scores and their difference;
4. repeat at least 10,000 times;
5. report a 95% interval for uplift.

When only aggregate baseline results exist, calculate a task-cluster bootstrap interval for the
comem score and show the public baseline as a point estimate. Do not report a p-value or a
confidence interval for the difference without baseline variance.

Across three agents, report median uplift, uplift range, and the count of agents with positive
uplift. Do not make a broad population inference from three products. If agent-specific paired
tests are available, apply Holm correction.

### 9.5 Preregistered success criteria

#### Data quality

- Oracle/reference pass rate: 100%.
- Complete valid artifacts: at least 98%.
- Infrastructure-only failure rate: no more than 2%.
- Locked CLI, model, image, runner, and prompt versions.
- No hidden test leakage.
- Baseline grade A or B.

#### Primary capability

On DeepSWE `budget_matched`:

- at least two of three agents have absolute uplift of at least 5 percentage points;
- median uplift across agents is positive;
- no agent regresses by more than 3 percentage points;
- when paired baseline data exist, at least two agents have an uplift interval whose lower
  bound exceeds zero.

With aggregate-only baselines, describe this as consistent external-baseline evidence rather
than statistically significant causal improvement.

#### Generalization

On Terminal-Bench 2.1:

- at least two of three agents have non-negative uplift;
- no agent has a systematic regression greater than 5 percentage points;
- gains are not concentrated entirely in a few anomalous tasks.

#### Cost and mechanism

- `budget_matched` actual cost remains within 5% of its registered budget when a valid hard
  budget exists.
- `team_scaled` reports marginal cost for every additional solved task.
- Most newly solved tasks should contain at least one accepted and actually used worker
  contribution; otherwise the mechanism claim is weakened.

### 9.6 Failure and rerun policy

Every failed trial receives one category:

```text
solution_incorrect
coordination_failure
budget_exhausted
deadline_exceeded
agent_process_error
human_dependency
infrastructure_error
verifier_error
```

Only benchmark environment failure, verifier failure, provider-wide outage independent of agent
behavior, or infrastructure artifact corruption can invalidate and replace a trial.

Agent CLI crashes, comem deadlocks, stale leases, bad merges, missing handoffs, budget
exhaustion, requests for human help, and failing final tests are treatment failures and must not
be erased by rerunning.

## 10. Persistence, provenance, and reporting

### 10.1 Proposed repository layout

```text
evals/
├── README.md
├── baselines/artificial-analysis/
├── manifests/
├── profiles/
│   ├── budget-matched.yaml
│   └── team-scaled.yaml
├── prompts/
├── pricing/
└── schemas/

src/coordination_memory_mcp/eval/
├── cli.py
├── models.py
├── baseline_registry.py
├── manifest.py
├── harbor_agent.py
├── pier_agent.py
├── orchestrator.py
├── process_supervisor.py
├── workspace.py
├── artifacts.py
├── metrics.py
├── reporting.py
└── agent_adapters/
    ├── codex_cli.py
    ├── claude_code.py
    └── opencode.py
```

Large raw runs are ignored by Git. Version-controlled inputs include schemas, prompts,
manifests, baseline metadata, pricing snapshots, and final summaries.

### 10.2 Stable models

Define versioned Pydantic models:

- `BaselineRecord`
- `ExperimentManifest`
- `TrialResult`
- `CoordinationMetrics`

Once used in a formal cohort, a schema version is immutable.

### 10.3 Stable identifiers and resume

```text
experiment_id = sha256(canonical_manifest)

trial_id = sha256(
    experiment_id
    + benchmark
    + task_id
    + agent
    + profile
    + trial_index
)
```

A local SQLite control database tracks:

```text
scheduled
starting
running
collecting
completed
invalid_infrastructure
```

Completed trials, including treatment failures, never rerun automatically. A valid replacement
for an infrastructure-invalid trial retains the logical trial ID and increments `attempt_no`.

### 10.4 Trial artifact layout

```text
artifacts/<experiment_id>/<trial_id>/
├── trial.json
├── manifest-fragment.json
├── versions.json
├── trajectory.json
├── coordination.sqlite3
├── coordination-events.jsonl
├── process-logs/
├── workspace/
│   ├── final.patch
│   └── final-commit.txt
├── verifier/
└── metrics.json
```

Artifacts receive checksums before statistics are generated. A trial with required missing or
invalid artifacts fails the data-quality gate.

The agent container cannot read the baseline registry, another trial's artifacts, completed
trajectories, or hidden verifier data.

### 10.5 Secret handling

- Inject keys through runner secret/environment mechanisms.
- Never place keys in a manifest or command-line argument.
- Redact common token formats during artifact collection.
- Store visible CLI output and tool calls, not hidden reasoning.
- Run a second secret scan before report generation.
- Delete unredacted temporary logs after validated collection.

### 10.6 CLI surface

```text
comem eval baseline sync
comem eval manifest build
comem eval validate
comem eval run
comem eval status
comem eval resume
comem eval report
```

Expensive operations require an explicit immutable manifest. They must not accept moving
`latest` agent, model, benchmark, or baseline aliases.

### 10.7 Reports

Machine-readable outputs:

```text
summary.json
task-results.csv
benchmark-comparisons.csv
coordination-metrics.csv
failure-taxonomy.csv
provenance.json
```

The human report includes configuration, baseline grades, DeepSWE results, Terminal-Bench
generalization, cost-success Pareto plots, latency and token distributions, per-agent uplift,
coordination usage, failure analysis, limitations, and links from aggregates to trial artifacts.

## 11. Testing strategy

### 11.1 Unit tests

- Manifest canonicalization and hashing.
- Baseline comparability grading.
- Version mismatch rejection.
- Token/cost budget accounting.
- Lease, heartbeat, timeout, and process termination.
- Failure classification.
- Uplift and cluster bootstrap calculations.

### 11.2 API-free integration tests

Use fake agents and local benchmark fixtures for:

- guaranteed success;
- incorrect implementation;
- worker process crash;
- stale lease;
- merge conflict;
- budget exhaustion;
- missing final delivery.

### 11.3 Runner contract tests

- Harbor loads the custom installed agent.
- Pier extracts the integrator's canonical final commit.
- DeepSWE grades in a separate pristine verifier environment.
- Baselines, reference solutions, and hidden tests do not enter the agent environment.
- Artifact collection survives runner timeout and cleanup.

### 11.4 Paid end-to-end tests

Select one public task per backend and mark these tests as external and expensive. Normal CI
must never call paid models.

### 11.5 Fault injection

Inject process termination, database contention, lost heartbeat, partial handoff, rejected
merge, provider transport error, verifier failure, and budget exhaustion. Verify that only
infrastructure-invalid trials are eligible for replacement.

## 12. Implementation milestones

### Milestone 1: data contracts

- Pydantic schemas.
- Artificial Analysis baseline registry.
- Manifest builder and validation.
- Stable identifiers and provenance.

### Milestone 2: local trial runtime

- Backend-neutral `AgentAdapter`.
- Fake agent.
- Process supervisor.
- Budget and deadline enforcement.
- Artifact collection and fault-injection tests.

### Milestone 3: first vertical slice

```text
Codex CLI
+ one DeepSWE task
+ Pier
+ one integrator and one worker
```

Prove the full instruction-to-independent-verifier path before enabling the full topology.

### Milestone 4: full comem topology

- One integrator and three workers.
- Worktree management.
- Assignment decomposition.
- Handoff and review.
- Canonical final commit.
- Coordination metrics.

### Milestone 5: additional agent products

- Claude Code adapter.
- OpenCode adapter.
- Version and headless-mode validation.
- Cross-backend API metering parity.

### Milestone 6: Terminal-Bench

- Harbor wrapper.
- Shared-integrator workspace driver.
- Cleanup for process- and service-oriented tasks.
- Terminal-Bench reward normalization.

### Milestone 7: pilot and reporting

- 180-trial pilot per selected profile.
- Bootstrap and Pareto reports.
- Failure-trace review.
- Formal cohort freeze.

### Milestone 8: full evaluation

- DeepSWE `budget_matched` first.
- Terminal-Bench generalization second.
- Full `team_scaled` only after cost and data-quality review.

## 13. Key risks and mitigations

| Risk | Mitigation |
|---|---|
| Artificial Analysis v1.1 metadata is no longer fully available | Block or create a separately approved later cohort; never substitute silently |
| Terminal-Bench baseline revision is ambiguous | Require exact task intersection and downgrade comparability when it cannot be proven |
| Pier custom-agent API diverges from Harbor | Keep one executable trial runtime with thin runner wrappers and contract tests |
| Product CLI auto-updates | Pin package version and checksum; abort cohort on mismatch |
| Model alias points to a new backend deployment | Prefer immutable model IDs; record returned identity and run time; stop on observable drift |
| Multi-agent token use cannot be metered consistently | Require API-based metering parity before a hard budget claim; otherwise report ex-post cost only |
| Integrator ignores workers | Report accepted and merged contribution evidence; weaken the mechanism claim |
| Benchmark artifact leaks to agents | Separate verifier environments, mount audits, and contract tests |
| Infrastructure failures are mistaken for model failures | Preregistered failure taxonomy and replacement rules |
| Prompt tuning overfits the pilot | Freeze prompts after the pilot; any change creates a new cohort |
| Full matrix cost is excessive | Staged rollout and DeepSWE-first gating |

## 14. Acceptance criteria for implementation readiness

The design is ready to transition into an implementation plan when:

- the benchmark, runner, baseline, and treatment decisions are approved;
- the external-baseline claim boundary is accepted;
- the `1 + 3` topology and verifier independence are accepted;
- the two budget profiles and staged rollout are accepted;
- metrics and preregistered success criteria are accepted;
- artifact, security, and failure policies are accepted.

These conditions were approved in the design discussion on 2026-07-19.

## 15. References

- [Harbor repository and runner overview](https://github.com/harbor-framework/harbor)
- [Harbor agent integration](https://www.harborframework.com/docs/agents)
- [Harbor core concepts](https://www.harborframework.com/docs/core-concepts)
- [DeepSWE repository and Pier requirements](https://github.com/datacurve-ai/deep-swe)
- [Artificial Analysis Coding Agent Index](https://artificialanalysis.ai/agents/coding-agents/)
- [OpenAI: Building more with GPT-5.1-Codex-Max](https://openai.com/index/gpt-5-1-codex-max/)
- [OpenAI: GPT-5.6](https://openai.com/index/gpt-5-6/)
- [OpenAI: Separating signal from noise in coding evaluations](https://openai.com/index/separating-signal-from-noise-coding-evaluations/)
- [Anthropic: Demystifying evals for AI agents](https://www.anthropic.com/engineering/demystifying-evals-for-ai-agents)
- [Anthropic: Claude 3.7 Sonnet and Claude Code](https://www.anthropic.com/news/claude-3-7-sonnet)
- [Anthropic: Introducing Claude Opus 4.7](https://www.anthropic.com/news/claude-opus-4-7)
