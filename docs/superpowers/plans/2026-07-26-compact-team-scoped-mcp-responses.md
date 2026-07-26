# Compact Team-Scoped MCP Responses Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Reduce large Coordination Memory MCP payloads by exposing compact discovery projections, requiring exact team scope for high-volume reads, and returning compact acknowledgements for event-producing writes.

**Architecture:** Preserve the existing full store read methods for the dashboard, loop runner, detail APIs, and Git export. Add compact SQL-backed store projections and route only MCP wrappers to them. Keep event-producing store writes full, except `record_run_binding`, and project their returned events to a stable MCP-only acknowledgement.

**Tech Stack:** Python 3.11+, SQLite, FastMCP, Pydantic-generated input schemas, pytest, Ruff, mypy, uv.

## Global Constraints

- Work directly on `main`; the user explicitly authorized implementation on this branch.
- Implement tests before production code and record the expected RED failure before each GREEN implementation.
- Do not add pagination, limits, cursors, offsets, result caps, or truncation.
- All team-scoped queries apply `team_id` in SQL; do not fetch a global result and filter it in Python.
- `team_id` is one required opaque scalar string. Never split delimiters; arrays remain invalid FastMCP inputs.
- Preserve full dashboard, loop-runner, explicit detail, and Git-export behavior.
- Keep `agent_team.collaboration.snapshot.v1` for the durable full snapshot and use `agent_team.collaboration.compact_team_snapshot.v1` for the MCP compact snapshot.
- Explicit ID detail APIs remain full and unpaginated.
- Compact event acknowledgements contain exactly: `sequence`, `event_id`, `assignment_id`, `run_id`, `event_type`, `status`, `reviewed_event_id`, `assignment_revision`, `current_assignment_revision`, and `created_at`.
- Bump the package version from `0.2.7` to `0.2.8` and update `uv.lock`.

---

### Task 1: Compact Workspace Discovery Projections

**Files:**
- Modify: `src/coordination_memory_mcp/store.py:268-429`
- Modify: `src/coordination_memory_mcp/server.py:79-89`
- Modify: `tests/test_coordination_memory.py:181-381`
- Modify: `tests/test_server.py`

**Interfaces:**
- Consumes: existing `CoordinationMemory.list_workspaces()` and `get_workspace_detail()` remain the full internal projections.
- Produces: `CoordinationMemory.list_workspaces_compact() -> list[dict[str, Any]]` and `CoordinationMemory.get_workspace_detail_compact(workspace_id: str) -> dict[str, Any]`.
- Produces MCP `list_workspaces()` and `get_workspace_detail(workspace_id)` backed only by the compact methods.

- [ ] **Step 1: Add failing compact workspace store tests**

Add tests that seed large metadata/settings/assignment fields and assert literal compact results. The key assertions are:

```python
compact = {item["workspace_id"]: item for item in memory.list_workspaces_compact()}
assert set(compact["ws-compact"]) == {
    "workspace_id",
    "name",
    "status",
    "team_count",
    "assignment_counts",
    "assignment_total",
}
assert compact["ws-compact"]["assignment_counts"] == {"ready": 2}
assert compact["ws-compact"]["assignment_total"] == 2

detail = memory.get_workspace_detail_compact("ws-compact")
assert set(detail) == {"workspace", "teams", "assignment_counts", "assignment_total"}
assert set(detail["workspace"]) == {
    "workspace_id",
    "name",
    "status",
    "repo_root",
    "default_branch",
}
assert set(detail["teams"][0]) == {
    "team_id",
    "name",
    "status",
    "phase_key",
    "assignment_counts",
    "assignment_total",
}
assert "assignments" not in detail
assert "PAYLOAD_SENTINEL" not in json.dumps(compact)
assert "PAYLOAD_SENTINEL" not in json.dumps(detail)
```

Retain explicit assertions that the existing full methods still contain nested teams, settings, metadata, and assignments for dashboard compatibility.
Seed 257 workspaces and 257 teams within one workspace, then assert each compact
discovery list contains every expected ID exactly once. This is the regression
guard against hidden SQL limits or application slicing.

- [ ] **Step 2: Run the workspace tests and verify RED**

Run:

```bash
uv run pytest tests/test_coordination_memory.py -k 'compact_workspace or workspace_detail_returns' -v
```

