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


def test_review_discovery_mcp_tools_are_team_scoped_and_split_summary_from_detail(
    tmp_path: Path,
) -> None:
    """Removing required scalar inputs or exposing full review payloads must fail this test."""
    memory = open_memory(tmp_path)
    memory.create_team(
        team_id="team-a",
        workspace_id="workspace-a",
        name="Team A",
        owner_actor_id="integrator",
    )
    assignment = memory.create_assignment(
        assignment_id="review-tool-assignment",
        title="Review tool assignment",
        actor_id="integrator",
        actor_role="integrator",
        base_revision=0,
        workspace_id="workspace-a",
        team_id="team-a",
    )
    claimed = memory.claim_assignment(
        assignment_id=assignment["assignment_id"],
        actor_id="review-tool-agent",
        actor_role="agent",
        base_revision=assignment["revision"],
    )
    event = memory.submit_handoff(
        assignment_id=assignment["assignment_id"],
        actor_id="review-tool-agent",
        actor_role="agent",
        base_revision=claimed["revision"],
        payload={"summary": "MCP_REVIEW_PAYLOAD_SENTINEL" + "x" * 4096},
    )
    mcp = build_mcp_server(memory)
    tools = {tool.name: tool for tool in asyncio.run(mcp.list_tools())}

    review_schema = tools["list_pending_reviews"].inputSchema
    assert review_schema["required"] == ["team_id"]
    assert review_schema["properties"]["team_id"]["type"] == "string"
    assert "default" not in review_schema["properties"]["team_id"]
    event_schema = tools["get_event_detail"].inputSchema
    assert event_schema["required"] == ["event_id"]
    assert set(event_schema["properties"]) == {"event_id"}
    assert event_schema["properties"]["event_id"]["type"] == "string"
    assert "default" not in event_schema["properties"]["event_id"]

    with pytest.raises(ToolError, match="Input should be"):
        asyncio.run(mcp.call_tool("list_pending_reviews", {"team_id": ["team-a"]}))

    _content, compact = asyncio.run(
        mcp.call_tool("list_pending_reviews", {"team_id": "team-a"})
    )
    assert compact == {
        "team_id": "team-a",
        "reviews": [
            {
                "event_id": event["event_id"],
                "assignment_id": assignment["assignment_id"],
                "assignment_title": "Review tool assignment",
                "run_id": claimed["active_run_id"],
                "event_type": "handoff_submitted",
                "status": "completed_gate_passed",
                "actor_id": "review-tool-agent",
                "current_assignment_revision": event["assignment_revision"],
                "created_at": event["created_at"],
            }
        ],
    }
    assert "MCP_REVIEW_PAYLOAD_SENTINEL" not in str(compact)

    _content, detail = asyncio.run(mcp.call_tool("get_event_detail", {"event_id": event["event_id"]}))
    assert detail["payload"] == {"summary": "MCP_REVIEW_PAYLOAD_SENTINEL" + "x" * 4096}
    assert detail["current_assignment_revision"] == event["assignment_revision"]
