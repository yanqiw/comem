# Evaluation foundation

1. Prepare and review an Artificial Analysis v1.1 `BaselineRecord` JSONL snapshot.
2. Import it with `comem eval baseline sync`.
3. Select a Grade A/B record; copy a budget profile into an explicit draft.
4. Build an immutable manifest with `comem eval manifest build`.
5. Validate the saved manifest before any later-phase run command.

Phase 1 performs no benchmark execution. Raw artifacts live under
`evals/artifacts/`. Aggregate-only baselines do not support paired confidence
intervals. `team_scaled` is capability-frontier context only and does not
support same-budget uplift language.