Expected: the compact tests fail because `list_workspaces_compact` and `get_workspace_detail_compact` do not exist; existing full-projection tests pass.

- [ ] **Step 3: Implement SQL-backed compact workspace methods**

Use explicit column selection and grouped counts. The public shapes must be assembled as follows:

```python
workspace = {
    "workspace_id": display_workspace_id,
    "name": display_name,
    "status": row["status"],
    "team_count": team_count,
    "assignment_counts": counts,
    "assignment_total": sum(counts.values()),
}

team = {
    "team_id": row["team_id"],
    "name": row["name"],
    "status": row["status"],
    "phase_key": row["phase_key"],
    "assignment_counts": counts,
    "assignment_total": sum(counts.values()),
}
```

`get_workspace_detail_compact` must query assignment counts with:

```sql
select team_id, status, count(*) as status_count
from assignments
where workspace_id = ?
group by team_id, status
```

It must preserve legacy inferred workspaces/teams and the `__unassigned__` display mapping without returning virtual metadata.

- [ ] **Step 4: Add failing MCP projection tests**

Call the real FastMCP tools and assert list wrapping and dictionary output:

```python
_content, listed = asyncio.run(mcp.call_tool("list_workspaces", {}))
assert set(listed) == {"result"}
assert set(listed["result"][0]) == {
    "workspace_id",
    "name",
    "status",
    "team_count",
    "assignment_counts",
    "assignment_total",
}

_content, detail = asyncio.run(
    mcp.call_tool("get_workspace_detail", {"workspace_id": "ws-compact"})
)
assert "assignments" not in detail
```

- [ ] **Step 5: Route the MCP tools to compact methods and verify GREEN**

Change only the two MCP returns and their docstrings:

```python
return memory.list_workspaces_compact()
```

```python
return memory.get_workspace_detail_compact(workspace_id)
```

Run:

```bash
uv run pytest tests/test_coordination_memory.py tests/test_server.py -k 'workspace' -v
```

Expected: all selected tests pass, including full internal projection compatibility.

- [ ] **Step 6: Commit Task 1**

```bash
git add src/coordination_memory_mcp/store.py src/coordination_memory_mcp/server.py tests/test_coordination_memory.py tests/test_server.py
git commit -m "feat: compact MCP workspace discovery"
```

---

### Task 2: Team-Scoped Pending Reviews and Full Event Detail

**Files:**
- Modify: `src/coordination_memory_mcp/store.py:1328-1405`
- Modify: `src/coordination_memory_mcp/server.py:319-344`
- Modify: `tests/test_coordination_memory.py:1880-2050`
- Modify: `tests/test_server.py`

**Interfaces:**
- Consumes: full `CoordinationMemory.list_pending_reviews()` remains unchanged for the dashboard and loop runner.
- Produces: `list_pending_reviews_compact(team_id: str) -> dict[str, Any]` with `team_id` and `reviews`.
- Produces: `get_event_detail(event_id: str) -> dict[str, Any]`, returning every event field plus an always-present nullable `current_assignment_revision`.
- Produces MCP `list_pending_reviews(team_id: str)` and `get_event_detail(event_id: str)`.

- [ ] **Step 1: Add failing store tests for team isolation and summary fields**

Seed two teams with reviewable events containing distinct large sentinels. Assert:

```python
result = memory.list_pending_reviews_compact("team-a")
assert result["team_id"] == "team-a"
assert len(result["reviews"]) == 1
review = result["reviews"][0]
assert set(review) == {
    "event_id",
    "assignment_id",
    "assignment_title",
    "run_id",
    "event_type",
    "status",
    "actor_id",
    "current_assignment_revision",
    "created_at",
}
assert review["current_assignment_revision"] == memory.get_assignment_detail(
    review["assignment_id"]
)["assignment"]["revision"]
assert "TEAM_A_PAYLOAD_SENTINEL" not in json.dumps(result)
assert "TEAM_B_PAYLOAD_SENTINEL" not in json.dumps(result)
```

Seed 257 pending review rows for one team and assert all 257 event IDs are returned exactly once. Assert a known empty team returns `{"team_id": "empty", "reviews": []}` and an unknown team raises `ValidationError("team not found: missing")`.

- [ ] **Step 2: Add failing full event-detail tests**

