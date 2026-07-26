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
    assert (
        "Omit to exclude accepted, rejected, cancelled, and superseded"
        in status_schema["description"]
    )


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


def test_compact_workspace_mcp_tools_return_compact_projections(tmp_path: Path) -> None:
    memory = open_memory(tmp_path)
    memory.register_workspace(
        workspace_id="ws-compact",
        name="Compact Workspace",
        metadata={"payload": "PAYLOAD_SENTINEL"},
    )
    memory.create_team(
        team_id="team-compact",
        workspace_id="ws-compact",
        name="Compact Team",
        owner_actor_id="integrator",
        settings={"payload": "PAYLOAD_SENTINEL"},
    )
    memory.create_assignment(
        assignment_id="assignment-compact",
        title="Compact assignment",
        actor_id="integrator",
        actor_role="integrator",
        base_revision=0,
        workspace_id="ws-compact",
        team_id="team-compact",
        metadata={"payload": "PAYLOAD_SENTINEL"},
    )
    mcp = build_mcp_server(memory)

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
    assert set(detail) == {"workspace", "teams", "assignment_counts", "assignment_total"}
    assert "assignments" not in detail
