from __future__ import annotations

import asyncio
import json
import sqlite3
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


def test_high_volume_read_tools_require_one_scalar_team_id(tmp_path: Path) -> None:
    memory = open_memory(tmp_path)
    memory.create_team(
        team_id="empty-team",
        workspace_id="empty-workspace",
        name="Empty Team",
        owner_actor_id="integrator",
    )
    mcp = build_mcp_server(memory)
    tool_names = {
        "get_team_board",
        "list_pending_reviews",
        "get_snapshot",
        "list_contracts",
        "get_attention_board",
    }
    tools = {tool.name: tool for tool in asyncio.run(mcp.list_tools())}

    for name in tool_names:
        schema = tools[name].inputSchema
        assert "team_id" in schema["required"]
        assert schema["properties"]["team_id"]["type"] == "string"
        assert "default" not in schema["properties"]["team_id"]
        with pytest.raises(ToolError, match="Field required"):
            asyncio.run(mcp.call_tool(name, {}))
        with pytest.raises(ToolError, match="Input should be"):
            asyncio.run(mcp.call_tool(name, {"team_id": ["empty-team"]}))

    with pytest.raises(ToolError, match="team not found: team-a,team-b"):
        asyncio.run(mcp.call_tool("get_snapshot", {"team_id": "team-a,team-b"}))


def test_high_volume_read_tools_preserve_exact_empty_team_shapes(tmp_path: Path) -> None:
    memory = open_memory(tmp_path)
    memory.create_team(
        team_id="empty-team",
        workspace_id="empty-workspace",
        name="Empty Team",
        owner_actor_id="integrator",
    )
    mcp = build_mcp_server(memory)

    results = {
        name: asyncio.run(mcp.call_tool(name, {"team_id": "empty-team"}))[1]
        for name in (
            "get_team_board",
            "list_pending_reviews",
            "get_snapshot",
            "list_contracts",
            "get_attention_board",
        )
    }

    assert results["get_team_board"] == {"team_id": "empty-team", "assignments": []}
    assert results["list_pending_reviews"] == {"team_id": "empty-team", "reviews": []}
    assert results["get_snapshot"] == {
        "schema_version": "agent_team.collaboration.compact_team_snapshot.v1",
        "generated_at": results["get_snapshot"]["generated_at"],
        "team_id": "empty-team",
        "active_assignments": {},
        "accepted_contracts": {},
        "open_governance": {},
    }
    assert results["list_contracts"] == {"team_id": "empty-team", "contracts": []}
    assert results["get_attention_board"] == {
        "team_id": "empty-team",
        "target": "human",
        "counts": {"red": 0, "yellow": 0, "green": 0},
        "items": [],
        "digest": {
            "interval_minutes": 60,
            "channel": "product_inbox",
            "group_by": ["owner", "project", "assignment"],
        },
    }


def test_compact_team_mcp_collections_are_not_capped_at_256(tmp_path: Path) -> None:
    memory = open_memory(tmp_path)
    memory.create_team(
        team_id="bulk-team",
        workspace_id="bulk-workspace",
        name="Bulk Team",
        owner_actor_id="integrator",
    )
    expected_assignment_ids = {f"accepted-{index:03d}" for index in range(257)}
    expected_attention_ids = {f"attention-event-{index:03d}" for index in range(257)}
    for assignment_id in sorted(expected_assignment_ids):
        memory.create_assignment(
            assignment_id=assignment_id,
            title=assignment_id,
            actor_id="integrator",
            actor_role="integrator",
            base_revision=0,
            workspace_id="bulk-workspace",
            team_id="bulk-team",
        )
    for index in range(257):
        memory.create_assignment(
            assignment_id=f"attention-{index:03d}",
            title=f"attention-{index:03d}",
            actor_id="integrator",
            actor_role="integrator",
            base_revision=0,
            workspace_id="bulk-workspace",
            team_id="bulk-team",
        )

    with sqlite3.connect(memory.db_path) as conn:
        conn.executemany(
            "update assignments set status = 'accepted', revision = 2 where assignment_id = ?",
            [(assignment_id,) for assignment_id in sorted(expected_assignment_ids)],
        )
        conn.executemany(
            """
            insert into events (
                event_id, workspace_id, team_id, assignment_id, run_id,
                event_type, status, actor_id, actor_role, payload_json,
                reviewed_event_id, assignment_revision, safety_label, created_at
            ) values (?, 'bulk-workspace', 'bulk-team', ?, null,
                      'integrator_review', 'integrator_accepted', 'integrator',
                      'integrator', ?, null, 2, 'internal', ?)
            """,
            [
                (
                    f"decision-{index:03d}",
                    assignment_id,
                    json.dumps(
                        {
                            "decision_note": "accepted",
                            "reviewed_event": {
                                "event_id": f"reviewed-{index:03d}",
                                "assignment_id": assignment_id,
                            },
                        }
                    ),
                    f"2026-01-01T00:{index // 60:02d}:{index % 60:02d}+00:00",
                )
                for index, assignment_id in enumerate(sorted(expected_assignment_ids))
            ],
        )
        conn.executemany(
            """
            insert into events (
                event_id, workspace_id, team_id, assignment_id, run_id,
                event_type, status, actor_id, actor_role, payload_json,
                reviewed_event_id, assignment_revision, safety_label, created_at
            ) values (?, 'bulk-workspace', 'bulk-team', ?, ?,
                      'attention_raised', 'observed', 'agent', 'agent', ?,
                      null, 1, 'internal', ?)
            """,
            [
                (
                    f"attention-event-{index:03d}",
                    f"attention-{index:03d}",
                    f"attention-run-{index:03d}",
                    json.dumps(
                        {
                            "client_update_id": f"attention-update-{index:03d}",
                            "attention": {
                                "level": "yellow",
                                "target": "human",
                                "blocking": False,
                                "dedupe_key": f"attention-{index:03d}",
                                "reason_code": "needs_context",
                                "why_now": "Context is needed",
                                "recommended_action": "Provide context",
                                "source_event_ids": [],
                            },
                        }
                    ),
                    f"2026-01-02T00:{index // 60:02d}:{index % 60:02d}+00:00",
                )
                for index in range(257)
            ],
        )

    mcp = build_mcp_server(memory)
    _content, board = asyncio.run(
        mcp.call_tool("get_team_board", {"team_id": "bulk-team", "status": "accepted"})
    )
    _content, snapshot = asyncio.run(mcp.call_tool("get_snapshot", {"team_id": "bulk-team"}))
    _content, attention = asyncio.run(
        mcp.call_tool("get_attention_board", {"team_id": "bulk-team"})
    )

    board_ids = [item["assignment_id"] for item in board["assignments"]]
    assert len(board_ids) == 257
    assert set(board_ids) == expected_assignment_ids
    assert len(snapshot["active_assignments"]) == 257
    assert set(snapshot["active_assignments"]) == expected_assignment_ids
    attention_ids = [item["event_id"] for item in attention["items"]]
    assert len(attention_ids) == 257
    assert set(attention_ids) == expected_attention_ids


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