For an assignment event, assert `payload`, actors, safety label, and all
existing event fields remain present while the current revision reflects a
later assignment write. Create `contract-detail` with
`goal_statement="DETAIL_SENTINEL" + "x" * 4096`, read its first event ID
through the existing full `get_contract_detail`, and assert:

```python
contract_event_id = memory.get_contract_detail("contract-detail")["events"][0]["event_id"]
detail = memory.get_event_detail(contract_event_id)
assert detail["assignment_id"] is None
assert detail["run_id"] is None
assert detail["reviewed_event_id"] is None
assert detail["assignment_revision"] is None
assert detail["current_assignment_revision"] is None
assert detail["payload"]["goal_statement"] == "DETAIL_SENTINEL" + "x" * 4096
```

Assert an unknown event raises `ValidationError("event not found: missing")`.

- [ ] **Step 3: Run review/event tests and verify RED**

Run:

```bash
uv run pytest tests/test_coordination_memory.py -k 'pending_review or event_detail' -v
```

Expected: failures report the missing compact review and event-detail methods.

- [ ] **Step 4: Implement the compact review query and event detail**

Validate the team with `_get_team(team_id)`. Select only summary columns and join the current assignment row in SQL:

```sql
select e.event_id,
       e.assignment_id,
       a.title as assignment_title,
       e.run_id,
       e.event_type,
       e.status,
       e.actor_id,
       a.revision as current_assignment_revision,
       e.created_at
from events e
join assignments a on a.assignment_id = e.assignment_id
where e.team_id = ?
  and e.status in ({status_placeholders})
  and e.event_type in ({event_type_placeholders})
  and not exists (
      select 1 from events decision
      where decision.reviewed_event_id = e.event_id
        and decision.status in ('integrator_accepted', 'integrator_rejected', 'needs_fix')
  )
order by e.created_at, e.sequence
```

Implement event detail with a left join so contract events retain a stable nullable shape:

```python
row = conn.execute(
    """
    select e.*, a.revision as current_assignment_revision
    from events e
    left join assignments a on a.assignment_id = e.assignment_id
    where e.event_id = ?
    """,
    (event_id,),
).fetchone()
if row is None:
    raise ValidationError(f"event not found: {event_id}")
return {
    **self._event_from_row(row),
    "current_assignment_revision": row["current_assignment_revision"],
}
```

- [ ] **Step 5: Add and wire the real MCP tools**

Use required scalar signatures with no defaults:

```python
@mcp.tool()
def list_pending_reviews(team_id: str) -> dict[str, Any]:
    """List compact pending review summaries for one exact team ID."""
    return memory.list_pending_reviews_compact(team_id)

@mcp.tool()
def get_event_detail(event_id: str) -> dict[str, Any]:
    """Return one complete event and its current assignment revision."""
    return memory.get_event_detail(event_id)
```

FastMCP tests must assert `team_id` is in `required`, has no `default`, arrays fail, and `get_event_detail` has exactly one required scalar input. Call both tools through `mcp.call_tool()` and verify the compact/full payload split.

- [ ] **Step 6: Verify GREEN and internal compatibility**

Run:

```bash
uv run pytest tests/test_coordination_memory.py tests/test_server.py -k 'pending_review or event_detail' -v
uv run pytest tests/test_console.py tests/test_loop_runner.py -k 'review' -v
```

Expected: compact MCP tests pass; dashboard and loop-runner review tests remain green against the full method.

- [ ] **Step 7: Commit Task 2**

```bash
git add src/coordination_memory_mcp/store.py src/coordination_memory_mcp/server.py tests/test_coordination_memory.py tests/test_server.py
git commit -m "feat: scope MCP review discovery by team"
```

---

### Task 3: Required Team Scope, Compact Snapshot, and Contract Summaries

**Files:**
- Modify: `src/coordination_memory_mcp/store.py:1660-1915`
- Modify: `src/coordination_memory_mcp/server.py:419-474`
- Modify: `src/coordination_memory_mcp/server.py:703-720`
- Modify: `tests/test_coordination_memory.py`
- Modify: `tests/test_acceptance_contracts.py:840-920`
- Modify: `tests/test_human_attention_store.py`
- Modify: `tests/test_server.py`

