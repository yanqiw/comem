# Compact `get_team_board` MCP Response Design

## Problem

The MCP `get_team_board` tool currently returns every visible assignment in a
team as a full assignment object. The response is unbounded and includes large,
arbitrary JSON fields such as `metadata`, `acceptance_criteria`, and
`allowed_paths`. Repeated tool calls therefore cause Codex session history files
to grow rapidly when a team has a large assignment history.

The web dashboard and the local loop runner also call the store-level
`get_team_board` method, so changing that shared read model would create
unnecessary compatibility risk.

## Goals

- Make the MCP response small enough for an agent to identify each assignment
  and its current status.
- Let an agent filter by exactly one assignment status.
- Exclude accepted and rejected history from the default response.
- Preserve the existing web dashboard and loop-runner behavior.
- Keep full assignment data available through `get_assignment_detail`.

## Non-goals

- Pagination, cursors, truncation, or a result limit.
- Changing the web dashboard HTTP API.
- Changing the store-level `get_team_board` return model used by existing local
  callers.
- Returning runs, events, acceptance criteria, allowed paths, or assignment
  metadata.

## Selected Approach

Introduce a compact store query dedicated to the MCP projection and have the
MCP `get_team_board` wrapper call it. Do not trim a full board after loading it:
the query must select only the columns needed by the compact response.

This keeps the optimization at the boundary that causes Codex session growth,
while leaving the web dashboard and loop runner on their existing read model.

Alternatives considered:

1. Change the existing store-level `get_team_board`. This is simpler internally
   but would break consumers that expect lanes or full assignment fields.
2. Add a separately named MCP tool. This preserves compatibility but leaves the
   problematic default tool available and does not fix agents that continue to
   call it.

## MCP Contract

The accepted status values must be represented by one shared type so the MCP
schema and store validation cannot drift:

```python
from typing import Literal, TypeAlias, get_args

AssignmentStatus: TypeAlias = Literal[
    "proposed",
    "ready",
    "claimed",
    "running",
    "awaiting_human",
    "awaiting_approval",
    "awaiting_review",
    "needs_fix",
    "blocked",
    "accepted",
    "rejected",
    "cancelled",
    "superseded",
]

ASSIGNMENT_STATUSES = set(get_args(AssignmentStatus))
```

The MCP wrapper imports this shared type. Its signature becomes:

```python
from typing import Annotated

from pydantic import Field

get_team_board(
    team_id: str = "default",
    status: Annotated[
        AssignmentStatus | None,
        Field(
            description=(
                "Filter by one exact assignment status. Omit to exclude "
                "accepted, rejected, cancelled, and superseded assignments."
            )
        ),
    ] = None,
) -> dict[str, Any]
```

`status` is a single exact assignment status. Lists, tuples, comma-separated
values, aliases, and lane names that are not real assignment statuses are not
supported. FastMCP must expose the `Literal` values as an `enum` in the tool's
JSON Schema, while `Field.description` explains the default behavior to the
agent.

The response is flat rather than grouped into lanes:

```json
{
  "team_id": "default",
  "assignments": [
    {
      "assignment_id": "task-123",
      "title": "Implement feature",
      "status": "running"
    }
  ]
}
```

Every assignment item contains exactly:

- `assignment_id`
- `title`
- `status`

No team object, lane wrapper, full assignment fields, or derived counts are
included.

## Status Semantics

When `status` is omitted, the query returns assignments whose exact status is
one of the statuses currently visible on the board:

- `proposed`
- `ready`
- `claimed`
- `running`
- `awaiting_human`
- `awaiting_approval`
- `awaiting_review`
- `needs_fix`
- `blocked`

The default response excludes:

- `accepted`
- `rejected`
- `cancelled`
- `superseded`

When `status` is supplied, it is matched exactly. In particular:

- `running` does not include `claimed`.
- `awaiting_review` does not include `awaiting_approval`.
- `accepted`, `rejected`, `cancelled`, and `superseded` are returned when
  explicitly requested.

The status must be a member of the shared `AssignmentStatus` definition. The
MCP schema rejects unsupported values before invocation, and the store retains
runtime validation for direct Python callers. An invalid status must not
silently produce an empty result.

## Query and Ordering

The compact query selects only:

```text
assignment_id, title, status
```

It filters by `team_id` and by either the default status set or the explicitly
requested status. Results retain the existing deterministic ordering:

```text
priority DESC, created_at ASC, assignment_id ASC
```

The ordering columns may be used by the query without appearing in the returned
objects.

There is intentionally no result limit in this version. The response therefore
remains linear in the number of matching assignments, but removing historical
terminal states and large JSON fields addresses the immediate session-growth
problem. Pagination can be introduced later without changing the compact item
shape.

## Data Flow

1. The MCP client calls `get_team_board(team_id, status)`.
2. The MCP wrapper delegates to the compact store query.
3. The store validates the team and optional exact status.
4. SQLite selects only the compact columns for matching assignments.
5. The MCP wrapper returns `team_id` and the flat `assignments` array.
6. After selecting an assignment, the agent calls `get_assignment_detail` for
   its revision, metadata, allowed paths, acceptance criteria, runs, and events.

## Compatibility

- The MCP tool name and default `team_id` remain unchanged.
- The MCP response shape intentionally changes from `team` plus `lanes` to
  `team_id` plus `assignments`.
- Existing MCP consumers that read `lanes` or full assignment fields must be
  updated.
- The web dashboard `/api/board` response remains unchanged.
- The loop runner continues using the existing full store-level board.
- Documentation and agent templates must describe the compact-board-then-detail
  workflow.

## Error Handling

- An unknown `team_id` produces the existing team-not-found validation error.
- At the MCP boundary, an invalid `status` fails input-schema validation and the
  schema advertises all accepted enum values.
- At the store boundary, an invalid `status` produces a `ValidationError` that
  identifies the invalid value and indicates that only one exact assignment
  status is accepted.
- A valid status with no matching assignments returns an empty `assignments`
  array.

## Testing

Store tests must cover:

- The default query excludes accepted, rejected, cancelled, and superseded
  assignments.
- The default query includes each default-visible status.
- Each valid explicit status returns only exact matches, including accepted and
  rejected.
- `running` does not return claimed assignments, and `awaiting_review` does not
  return awaiting-approval assignments.
- Invalid and multi-status-like values are rejected.
- Each returned item has exactly `assignment_id`, `title`, and `status`.
- Ordering remains priority descending, then creation time and assignment ID.

MCP tests must cover:

- The tool exposes the optional single `status` argument.
- The generated input schema contains every `AssignmentStatus` value as the
  `status` enum and includes the default-exclusion description.
- The response contains `team_id` and a flat `assignments` array.
- The response does not contain `team`, `lanes`, `metadata`,
  `acceptance_criteria`, or `allowed_paths`.

Regression tests must confirm that `/api/board` and the loop runner retain their
existing full-board behavior.

## Follow-up

If teams can still produce oversized compact responses, add a bounded `limit`
and pagination cursor in a separate change. That follow-up must preserve the
three-field assignment item shape defined here.
