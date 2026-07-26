# Compact Team-Scoped MCP Responses

Date: 2026-07-26

## Summary

Several Coordination Memory MCP tools still return full nested objects or
unbounded cross-team collections. In a large database, these responses can add
tens or hundreds of thousands of tokens to an agent session. The most severe
measured case is `get_workspace_detail`, whose response reached approximately
2 MB because it included every full assignment in the workspace.

This change makes the high-volume MCP read path team-scoped and compact without
introducing pagination. Agents discover a workspace and its teams first, then
must supply one exact `team_id` to high-volume team reads. Full internal models
remain available to the dashboard, loop runner, and Git export. Explicit
single-ID detail tools also remain full.

## Goals

- Reduce default MCP response size by excluding nested settings, metadata,
  event payloads, and full assignment collections from discovery/list tools.
- Require one exact `team_id` for high-volume team-scoped MCP reads.
- Keep the Agent workflow simple: no cursor, pagination, limit, offset, or
  truncation protocol.
- Preserve full dashboard, loop-runner, detail, and Git-export behavior.
- Stop event-producing write tools from echoing caller-provided payloads.
- Make review queue entries actionable without returning every review payload.

## Non-goals

- Pagination, result limits, cursors, offsets, or silent truncation.
- Changing the full `get_assignment_detail`, `get_run_detail`, or
  `get_contract_detail` responses.
- Changing the existing dashboard or loop-runner read models.
- Changing the durable full snapshot written by `export_git_projection`.
- Compacting every domain-object mutation response in this iteration.

## Agent Workflow

The intended navigation flow is:

1. Call `list_workspaces` to discover a workspace.
2. Call `get_workspace_detail(workspace_id)` to discover its teams and assignment
   counts.
3. Select one `team_id`.
4. Supply that `team_id` to all high-volume team-scoped reads.
5. Use an explicit ID detail tool only after selecting a concrete assignment,
   run, contract, or event.

This avoids both a pagination state machine and accidental global reads.

## Architectural Boundary

The optimization applies to MCP projections, not to every store consumer.

Existing full read projections are shared with the HTTP dashboard, loop runner,
and export code. They must remain full and retain their existing semantics.
Dedicated compact store queries will select only the columns needed by the MCP
response:

- `list_workspaces_compact()`
- `get_workspace_detail_compact(workspace_id)`
- `list_pending_reviews_compact(team_id)`
- `get_snapshot_compact(team_id)`
- `list_contracts_compact(team_id)`
- `get_event_detail(event_id)` for the new single-event detail path

The exact names may vary during implementation, but the separation between
compact MCP projections and full internal projections is mandatory.

The existing full `get_snapshot()` remains the source for
`export_git_projection()`. The compact MCP `get_snapshot(team_id)` delegates to
the dedicated team projection.

`record_run_binding` is the one intentional store-level write return change. It
continues to persist the binding patch and `run_binding_recorded` event, but the
store method returns that newly inserted full event instead of calling
`get_run_detail`. The MCP wrapper projects the event to `EventAck`.

## Workspace Discovery Models

### `list_workspaces`

`list_workspaces` remains unscoped because it is the first discovery call. It
returns a flat list with no nested teams:

```json
[
  {
    "workspace_id": "ws-1",
    "name": "Workspace 1",
    "status": "active",
    "team_count": 2,
    "assignment_counts": {
      "ready": 3,
      "running": 1
    },
    "assignment_total": 4
  }
]
```

Each item contains exactly:

- `workspace_id`
- `name`
- `status`
- `team_count`
- `assignment_counts`
- `assignment_total`

It excludes `repo_root`, `default_branch`, `metadata`, timestamps, and nested
team objects. Assignment count maps are sparse: statuses with a zero count are
omitted.

The virtual unassigned workspace continues to use its reserved workspace ID.
Clients infer virtuality from that ID; arbitrary workspace metadata is not
returned.

### `get_workspace_detail(workspace_id)`

This tool is the team-discovery step. It does not accept or require `team_id`.
It returns no assignment objects:

```json
{
  "workspace": {
    "workspace_id": "ws-1",
    "name": "Workspace 1",
    "status": "active",
    "repo_root": "/path/to/repo",
    "default_branch": "main"
  },
  "teams": [
    {
      "team_id": "team-a",
      "name": "Team A",
      "status": "active",
      "phase_key": "implementation",
      "assignment_counts": {
        "ready": 2,
        "running": 1
      },
      "assignment_total": 3
    }
  ],
  "assignment_counts": {
    "ready": 2,
    "running": 1
  },
  "assignment_total": 3
}
```

The top-level key set is exactly:

- `workspace`
- `teams`
- `assignment_counts`
- `assignment_total`

The response explicitly excludes:

- `assignments`
- workspace `metadata`
- team `settings`
- team `owner_actor_id`
- workspace and team timestamps

## Required Team Scope

The following MCP tools require a non-defaulted `team_id: str`:

- `get_team_board(team_id, status=None)`
- `list_pending_reviews(team_id)`
- `get_snapshot(team_id)`
- `list_contracts(team_id)`
- `get_attention_board(team_id, target="human", include_green=False)`

Only one exact scalar team ID is accepted. Team IDs remain opaque strings: the
service never splits a string on commas or other delimiters. Arrays and other
multi-value input shapes are invalid. A value such as `"team-a,team-b"` is
therefore looked up as one literal ID rather than interpreted as two teams.
Omitting `team_id` fails MCP input validation.

Every store query applies the team filter in SQL. It must not load a global
result and filter it afterward.

An unknown team raises `ValidationError("team not found: <team_id>")`. A known
team with no matching records returns an empty collection and zero counts.

For a known empty team, the team-scoped payloads retain their normal shape:

- team board: `{"team_id": "team-a", "assignments": []}`
- pending reviews: `{"team_id": "team-a", "reviews": []}`
- compact snapshot: empty `active_assignments`, `accepted_contracts`, and
  `open_governance` maps
- contracts: `{"team_id": "team-a", "contracts": []}`
- attention board: empty `items`, `red`/`yellow`/`green` counts all zero, and the
  existing team-derived `digest`

No affected input or output schema includes pagination, `limit`, `cursor`,
`offset`, `page`, `has_more`, or `next_cursor` fields.

## Team Board

`get_team_board` keeps the compact response introduced in version 0.2.7:

```json
{
  "team_id": "team-a",
  "assignments": [
    {
      "assignment_id": "task-1",
      "title": "Implement X",
      "status": "running"
    }
  ]
}
```

The only change is that `team_id` no longer defaults to `"default"`. The
existing single exact status filter and its default terminal-status exclusions
remain unchanged.

## Pending Review Summary and Event Detail

### `list_pending_reviews(team_id)`

The response is a self-describing team-scoped object:

```json
{
  "team_id": "team-a",
  "reviews": [
    {
      "event_id": "evt-1",
      "assignment_id": "task-1",
      "assignment_title": "Implement X",
      "run_id": "run-1",
      "event_type": "handoff_submitted",
      "status": "completed_gate_passed",
      "actor_id": "agent-a",
      "current_assignment_revision": 5,
      "created_at": "2026-07-26T00:00:00+00:00"
    }
  ]
}
```

Each review summary contains exactly:

- `event_id`
- `assignment_id`
- `assignment_title`
- `run_id`
- `event_type`
- `status`
- `actor_id`
- `current_assignment_revision`
- `created_at`

The query joins the current assignment row. `current_assignment_revision` is
the current revision used for the next review mutation; it is not copied from
the historical event's `assignment_revision`, which may be stale.

The summary excludes `payload`, actor role, safety label, workspace metadata,
and all unrelated-team data.

### `get_event_detail(event_id)`

The new explicit-ID detail tool returns one full event using the existing event
shape, plus an always-present, nullable `current_assignment_revision`:

```json
{
  "sequence": 42,
  "event_id": "evt-1",
  "workspace_id": "ws-1",
  "team_id": "team-a",
  "assignment_id": "task-1",
  "run_id": "run-1",
  "event_type": "handoff_submitted",
  "status": "completed_gate_passed",
  "actor_id": "agent-a",
  "actor_role": "agent",
  "payload": {},
  "reviewed_event_id": null,
  "assignment_revision": 4,
  "current_assignment_revision": 5,
  "safety_label": "internal",
  "created_at": "2026-07-26T00:00:00+00:00"
}
```

For assignment events, `current_assignment_revision` is read from the current
assignment row. For contract-level or other events with no `assignment_id`, it
is `null`. Other nullable event fields, including `assignment_id`, `run_id`, and
`reviewed_event_id`, remain present with JSON `null` where applicable.

An unknown event ID raises `ValidationError("event not found: <event_id>")`.

## Compact Team Snapshot

`get_snapshot(team_id)` becomes an MCP-only compact accepted-state view. It
does not replace the durable full snapshot:

```json
{
  "schema_version": "agent_team.collaboration.compact_team_snapshot.v1",
  "generated_at": "2026-07-26T00:00:00+00:00",
  "team_id": "team-a",
  "active_assignments": {
    "task-1": {
      "status": "integrator_accepted",
      "title": "Implement X",
      "revision": 5,
      "accepted_event_id": "evt-1",
      "accepted_by": "integrator-a",
      "accepted_at": "2026-07-26T00:00:00+00:00"
    }
  },
  "accepted_contracts": {
    "contract-1": {
      "status": "accepted",
      "title": "Goal",
      "revision": 3,
      "acceptor_actor_id": "human-a",
      "decided_at": "2026-07-26T00:00:00+00:00"
    }
  },
  "open_governance": {
    "contract-2": {
      "status": "repair_ready",
      "title": "Goal 2",
      "revision": 7,
      "failing_invariants": ["deny-test"],
      "open_blocker": true,
      "repair_attempt": 2
    }
  }
}
```