**Interfaces:**
- Consumes: full `get_snapshot()` and `list_contracts()` remain unchanged for internal consumers.
- Produces: `get_snapshot_compact(team_id: str) -> dict[str, Any]`.
- Produces: `list_contracts_compact(team_id: str) -> dict[str, Any]`.
- Changes MCP signatures so `get_team_board`, `get_snapshot`, `list_contracts`, and `get_attention_board` require `team_id`; Task 2 already made `list_pending_reviews` required.

- [ ] **Step 1: Add failing compact snapshot and contract tests**

Seed accepted assignments and accepted/open contracts in two teams. Assert the exact top-level snapshot shape and team isolation:

```python
snapshot = memory.get_snapshot_compact("team-a")
assert set(snapshot) == {
    "schema_version",
    "generated_at",
    "team_id",
    "active_assignments",
    "accepted_contracts",
    "open_governance",
}
assert snapshot["schema_version"] == (
    "agent_team.collaboration.compact_team_snapshot.v1"
)
assert set(snapshot["active_assignments"]["task-a"]) == {
    "status",
    "title",
    "revision",
    "accepted_event_id",
    "accepted_by",
    "accepted_at",
}
assert set(snapshot["accepted_contracts"]["contract-a"]) == {
    "status",
    "title",
    "revision",
    "acceptor_actor_id",
    "decided_at",
}
assert "payload" not in json.dumps(snapshot)
assert "team-b" not in json.dumps(snapshot)
```

For compact contracts assert:

```python
listed = memory.list_contracts_compact("team-a")
assert listed == {
    "team_id": "team-a",
    "contracts": [
        {
            "contract_id": "contract-a",
            "title": "Contract A",
            "status": "accepted",
            "revision": accepted_revision,
        }
    ],
}
```

Seed 257 contract rows and assert every ID is returned exactly once. Known empty teams return empty maps/lists; unknown teams raise the exact team-not-found error.

- [ ] **Step 2: Run compact projection tests and verify RED**

Run:

```bash
uv run pytest tests/test_coordination_memory.py tests/test_acceptance_contracts.py -k 'compact_snapshot or compact_contract' -v
```

Expected: failures report missing compact snapshot and contract methods.

- [ ] **Step 3: Implement team-filtered compact snapshot SQL**

Validate `_get_team(team_id)` first. Retrieve accepted assignments without materializing reviewed payloads by selecting the JSON subfields in SQLite:

```sql
select a.assignment_id,
       a.title,
       a.revision,
       json_extract(d.payload_json, '$.reviewed_event.event_id') as accepted_event_id,
       d.actor_id as accepted_by,
       d.created_at as accepted_at
from events d
join assignments a
  on a.assignment_id = json_extract(d.payload_json, '$.reviewed_event.assignment_id')
where d.team_id = ?
  and d.event_type = 'integrator_review'
  and d.status = 'integrator_accepted'
order by d.created_at, d.sequence
```

Select acceptance contracts with `where team_id = ?`. Return only the fields fixed by the design. For open governance contracts, calculate `failing_invariants` and `open_blocker` using their contract IDs; never query unrelated teams.

- [ ] **Step 4: Implement compact contract summaries**

The result construction is exactly:

```python
return {
    "team_id": team_id,
    "contracts": [
        {
            "contract_id": row["contract_id"],
            "title": row["title"],
            "status": row["status"],
            "revision": row["revision"],
        }
        for row in rows
    ],
}
```

The SQL query selects those four columns and filters by `team_id` without a result limit.

- [ ] **Step 5: Add failing MCP schema and empty-team tests**

Inspect all five tools through `mcp.list_tools()`:

```python
for name in {
    "get_team_board",
    "list_pending_reviews",
    "get_snapshot",
    "list_contracts",
    "get_attention_board",
}:
    schema = tools[name].inputSchema
    assert "team_id" in schema["required"]
    assert schema["properties"]["team_id"]["type"] == "string"
    assert "default" not in schema["properties"]["team_id"]
```

Through actual `call_tool()` calls, assert missing and array-valued IDs fail. Assert `"team-a,team-b"` is treated as one literal unknown ID and reports `team not found: team-a,team-b`. For a known empty team assert exact board, review, snapshot, contract, and attention empty shapes.

Seed more than 256 assignments, accepted snapshot entries, and attention items
for one team. Assert every expected assignment/event ID is returned exactly
once by its compact MCP read. Together with the 257-contract test, this proves
all team collections are complete rather than silently capped.

