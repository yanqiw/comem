# Compact `get_team_board` Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Replace the unbounded full-assignment MCP `get_team_board` response with a compact, flat, exact-status-filtered assignment list while preserving the existing web dashboard and loop-runner board.

**Architecture:** Add a dedicated compact projection in `CoordinationMemory` that selects only assignment ID, title, and status. Keep the existing store-level `get_team_board` unchanged for the HTTP console and loop runner, and route only the MCP tool through the compact projection. Define assignment statuses once as a shared `Literal` so FastMCP advertises valid enum values while the store derives its runtime validation set from the same source.

**Tech Stack:** Python 3.11+, SQLite, FastMCP 1.27+, Pydantic 2, pytest, Ruff, mypy

## Global Constraints

- `status` accepts exactly one assignment status; arrays, aliases, and comma-separated values are invalid.
- Omitting `status` returns `proposed`, `ready`, `claimed`, `running`, `awaiting_human`, `awaiting_approval`, `awaiting_review`, `needs_fix`, and `blocked` assignments.
- Omitting `status` excludes `accepted`, `rejected`, `cancelled`, and `superseded` assignments.
- Explicit filters may request any valid status, including `accepted`, `rejected`, `cancelled`, and `superseded`.
- Each MCP assignment item contains exactly `assignment_id`, `title`, and `status`.
- The MCP response is `{"team_id": <id>, "assignments": [...]}` with no `team` or `lanes` object.
- There is no pagination, cursor, truncation, derived count, or result limit in this change.
- Preserve current ordering: `priority DESC, created_at ASC, assignment_id ASC`.
- Preserve the existing web dashboard `/api/board` response and loop-runner behavior.
- Full assignment data remains available through `get_assignment_detail`.

---

## File Structure

- `src/coordination_memory_mcp/store.py`: own the shared assignment-status type, derived validation set, default compact statuses, and compact SQLite projection.
- `src/coordination_memory_mcp/server.py`: build a testable FastMCP server and expose the compact tool with an enum-bearing input schema.
- `tests/test_coordination_memory.py`: verify compact store filtering, exact item shape, validation, and ordering without changing legacy board tests.
- `tests/test_server.py`: verify FastMCP schema discovery and end-to-end tool responses without starting stdio transport.
- `src/coordination_memory_mcp/templates/AGENTS.section.md`: document the compact-board-then-detail agent workflow.
- `src/coordination_memory_mcp/templates/claude-skill.md`: mirror the compact board guidance for Claude scaffolding.
- `src/coordination_memory_mcp/templates/cursor.mdc`: mirror the compact board guidance for Cursor scaffolding.
- `src/coordination_memory_mcp/templates/copilot-instructions.md`: mirror the compact board guidance for Copilot scaffolding.
- `tests/test_cli.py`: verify every scaffolded agent instruction contains the new guidance.
- `README.md`, `docs/tools.md`, `CHANGELOG.md`: publish the MCP contract and identify the response-shape change.

---

### Task 1: Shared Status Type and Compact Store Projection

**Files:**
- Modify: `src/coordination_memory_mcp/store.py:1-34,1646-1687`
- Test: `tests/test_coordination_memory.py:1-25` and append compact-board tests near the existing board tests

**Interfaces:**
- Consumes: the existing `CoordinationMemory._get_team`, `_connect`, `ValidationError`, and `assignments` table.
- Produces: `AssignmentStatus`, `ASSIGNMENT_STATUSES`, `DEFAULT_COMPACT_BOARD_STATUSES`, and `CoordinationMemory.get_team_board_compact(team_id: str, status: AssignmentStatus | None = None) -> dict[str, Any]`.

- [ ] **Step 1: Write compact projection test helpers and failing behavior tests**

Add these imports and helpers to `tests/test_coordination_memory.py`:

```python
from typing import Any

from coordination_memory_mcp.store import (
    ASSIGNMENT_STATUSES,
    AuthorizationError,
    CoordinationMemory,
    LeaseConflictError,
    StaleRevisionError,
    ValidationError,
)

DEFAULT_COMPACT_STATUSES = {
    "proposed",
    "ready",
    "claimed",
    "running",
    "awaiting_human",
    "awaiting_approval",
    "awaiting_review",
    "needs_fix",
    "blocked",
}


def seed_assignment_status(
    memory: CoordinationMemory,
    *,
    assignment_id: str,
    status: str,
    priority: int = 0,
    created_at: str | None = None,
) -> None:
    memory.create_assignment(
        assignment_id=assignment_id,
        title=f"Title for {assignment_id}",
        actor_id="integrator",
        actor_role="integrator",
        base_revision=0,
        allowed_paths=["src/**"],
        acceptance_criteria=["tests pass"],
        metadata={"context": "large detail that must not appear on the board"},
    )
    with sqlite3.connect(memory.db_path) as conn:
        if created_at is None:
            conn.execute(
                "update assignments set status = ?, priority = ? where assignment_id = ?",
                (status, priority, assignment_id),
            )
        else:
            conn.execute(
                """
                update assignments
                set status = ?, priority = ?, created_at = ?
                where assignment_id = ?
                """,
                (status, priority, created_at, assignment_id),
            )
```

Append these tests:

```python
def test_compact_team_board_default_excludes_historical_terminal_statuses(
    tmp_path: Path,
) -> None:
    memory = open_memory(tmp_path)
    for status in sorted(ASSIGNMENT_STATUSES):
        seed_assignment_status(
            memory,
            assignment_id=f"task-{status}",
            status=status,
        )

    result = memory.get_team_board_compact("default")

    assert result["team_id"] == "default"
    assert {item["status"] for item in result["assignments"]} == DEFAULT_COMPACT_STATUSES
    assert all(
        set(item) == {"assignment_id", "title", "status"}
        for item in result["assignments"]
    )


@pytest.mark.parametrize("status", sorted(ASSIGNMENT_STATUSES))
def test_compact_team_board_filters_one_exact_status(tmp_path: Path, status: str) -> None:
    memory = open_memory(tmp_path)
    for candidate in sorted(ASSIGNMENT_STATUSES):
        seed_assignment_status(
            memory,
            assignment_id=f"task-{candidate}",
            status=candidate,
        )

    result = memory.get_team_board_compact("default", status=status)  # type: ignore[arg-type]

    assert result == {
        "team_id": "default",
        "assignments": [
            {
                "assignment_id": f"task-{status}",
                "title": f"Title for task-{status}",
                "status": status,
            }
        ],
    }


@pytest.mark.parametrize("status", ["unknown", "ready,running", ["ready"]])
def test_compact_team_board_rejects_invalid_or_multi_status_values(
    tmp_path: Path,
    status: Any,
) -> None:
    memory = open_memory(tmp_path)

    with pytest.raises(ValidationError, match="expected one exact status"):
        memory.get_team_board_compact("default", status=status)


def test_compact_team_board_rejects_unknown_team(tmp_path: Path) -> None:
    memory = open_memory(tmp_path)

    with pytest.raises(ValidationError, match="team not found: missing"):
        memory.get_team_board_compact("missing")


def test_compact_team_board_preserves_board_ordering(tmp_path: Path) -> None:
    memory = open_memory(tmp_path)
    seed_assignment_status(
        memory,
        assignment_id="low-old",
        status="ready",
        priority=0,
        created_at="2026-01-01T00:00:00+00:00",
    )
    seed_assignment_status(
        memory,
        assignment_id="low-new",
        status="ready",
        priority=0,
        created_at="2026-01-02T00:00:00+00:00",
    )
    seed_assignment_status(
        memory,
        assignment_id="high-new",
        status="ready",
        priority=10,
        created_at="2026-01-03T00:00:00+00:00",
    )

    result = memory.get_team_board_compact("default", status="ready")

    assert [item["assignment_id"] for item in result["assignments"]] == [
        "high-new",
        "low-old",
        "low-new",
    ]
```

- [ ] **Step 2: Run the focused tests and verify the new API is missing**

Run:

```bash
uv run pytest tests/test_coordination_memory.py -k compact_team_board -v
```

Expected: FAIL because `CoordinationMemory` has no `get_team_board_compact` method.

- [ ] **Step 3: Define the shared status type and derived status collections**

Replace the `typing` import and current handwritten `ASSIGNMENT_STATUSES` set in `store.py` with:

```python
from typing import Any, Literal, TypeAlias, get_args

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

ASSIGNMENT_STATUSES: set[str] = set(get_args(AssignmentStatus))

DEFAULT_COMPACT_BOARD_STATUSES: tuple[AssignmentStatus, ...] = (
    "proposed",
    "ready",
    "claimed",
    "running",
    "awaiting_human",
    "awaiting_approval",
    "awaiting_review",
    "needs_fix",
    "blocked",
)
```

Keep `RUN_STATUSES` and all later constants unchanged.

- [ ] **Step 4: Implement the compact SQLite projection without loading full rows**

Add this method immediately before the existing full `get_team_board` method:

```python
    def get_team_board_compact(
        self,
        team_id: str,
        status: AssignmentStatus | None = None,
    ) -> dict[str, Any]:
        self._get_team(team_id)
        if status is not None and (
            not isinstance(status, str) or status not in ASSIGNMENT_STATUSES
        ):
            valid = ", ".join(sorted(ASSIGNMENT_STATUSES))
            raise ValidationError(
                f"invalid assignment status {status!r}; expected one exact status from: {valid}"
            )

        if status is None:
            placeholders = ", ".join("?" for _ in DEFAULT_COMPACT_BOARD_STATUSES)
            query = f"""
                select assignment_id, title, status
                from assignments
                where team_id = ?
                  and status in ({placeholders})
                order by priority desc, created_at, assignment_id
            """
            parameters: tuple[Any, ...] = (team_id, *DEFAULT_COMPACT_BOARD_STATUSES)
        else:
            query = """
                select assignment_id, title, status
                from assignments
                where team_id = ?
                  and status = ?
                order by priority desc, created_at, assignment_id
            """
            parameters = (team_id, status)

        with self._connect() as conn:
            rows = conn.execute(query, parameters).fetchall()
        return {
            "team_id": team_id,
            "assignments": [
                {
                    "assignment_id": row["assignment_id"],
                    "title": row["title"],
                    "status": row["status"],
                }
                for row in rows
            ],
        }
```

Do not change the existing `get_team_board`; the console and loop runner still depend on its lane-shaped full assignments.

- [ ] **Step 5: Run focused store tests and static checks**

Run:

```bash
uv run pytest tests/test_coordination_memory.py -k compact_team_board -v
uv run ruff check src/coordination_memory_mcp/store.py tests/test_coordination_memory.py
uv run mypy src/coordination_memory_mcp/store.py
```

Expected: all compact-board tests PASS; Ruff and mypy report no errors.

- [ ] **Step 6: Commit the compact store projection**

```bash
git add src/coordination_memory_mcp/store.py tests/test_coordination_memory.py
git commit -m "feat: add compact team board projection"
```

---

### Task 2: FastMCP Enum Schema and Compact Tool Response

**Files:**
- Modify: `src/coordination_memory_mcp/server.py:1-20,424-428,695-699`
- Create: `tests/test_server.py`

**Interfaces:**
- Consumes: `AssignmentStatus`, `CoordinationMemory`, and `CoordinationMemory.get_team_board_compact` from Task 1.
- Produces: `build_mcp_server(memory: CoordinationMemory | None = None) -> FastMCP` and an MCP `get_team_board(team_id="default", status=None)` tool whose JSON Schema exposes the complete status enum.

- [ ] **Step 1: Write failing FastMCP schema and response tests**

Create `tests/test_server.py`:

```python
from __future__ import annotations

import asyncio
from pathlib import Path
from typing import get_args

import pytest
from mcp.server.fastmcp.exceptions import ToolError

from coordination_memory_mcp.server import build_mcp_server
from coordination_memory_mcp.store import AssignmentStatus, CoordinationMemory


def open_memory(tmp_path: Path) -> CoordinationMemory:
    return CoordinationMemory(tmp_path / "coordination.sqlite3")


def test_get_team_board_schema_advertises_exact_status_enum(tmp_path: Path) -> None:
    mcp = build_mcp_server(open_memory(tmp_path))

    tools = {tool.name: tool for tool in asyncio.run(mcp.list_tools())}
    status_schema = tools["get_team_board"].inputSchema["properties"]["status"]
    enum_schema = next(option for option in status_schema["anyOf"] if "enum" in option)

    assert set(enum_schema["enum"]) == set(get_args(AssignmentStatus))
    assert "one exact assignment status" in status_schema["description"]
    assert "Omit to exclude accepted, rejected, cancelled, and superseded" in status_schema[
        "description"
    ]


def test_get_team_board_tool_returns_only_compact_assignment_fields(tmp_path: Path) -> None:
    memory = open_memory(tmp_path)
    memory.create_assignment(
        assignment_id="task-1",
        title="Compact task",
        actor_id="integrator",
        actor_role="integrator",
        base_revision=0,
        allowed_paths=["src/**"],
        acceptance_criteria=["tests pass"],
        metadata={"context": "must not be returned"},
    )
    mcp = build_mcp_server(memory)

    result = asyncio.run(mcp.call_tool("get_team_board", {"team_id": "default"}))
    assert isinstance(result, tuple)
    _content, structured = result

    assert structured == {
        "team_id": "default",
        "assignments": [
            {
                "assignment_id": "task-1",
                "title": "Compact task",
                "status": "ready",
            }
        ],
    }


def test_get_team_board_tool_rejects_multiple_statuses(tmp_path: Path) -> None:
    mcp = build_mcp_server(open_memory(tmp_path))

    with pytest.raises(ToolError, match="Input should be"):
        asyncio.run(
            mcp.call_tool(
                "get_team_board",
                {"team_id": "default", "status": "ready,running"},
            )
        )
```

- [ ] **Step 2: Run the MCP tests and verify the server factory is missing**

Run:

```bash
uv run pytest tests/test_server.py -v
```

Expected: collection FAILS because `build_mcp_server` does not exist.

- [ ] **Step 3: Refactor server construction into a testable factory**

At the top of `server.py`, replace the imports with:

```python
from __future__ import annotations

import os
from pathlib import Path
from typing import Annotated, Any

from mcp.server.fastmcp import FastMCP
from pydantic import Field

from coordination_memory_mcp.store import AssignmentStatus, CoordinationMemory
```

Rename the current `main` function and replace its first four lines with:

```python
def build_mcp_server(memory: CoordinationMemory | None = None) -> FastMCP:
    mcp = FastMCP("P2 Coordination Memory", json_response=True)
    memory = memory or memory_from_env()
```

Keep every existing `@mcp.tool()` registration nested inside this factory. Replace the current final `mcp.run(...)` block with:

```python
    return mcp


def main() -> None:
    build_mcp_server().run(transport="stdio")
```

Keep the existing `if __name__ == "__main__": main()` guard unchanged.

- [ ] **Step 4: Change only the MCP tool to use the compact projection and enum-bearing schema**

Replace the current MCP `get_team_board` definition with:

```python
    @mcp.tool()
    def get_team_board(
        team_id: str = "default",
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
        """Return compact assignment identities and statuses for one team."""

        return memory.get_team_board_compact(team_id=team_id, status=status)
```

Do not change `console.py`; its `/api/board` route must continue to call the full store-level `get_team_board` method.

- [ ] **Step 5: Run MCP, CLI, console, and loop-runner regression tests**

Run:

```bash
uv run pytest tests/test_server.py tests/test_cli.py::test_serve_dispatch -v
uv run pytest tests/test_console.py tests/test_loop_runner.py -q
uv run ruff check src/coordination_memory_mcp/server.py tests/test_server.py
uv run mypy src/coordination_memory_mcp/server.py
```

Expected: all tests PASS; Ruff and mypy report no errors. The console and loop-runner suites confirm the old full board remains intact.

- [ ] **Step 6: Commit the MCP contract change**

```bash
git add src/coordination_memory_mcp/server.py tests/test_server.py
git commit -m "feat: expose compact MCP team board filter"
```

---

### Task 3: Agent Guidance, Public Documentation, and Full Regression

**Files:**
- Modify: `src/coordination_memory_mcp/templates/AGENTS.section.md:30-42,165-176`
- Modify: `src/coordination_memory_mcp/templates/claude-skill.md:13-22`
- Modify: `src/coordination_memory_mcp/templates/cursor.mdc:9-17`
- Modify: `src/coordination_memory_mcp/templates/copilot-instructions.md:7-15`
- Modify: `tests/test_cli.py:90-115`
- Modify: `README.md:240-255`
- Modify: `docs/tools.md:20-34`
- Modify: `CHANGELOG.md:7`