The compact snapshot excludes:

- global `workspaces` and `teams` maps
- `accepted_events`
- accepted event payloads
- the empty `contract_statuses` compatibility placeholder
- `ledger_version`
- static `single_writer_rules`
- contracts and assignments belonging to other teams

`accepted_event_id` and contract IDs provide explicit follow-up paths through
`get_event_detail`, `get_assignment_detail`, and `get_contract_detail`.

The internal full `get_snapshot()` and exported accepted-state schema remain
unchanged as `agent_team.collaboration.snapshot.v1`, including full accepted
payloads and global maps. The distinct compact schema name prevents consumers
from treating the two incompatible shapes as the same contract.

## Compact Contract List

`list_contracts(team_id)` returns:

```json
{
  "team_id": "team-a",
  "contracts": [
    {
      "contract_id": "contract-1",
      "title": "Goal",
      "status": "verifying",
      "revision": 5
    }
  ]
}
```

Each contract summary contains exactly `contract_id`, `title`, `status`, and
`revision`. The current optional `workspace_id` MCP parameter is removed because
the required globally unique `team_id` already scopes the result. Full goal,
metadata, invariant, deviation, verification, and event information remains in
`get_contract_detail(contract_id)`.

## Attention Board

`get_attention_board` keeps its existing projected response and filtering
semantics. Only its `team_id` input changes from defaulted to required. The
current `target` and `include_green` parameters remain available.

## Compact Event Acknowledgement

The following MCP mutations return a common compact `EventAck` instead of the
full event and caller-supplied payload:

- `append_event`
- `submit_handoff`
- `heartbeat_run`
- `checkpoint_run`
- `raise_attention`
- `record_run_binding`
- `request_intervention`
- `respond_intervention`
- `review_event`
- `accept_event`
- `reject_event`

The exact acknowledgement shape is:

```json
{
  "sequence": 42,
  "event_id": "evt-1",
  "assignment_id": "task-1",
  "run_id": "run-1",
  "event_type": "run_heartbeat",
  "status": "observed",
  "reviewed_event_id": null,
  "assignment_revision": 4,
  "current_assignment_revision": 5,
  "created_at": "2026-07-26T00:00:00+00:00"
}
```

`sequence` remains because `checkpoint_run.source_event_sequence` needs a
usable event sequence without forcing a full timeline read.
`assignment_revision` preserves the historical revision recorded on the ledger
event. `current_assignment_revision` is always present and is refreshed from
the current assignment row when the acknowledgement is built, so it is the
value callers use for the next optimistic-concurrency write. Both fields are
`null` for events that are not attached to an assignment.
`reviewed_event_id` identifies intervention and review acknowledgements.

`assignment_id`, `run_id`, and `reviewed_event_id` are always present and
nullable. In particular, contract-level events can have no assignment, and
review decision events currently have no run.

The acknowledgement excludes workspace/team IDs, actors, payload, safety
label, run metadata, and event history.

`record_run_binding` must capture its newly inserted `run_binding_recorded`
event and return its acknowledgement. It must no longer return
`get_run_detail(run_id)`.

Idempotent replay paths, particularly `checkpoint_run` and `raise_attention`,
must return the same compact acknowledgement shape and original event identity
as their first-write paths without inserting a second ledger event. An
immediate retry returns an exactly equal acknowledgement. If another write has
advanced the assignment in between, only `current_assignment_revision` is
refreshed; the historical event fields remain identical.

Domain-object mutations that are not enumerated above retain their existing
responses in this iteration. This includes actor/workspace/team/assignment and
contract mutations. `claim_assignment` remains full because the claiming Agent
needs its current execution contract and `active_run_id`.

## Explicit Detail APIs

The following explicit single-ID APIs remain full and unpaginated:

- `get_assignment_detail(assignment_id)`
- `get_run_detail(run_id)`
- `get_contract_detail(contract_id)`
- `get_event_detail(event_id)`

Calling one of these tools is an explicit request for complete detail. History
pagination or truncation may be designed separately if measurements later show
that a single selected entity is still too large.

## Error Handling

- Missing required `team_id` is rejected by FastMCP input validation.
- A non-string or multi-value team ID is rejected by the input schema. Scalar
  strings are treated as opaque exact IDs and are never delimiter-split.