- [ ] **Step 6: Wire required team-scoped MCP reads**

Use these exact required signatures and compact delegates:

```python
def get_snapshot(team_id: str) -> dict[str, Any]:
    return memory.get_snapshot_compact(team_id)

def get_team_board(
    team_id: str,
    status: Annotated[
        AssignmentStatus | None,
        Field(
            description=(
                "Filter by one exact assignment status. "
                "Omit to exclude accepted, rejected, cancelled, "
                "and superseded assignments."
            )
        ),
    ] = None,
) -> dict[str, Any]:
    return memory.get_team_board_compact(team_id=team_id, status=status)

def get_attention_board(
    team_id: str,
    target: str = "human",
    include_green: bool = False,
) -> dict[str, Any]:
    return memory.get_attention_board(team_id, target, include_green)

def list_contracts(team_id: str) -> dict[str, Any]:
    return memory.list_contracts_compact(team_id)
```

Keep this status `Annotated` definition inline. Update docstrings to say “one
exact team ID” and direct team discovery to `get_workspace_detail`.

- [ ] **Step 7: Prove full internal snapshot/export/detail compatibility**

Assert the existing full snapshot still has schema `agent_team.collaboration.snapshot.v1`, global `workspaces`, global `teams`, `accepted_events`, and accepted payload sentinels. Assert `export_git_projection()` writes that same full schema. Through real MCP calls, assert `get_assignment_detail`, `get_run_detail`, and `get_contract_detail` retain large payload/metadata sentinels, full timelines, goal, invariants, deviations, verification history, and events.

Run:

```bash
uv run pytest tests/test_coordination_memory.py tests/test_acceptance_contracts.py tests/test_human_attention_store.py tests/test_server.py -k 'snapshot or contract or attention or team_board or required_team' -v
```

Expected: selected compact, schema, empty-team, and full-compatibility tests pass.

- [ ] **Step 8: Commit Task 3**

```bash
git add src/coordination_memory_mcp/store.py src/coordination_memory_mcp/server.py tests/test_coordination_memory.py tests/test_acceptance_contracts.py tests/test_human_attention_store.py tests/test_server.py
git commit -m "feat: require team scope for compact MCP reads"
```

---

### Task 4: Compact Event Acknowledgements

**Files:**
- Modify: `src/coordination_memory_mcp/store.py:694-1500`
- Modify: `src/coordination_memory_mcp/server.py:158-380`
- Modify: `tests/test_coordination_memory.py:620-745`
- Modify: `tests/test_human_attention_store.py`
- Modify: `tests/test_server.py`

**Interfaces:**
- Consumes: full event dictionaries returned by event-producing store writes.
- Produces: `CoordinationMemory.project_event_ack(event: dict[str, Any]) -> dict[str, Any]`.
- Changes `record_run_binding()` to return its inserted full `run_binding_recorded` event instead of `get_run_detail()`.
- Changes eleven enumerated MCP write wrappers to return the ten-field acknowledgement.

- [ ] **Step 1: Add failing store tests for acknowledgement projection**

For an assignment event whose assignment later advances, assert:

```python
ack = memory.project_event_ack(original_event)
assert set(ack) == {
    "sequence",
    "event_id",
    "assignment_id",
    "run_id",
    "event_type",
    "status",
    "reviewed_event_id",
    "assignment_revision",
    "current_assignment_revision",
    "created_at",
}
assert ack["assignment_revision"] == original_event["assignment_revision"]
assert ack["current_assignment_revision"] == latest_revision
```

For a contract event returned by `get_event_detail`, assert both revision fields and all assignment/run/review references are present and nullable as specified.

- [ ] **Step 2: Add a failing `record_run_binding` return-contract test**

Update the existing test to prove the state change and exact full event return:

```python
event = memory.record_run_binding(
    run_id=run_id,
    actor_id="agent-a",
    actor_role="agent",
    binding_patch={"cursor": "turn-9"},
    event_payload={"reason": "sync"},
)
assert event["event_type"] == "run_binding_recorded"
assert event["payload"] == {
    "binding_patch": {"cursor": "turn-9"},
    "event_payload": {"reason": "sync"},
}
assert memory.get_run_detail(run_id)["run"]["metadata"]["cursor"] == "turn-9"
```