**Interfaces:**
- Consumes: the final MCP contract from Task 2.
- Produces: consistent onboarding and public documentation that tells agents to use the compact board for orientation and `get_assignment_detail` for the full task contract.

- [ ] **Step 1: Write a failing scaffolded-guidance test**

Add to `tests/test_cli.py` immediately after `test_init_writes_all_tools`:

```python
def test_init_documents_compact_team_board_contract(tmp_path) -> None:
    scaffold.run_init(tmp_path)

    generated = [
        tmp_path / "AGENTS.md",
        tmp_path / ".claude/skills/coordination-memory/SKILL.md",
        tmp_path / ".cursor/rules/coordination-memory.mdc",
        tmp_path / ".github/copilot-instructions.md",
    ]
    for path in generated:
        text = path.read_text()
        assert "returns only `assignment_id`, `title`, and `status`" in text
        assert "one exact status" in text
        for status in ("accepted", "rejected", "cancelled", "superseded"):
            assert f"`{status}`" in text
        assert "`get_assignment_detail` for the full task contract" in text
```

- [ ] **Step 2: Run the scaffold test and verify the guidance is absent**

Run:

```bash
uv run pytest tests/test_cli.py::test_init_documents_compact_team_board_contract -v
```

Expected: FAIL on the first missing compact-board sentence.

- [ ] **Step 3: Add identical compact-board guidance to every agent template**

In `AGENTS.section.md`, `claude-skill.md`, `cursor.mdc`, and `copilot-instructions.md`, place this text immediately after the existing orientation sentence:

```markdown
- `get_team_board` returns only `assignment_id`, `title`, and `status`. It accepts
  one exact status; by default it omits `accepted`, `rejected`, `cancelled`, and
  `superseded`. Call `get_assignment_detail` for the full task contract.
```

In `AGENTS.section.md`, also place the same compact contract immediately after the read-model tool-reference list so both the normal flow and reference section are self-contained.

- [ ] **Step 4: Document the public MCP response and breaking shape change**

After the read-model row in both `README.md` and `docs/tools.md`, add:

```markdown
`get_team_board` is an agent-orientation read model. It returns a flat
`assignments` array whose items contain only `assignment_id`, `title`, and
`status`. Pass one exact `status` to filter; omitting it excludes `accepted`,
`rejected`, `cancelled`, and `superseded`. Use `get_assignment_detail` for the
full task contract, run history, and event timeline.
```

Under `CHANGELOG.md` → `[Unreleased]`, add:

```markdown
### Changed
- **Breaking:** `get_team_board` now returns a compact flat assignment list and
  accepts one exact status filter. The default omits accepted, rejected,
  cancelled, and superseded assignments; use `get_assignment_detail` for full
  assignment fields.
```

- [ ] **Step 5: Run documentation, scaffold, and full regression checks**

Run:

```bash
uv run pytest tests/test_cli.py::test_init_documents_compact_team_board_contract -v
uv run pytest -q
uv run ruff check src tests
uv run mypy
git diff --check
```

Expected: all tests PASS; Ruff, mypy, and `git diff --check` report no errors. Existing console and loop-runner tests remain green, proving their full-board response was not changed.

- [ ] **Step 6: Commit documentation and guidance**

```bash
git add CHANGELOG.md README.md docs/tools.md tests/test_cli.py src/coordination_memory_mcp/templates/AGENTS.section.md src/coordination_memory_mcp/templates/claude-skill.md src/coordination_memory_mcp/templates/cursor.mdc src/coordination_memory_mcp/templates/copilot-instructions.md
git commit -m "docs: explain compact team board workflow"
```

---

## Completion Criteria

- The generated FastMCP input schema lists every valid assignment status as an enum and explains the omitted-status behavior.
- Default MCP calls return only default-visible statuses and only three fields per assignment.
- Explicit single-status calls can retrieve accepted and rejected assignments.
- Multi-status-like inputs fail validation.
- The response has no `team`, `lanes`, metadata, paths, criteria, runs, or events.
- `/api/board` and `LoopRunner` still consume the original full lane-shaped store response.
- Agent scaffolding and public docs explain the compact-board-then-detail workflow.
- Targeted tests, the full pytest suite, Ruff, mypy, and whitespace validation all pass.