- Unknown team, workspace, event, assignment, run, and contract IDs continue to
  raise explicit `ValidationError` messages.
- Known teams with no matching reviews, contracts, assignments, or accepted
  state return empty collections rather than errors.
- Compact projection code must not catch and hide authorization, stale revision,
  or validation errors from mutation methods.

## Compatibility and Migration

This is an intentional breaking MCP response and input-schema change.

- Existing callers that rely on the implicit `"default"` team must pass
  `team_id="default"` explicitly.
- Existing callers of `list_pending_reviews`, `get_snapshot`, and
  `list_contracts` must pass a team ID.
- Callers that need a pending review payload must call `get_event_detail` after
  selecting the review summary.
- Event mutation callers must use the compact acknowledgement rather than a
  returned payload echo.
- README, tool documentation, generated Agent instructions, and CHANGELOG must
  describe the discovery flow and required team scope.

Internal consumers are insulated by retaining the full store projections:

- dashboard workspace pages continue to receive assignments through the full
  internal workspace detail path
- dashboard and loop-runner review flows continue to receive full review events
- dashboard team discovery and Git export continue to receive the full snapshot
- `export_git_projection` continues to write the existing durable accepted-state
  schema

## Testing Strategy

### Store projection tests

- Workspace list and detail return their exact compact key sets.
- Large assignment metadata, paths, criteria, and IDs never appear in workspace
  discovery responses.
- Workspace-level and per-team counts remain correct for every status.
- Pending review queries isolate teams and exclude payload sentinels.
- Pending review summaries use the current assignment revision.
- Event detail returns the complete event payload and an always-present current
  revision that is `null` for non-assignment events.
- Compact snapshot contains only the requested team and excludes accepted
  payloads and global maps.
- Compact contract queries isolate teams and return exact summary fields.
- Seeded result sets larger than any plausible legacy threshold are returned in
  full, with every ID present exactly once, proving there is no hidden SQL
  `LIMIT` or application-level slicing.
- Every required-team projection returns its exact empty collection/map and zero
  count shape for a known team with no matching records.
- Unknown teams and IDs raise the documented errors.

### MCP schema and end-to-end tests

- `team_id` appears in the `required` input-schema list for all five tools.
- `team_id` has no schema default and is a scalar string, not an array or union.
- Calling a required-team tool without `team_id` fails.
- Array and other multi-value team inputs fail; delimiter-containing strings are
  passed through as one opaque ID and are never split.
- `get_event_detail` exposes exactly one required scalar input, `event_id`.
- No affected schema includes pagination or truncation parameters.
- MCP structured responses match the exact compact field sets.
- FastMCP list wrapping is tested using actual `call_tool()` structured output.
- Known empty teams are exercised through the actual MCP tools for board,
  reviews, snapshot, contracts, and attention responses.
- Full explicit-ID detail calls include large payload and metadata sentinels,
  proving that MCP detail wrappers do not compact or drop requested detail.

### Mutation acknowledgement tests

- Every enumerated event mutation returns the exact ten-field `EventAck`.
- Payload, actor, safety label, metadata, and event-history sentinels are absent.
- `record_run_binding` still persists the binding patch and event while returning
  no run timeline.
- Immediate idempotent write retries return exactly equal acknowledgements,
  including `event_id` and `sequence`, and create no second ledger event.
- A retry after another assignment write keeps the original historical fields
  and refreshes only `current_assignment_revision`.

### Internal compatibility tests

- Existing dashboard workspace-detail behavior remains full.
- Existing dashboard and loop-runner pending-review behavior remains full.
- Existing loop-runner review nudges still operate.
- The internal full snapshot still contains all teams and accepted payloads.
- Exported `accepted-state.json` retains the full durable schema.
- Full assignment, run, and contract detail tests remain unchanged.

### Regression gates

- Full Python test suite.
- Ruff lint and format checks for touched files.
- mypy over `src`.
- Schema contract tests for every changed MCP tool.

## Acceptance Criteria

1. `get_workspace_detail` MCP responses never include an `assignments` key and
   still expose correct workspace and per-team assignment counts.
2. The five high-volume team tools require one exact `team_id` and have no
   default team.
3. Pending review lists contain no event payload; one event payload is available
   through `get_event_detail`.
4. Compact MCP snapshots contain only the requested team and no accepted event
   payload or duplicate accepted-event representation.
5. Event-producing mutation responses contain exactly the ten `EventAck`
   fields and do not echo caller payloads.
6. `record_run_binding` no longer returns a run timeline.
7. No pagination, cursor, result limit, or truncation behavior is introduced.
8. Dashboard, loop runner, full detail APIs, and Git export retain their current
   full-data behavior.
9. Documentation and generated Agent instructions teach the workspace-detail to
   required-team workflow.
10. All regression gates pass.