- [ ] **Step 3: Run acknowledgement store tests and verify RED**

Run:

```bash
uv run pytest tests/test_coordination_memory.py -k 'event_ack or record_run_binding' -v
```

Expected: the projection method is missing and `record_run_binding` still returns a run timeline.

- [ ] **Step 4: Implement the acknowledgement projection and binding return**

Implement the stable field projection without mutating the supplied event:

```python
def project_event_ack(self, event: dict[str, Any]) -> dict[str, Any]:
    current_assignment_revision = None
    assignment_id = event["assignment_id"]
    if assignment_id is not None:
        with self._connect() as conn:
            row = conn.execute(
                "select revision from assignments where assignment_id = ?",
                (assignment_id,),
            ).fetchone()
        if row is None:
            raise ValidationError(f"assignment not found: {assignment_id}")
        current_assignment_revision = row["revision"]
    return {
        "sequence": event["sequence"],
        "event_id": event["event_id"],
        "assignment_id": assignment_id,
        "run_id": event["run_id"],
        "event_type": event["event_type"],
        "status": event["status"],
        "reviewed_event_id": event["reviewed_event_id"],
        "assignment_revision": event["assignment_revision"],
        "current_assignment_revision": current_assignment_revision,
        "created_at": event["created_at"],
    }
```

In `record_run_binding`, capture and return the inserted event:

```python
event = self._insert_run_event(
    conn,
    run=run,
    assignment=assignment,
    event_type="run_binding_recorded",
    actor_id=actor_id,
    actor_role=actor_role,
    payload={
        "binding_patch": binding_patch,
        "event_payload": event_payload or {},
    },
    reviewed_event_id=None,
    created_at=now,
)
return event
```

- [ ] **Step 5: Add failing actual-MCP acknowledgement tests**

Use real stores and `mcp.call_tool()` calls, not mocked wrappers. Exercise all enumerated tools:

```python
EVENT_ACK_TOOLS = {
    "append_event",
    "submit_handoff",
    "heartbeat_run",
    "checkpoint_run",
    "raise_attention",
    "record_run_binding",
    "request_intervention",
    "respond_intervention",
    "review_event",
    "accept_event",
    "reject_event",
}
```

For each returned structured value, assert the exact ten keys and absence of payload, actor, safety label, metadata, run detail, and event history. Use independent assignments for the three mutually exclusive decision tools.

For `checkpoint_run` and `raise_attention`, call the same client update twice, assert exactly equal acknowledgements including `event_id` and `sequence`, and compare the ledger event count before/after the retry. Then advance the assignment with another write, retry the idempotent operation, and assert only `current_assignment_revision` changes.

- [ ] **Step 6: Wrap exactly the eleven MCP write returns**

Add a local helper inside `build_mcp_server`:

```python
def event_ack(event: dict[str, Any]) -> dict[str, Any]:
    return memory.project_event_ack(event)
```

Wrap the return values of `append_event`, `submit_handoff`, `heartbeat_run`, `checkpoint_run`, `raise_attention`, `record_run_binding`, `request_intervention`, `respond_intervention`, `review_event`, `accept_event`, and `reject_event`. Do not wrap `claim_assignment` or any actor/workspace/team/assignment/contract mutation.

- [ ] **Step 7: Verify GREEN and unchanged store semantics**

Run:

```bash
uv run pytest tests/test_coordination_memory.py tests/test_human_attention_store.py tests/test_server.py -k 'event_ack or binding or heartbeat or checkpoint or attention or intervention or handoff or review_event or accept_event or reject_event' -v
```

Expected: actual MCP calls return compact acknowledgements, direct store calls remain full events, binding persistence remains correct, and idempotent retries insert no duplicate events.

- [ ] **Step 8: Commit Task 4**

```bash
git add src/coordination_memory_mcp/store.py src/coordination_memory_mcp/server.py tests/test_coordination_memory.py tests/test_human_attention_store.py tests/test_server.py
git commit -m "feat: return compact MCP event acknowledgements"
```

---

### Task 5: Agent Guidance, Documentation, and Version 0.2.8

