# Changelog

All notable changes to this project are documented here. The format is based on
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and this project
adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html): tag a
release `vMAJOR.MINOR.PATCH`, which triggers the build-and-publish workflow.

## [Unreleased]

## [0.2.9] - 2026-12-19

### Added
- Lightweight assignment reads: `get_assignment_contract` returns the task
  contract without run or event history, `get_assignment_state` returns current
  status, lease, and event sequence, and `list_assignment_events` returns
  bounded incremental event summaries after a given sequence.

### Changed
- Agent onboarding now prefers those focused reads after compact discovery,
  and keeps `get_assignment_detail`, `get_run_detail`, and `get_event_detail`
  for full history.

### Fixed
- Lightweight event summaries keep identity and reference identifiers intact,
  and restore bounded previews for other summary text.

### Upgrading
- Upgrade the package and restart MCP clients. Existing databases stay
  compatible. Refresh agent onboarding with `comem init` so clients use the
  new focused reads. See the [0.2.9 notes](https://yanqiw.github.io/comem/releases).

## [0.2.8] - 2026-09-13

This release includes the changes since the last PyPI release, 0.2.4.

### Added
- Human Resume Briefs, non-blocking yellow/green Attention, and an
  attention-first dashboard for human oversight of active runs.
- Offline `comem eval` commands for immutable baseline snapshots, reproducible
  experiment manifests, validation, and JSON Schema export. This foundation
  prepares evaluations; it does not execute benchmarks.
- Explicit `codex_subagent` and `comem_loop` execution-mode guidance in agent
  onboarding templates.
- A searchable documentation site at <https://yanqiw.github.io/comem/>.

### Changed
- **Breaking:** MCP workspace discovery, pending reviews, snapshots, and contract
  lists now return compact responses. High-volume reads require one exact
  `team_id`; discover a workspace, inspect its teams, and select the team first.
- **Breaking:** `get_event_detail(event_id)` is the explicit full-event detail
  read. Exactly eleven Ack tools now return a compact ten-field acknowledgement
  without a payload echo: `append_event`, `submit_handoff`, `heartbeat_run`,
  `checkpoint_run`, `raise_attention`, `record_run_binding`,
  `request_intervention`, `respond_intervention`, `review_event`,
  `accept_event`, and `reject_event`. `claim_assignment` and
  actor/workspace/team/assignment/contract mutations retain their existing
  responses, including `active_run_id` in the full claim response.
- **Breaking:** `get_team_board` now returns a compact flat assignment list and
  accepts one exact status filter. The default omits accepted, rejected,
  cancelled, and superseded assignments; use `get_assignment_detail` for full
  assignment fields.

### Fixed
- Constrain the MCP SDK to compatible 1.x releases so a fresh install can
  start `comem`; MCP 2.x removes the FastMCP import used by this release.
- CI now builds and installs the wheel with freshly resolved dependencies to
  catch installation failures that the development lockfile can hide.
- Compact snapshot governance now uses bulk reads, and read-only compact
  queries support legacy database schemas without migrating them.
- Release metadata consistency is checked across Python, npm, lockfiles, and
  MCP Registry metadata.

### Upgrading
- Upgrade the package, restart MCP clients, and refresh agent onboarding with
  `comem init` so clients use the compact discovery/detail protocol. See the
  [0.2.8 upgrade guide](https://yanqiw.github.io/comem/releases).

## [0.2.4] - 2026-07-06

### Added
- `cancel_assignment` and `supersede_assignment` MCP tools (integrator-only):
  give an assignment a clean terminal exit besides accept/reject. Both release
  any active lease, end the in-flight run, and append an audit event;
  `supersede_assignment` also records `superseded_by` on the assignment.
- Unified `comem` CLI with `serve`, `dashboard`, `init`, and `loop`
  subcommands.
- `comem init` scaffolds agent-onboarding files into a repo: a
  canonical `AGENTS.md` protocol section (idempotent, between markers) plus
  Claude skill / Cursor / Copilot adapters. Supports `--tools`, `--dir`,
  `--force`.
- Code-quality tooling: ruff (lint + format), mypy, pre-commit, and CI lint +
  typecheck gates.
- Release workflow: build + publish to PyPI on a `v*` tag via Trusted
  Publishing.

### Documentation
- Restructured README for OSS (badges, one-command quickstart, "Set up your
  agent") and added a `docs/` set (quickstart, concepts, tool reference,
  examples) with a dashboard screenshot.
- Community health: `CONTRIBUTING.md` (dev setup, lint/type, PR flow),
  `CODE_OF_CONDUCT.md` (Contributor Covenant 2.1), `SECURITY.md`, and GitHub
  issue/PR templates.

### Changed
- Dashboard detail pages restructured for readability (acceptance criteria as a
  checklist, structured event rows, richer cards).
- **Breaking:** replaced the two flat console scripts
  (`coordination-memory-mcp`, `coordination-memory-console`) with the single
  `comem` entry point. Update MCP client configs to
  `command: "comem", args: ["serve"]`.

## [0.1.0]

- Initial coordination-memory MCP server, read-only console, goal-level
  acceptance contracts, and the integrator-owned accepted Git projection.