**Files:**
- Modify: `src/coordination_memory_mcp/templates/AGENTS.section.md`
- Modify: `src/coordination_memory_mcp/templates/claude-skill.md`
- Modify: `src/coordination_memory_mcp/templates/copilot-instructions.md`
- Modify: `src/coordination_memory_mcp/templates/cursor.mdc`
- Modify: `README.md`
- Modify: `docs/tools.md`
- Modify: `CHANGELOG.md`
- Modify: `pyproject.toml`
- Modify: `uv.lock`
- Modify: `tests/test_cli.py`

**Interfaces:**
- Consumes: final MCP signatures and response contracts from Tasks 1-4.
- Produces: generated instructions that teach `list_workspaces` → `get_workspace_detail` → required `team_id` → explicit ID detail flow.
- Produces: package metadata version `0.2.8`.

- [ ] **Step 1: Add failing generated-guidance tests**

Extend `test_init_documents_compact_team_board_contract` or add a focused test. Every generated Agent file must include these behavioral statements:

```python
for generated_file in generated:
    text = generated_file.read_text()
    assert "`get_workspace_detail`" in text
    assert "required `team_id`" in text
    assert "`list_pending_reviews`" in text
    assert "`get_event_detail`" in text
    assert "compact acknowledgement" in text
```

The canonical `AGENTS.md` output must also state that no pagination is used and one exact team is selected before high-volume reads.

- [ ] **Step 2: Run guidance tests and verify RED**

Run:

```bash
uv run pytest tests/test_cli.py -k 'compact or guidance' -v
```

Expected: failures identify the missing discovery, detail, and acknowledgement guidance.

- [ ] **Step 3: Update all user and Agent documentation**

Document these exact contracts in the four templates, README tool table/workflow, and `docs/tools.md`:

```text
1. list_workspaces discovers compact workspace IDs.
2. get_workspace_detail(workspace_id) returns compact teams and assignment counts.
3. Choose one team and pass required team_id to get_team_board,
   list_pending_reviews, get_snapshot, list_contracts, and get_attention_board.
4. Use get_event_detail, get_assignment_detail, get_run_detail, or
   get_contract_detail only after choosing a specific ID.
5. Event-producing writes return a compact acknowledgement without payload echo.
```

State that `get_team_board.status` remains one exact optional status and that omitting it excludes accepted/rejected/cancelled/superseded assignments. Do not document pagination parameters.

- [ ] **Step 4: Add the breaking-change changelog entry and bump version**

Under `[Unreleased]`, describe compact workspace/review/snapshot/contract responses, mandatory team scope, `get_event_detail`, and compact write acknowledgements. Change:

```toml
version = "0.2.8"
```

Then run:

```bash
uv lock
```

Verify both `pyproject.toml` and the root package entry in `uv.lock` contain `0.2.8`.

- [ ] **Step 5: Verify documentation tests and formatting**

Run:

```bash
uv run pytest tests/test_cli.py -v
uv run ruff check src/coordination_memory_mcp/templates tests/test_cli.py
```

Expected: generated guidance tests pass and no Python lint errors are reported.

- [ ] **Step 6: Commit Task 5**

```bash
git add src/coordination_memory_mcp/templates README.md docs/tools.md CHANGELOG.md pyproject.toml uv.lock tests/test_cli.py
git commit -m "chore: prepare compact MCP response release"
```

---

## Final Regression and Local Installation

- [ ] Run the complete Python suite:

```bash
uv run pytest -q
```

- [ ] Run lint, format verification, and type checking:

```bash
uv run ruff check .
uv run ruff format --check .
uv run mypy src
```

- [ ] Run the JavaScript regression suite defined by the project:

```bash
npm test
```

- [ ] Inspect the actual MCP schemas and structured responses with the contract tests:

```bash
uv run pytest tests/test_server.py -v
```

- [ ] Rerun the payload-contract tests that seed large sentinels, more than 256
  rows, empty teams, and unrelated-team records:

```bash
uv run pytest tests/test_coordination_memory.py tests/test_acceptance_contracts.py tests/test_server.py -k 'compact or required_team or event_detail' -v
```

Expected: all selected tests pass with no sentinel, pagination, duplicate-ID,
or cross-team assertion failures.

- [ ] Reinstall the local tool from the current checkout:

```bash
uv tool install --editable . --force
comem --version
```

Expected installed version: `0.2.8`.

- [ ] Run a final whole-branch subagent review against the design specification and this implementation plan. Resolve every Critical/Important finding, then rerun the affected tests and the complete regression gates.
