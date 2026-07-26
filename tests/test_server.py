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
EVENT_ACK_KEYS = {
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

    _content, compact = asyncio.run(mcp.call_tool("list_pending_reviews", {"team_id": "team-a"}))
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

    _content, detail = asyncio.run(
        mcp.call_tool("get_event_detail", {"event_id": event["event_id"]})
    )
    assert detail["payload"] == {"summary": "MCP_REVIEW_PAYLOAD_SENTINEL" + "x" * 4096}
    assert detail["current_assignment_revision"] == event["assignment_revision"]


def test_event_ack_mcp_tools_return_exact_compact_acknowledgements(tmp_path: Path) -> None:
    """Returning a full event, run detail, or an unwrapped decision must fail this test."""
    memory = open_memory(tmp_path)
    assignment = memory.create_assignment(
        assignment_id="event-ack-mcp",
        title="Exercise event acknowledgement tools",
        actor_id="integrator",
        actor_role="integrator",
        base_revision=0,
    )
    claimed = memory.claim_assignment(
        assignment_id=assignment["assignment_id"],
        actor_id="event-agent",
        actor_role="agent",
        base_revision=assignment["revision"],
    )
    run_id = claimed["active_run_id"]
    mcp = build_mcp_server(memory)
    acknowledgements: dict[str, dict[str, object]] = {}

    def call(name: str, arguments: dict[str, object]) -> dict[str, object]:
        _content, structured = asyncio.run(mcp.call_tool(name, arguments))
        assert set(structured) == EVENT_ACK_KEYS
        assert {
            "payload",
            "actor_id",
            "actor_role",
            "safety_label",
            "metadata",
            "run",
            "events",
        }.isdisjoint(structured)
        acknowledgements[name] = structured
        return structured

    append_ack = call(
        "append_event",
        {
            "assignment_id": assignment["assignment_id"],
            "event_type": "progress_report",
            "status": "observed",
            "actor_id": "event-agent",
            "actor_role": "agent",
            "base_revision": claimed["revision"],
            "payload": {"summary": "initial progress"},
        },
    )
    heartbeat_ack = call(
        "heartbeat_run",
        {
            "run_id": run_id,
            "actor_id": "event-agent",
            "actor_role": "agent",
            "summary": "still working",
        },
    )

    checkpoint_arguments = {
        "run_id": run_id,
        "actor_id": "event-agent",
        "actor_role": "agent",
        "client_update_id": "checkpoint-update-1",
        "source_event_sequence": heartbeat_ack["sequence"],
        "brief": {
            "schema_version": 1,
            "current_goal": "Return compact event acknowledgements",
            "current_stage": "implementing",
            "recent_progress": ["Added actual MCP coverage"],
            "decisions_and_risks": [],
            "human_intervention": {"needed": False, "blocking": False},
            "next_steps": ["Wrap event-producing writes"],
            "context_refs": ["task-4"],
        },
    }
    count_before_checkpoint = len(memory.get_run_detail(run_id)["events"])
    checkpoint_ack = call("checkpoint_run", checkpoint_arguments)
    count_after_checkpoint = len(memory.get_run_detail(run_id)["events"])
    checkpoint_replay = call("checkpoint_run", checkpoint_arguments)
    assert checkpoint_replay == checkpoint_ack
    assert count_after_checkpoint == count_before_checkpoint + 1
    assert len(memory.get_run_detail(run_id)["events"]) == count_after_checkpoint

    append_after_checkpoint = call(
        "append_event",
        {
            "assignment_id": assignment["assignment_id"],
            "event_type": "progress_report",
            "status": "observed",
            "actor_id": "event-agent",
            "actor_role": "agent",
            "base_revision": append_ack["current_assignment_revision"],
            "payload": {"summary": "advanced after checkpoint"},
        },
    )
    count_before_late_checkpoint_replay = len(memory.get_run_detail(run_id)["events"])
    checkpoint_late_replay = call("checkpoint_run", checkpoint_arguments)
    assert {
        key: value
        for key, value in checkpoint_late_replay.items()
        if key != "current_assignment_revision"
    } == {
        key: value for key, value in checkpoint_ack.items() if key != "current_assignment_revision"
    }
    assert (
        checkpoint_late_replay["current_assignment_revision"]
        == (append_after_checkpoint["current_assignment_revision"])
    )
    assert len(memory.get_run_detail(run_id)["events"]) == count_before_late_checkpoint_replay

    attention_arguments = {
        "run_id": run_id,
        "actor_id": "event-agent",
        "actor_role": "agent",
        "client_update_id": "attention-update-1",
        "level": "yellow",
        "target": "human",
        "dedupe_key": "event-ack-risk",
        "reason_code": "needs_review",
        "why_now": "The response boundary changed",
        "recommended_action": "Review the compact acknowledgement",
        "source_event_ids": [checkpoint_ack["event_id"]],
    }
    count_before_attention = len(memory.get_run_detail(run_id)["events"])
    attention_ack = call("raise_attention", attention_arguments)
    count_after_attention = len(memory.get_run_detail(run_id)["events"])
    attention_replay = call("raise_attention", attention_arguments)
    assert attention_replay == attention_ack
    assert count_after_attention == count_before_attention + 1
    assert len(memory.get_run_detail(run_id)["events"]) == count_after_attention

    append_after_attention = call(
        "append_event",
        {
            "assignment_id": assignment["assignment_id"],
            "event_type": "progress_report",
            "status": "observed",
            "actor_id": "event-agent",
            "actor_role": "agent",
            "base_revision": append_after_checkpoint["current_assignment_revision"],
            "payload": {"summary": "advanced after attention"},
        },
    )
    count_before_late_attention_replay = len(memory.get_run_detail(run_id)["events"])
    attention_late_replay = call("raise_attention", attention_arguments)
    assert {
        key: value
        for key, value in attention_late_replay.items()
        if key != "current_assignment_revision"
    } == {
        key: value for key, value in attention_ack.items() if key != "current_assignment_revision"
    }
    assert (
        attention_late_replay["current_assignment_revision"]
        == (append_after_attention["current_assignment_revision"])
    )
    assert len(memory.get_run_detail(run_id)["events"]) == count_before_late_attention_replay

    call(
        "record_run_binding",
        {
            "run_id": run_id,
            "actor_id": "event-agent",
            "actor_role": "agent",
            "binding_patch": {"cursor": "turn-9"},
            "event_payload": {"reason": "sync"},
        },
    )
    request_ack = call(
        "request_intervention",
        {
            "run_id": run_id,
            "actor_id": "event-agent",
            "actor_role": "agent",
            "prompt": "Choose a response",
            "intervention_kind": "decision",
            "decision_packet": {"options": ["continue", "stop"]},
        },
    )
    call(
        "respond_intervention",
        {
            "run_id": run_id,
            "actor_id": "integrator",
            "actor_role": "human",
            "response": "continue",
            "reviewed_event_id": request_ack["event_id"],
        },
    )
    call(
        "submit_handoff",
        {
            "assignment_id": assignment["assignment_id"],
            "actor_id": "event-agent",
            "actor_role": "agent",
            "base_revision": append_after_attention["current_assignment_revision"],
            "payload": {"summary": "ready for review"},
        },
    )

    def submitted_handoff(suffix: str) -> tuple[str, int]:
        review_assignment = memory.create_assignment(
            assignment_id=f"event-ack-{suffix}",
            title=f"Event acknowledgement {suffix}",
            actor_id="integrator",
            actor_role="integrator",
            base_revision=0,
        )
        review_claim = memory.claim_assignment(
            assignment_id=review_assignment["assignment_id"],
            actor_id=f"agent-{suffix}",
            actor_role="agent",
            base_revision=review_assignment["revision"],
        )
        handoff = memory.submit_handoff(
            assignment_id=review_assignment["assignment_id"],
            actor_id=f"agent-{suffix}",
            actor_role="agent",
            base_revision=review_claim["revision"],
            payload={"summary": f"handoff {suffix}"},
        )
        return handoff["event_id"], handoff["assignment_revision"]

    for tool_name, extra in (
        ("review_event", {"decision_status": "needs_fix"}),
        ("accept_event", {}),
        ("reject_event", {}),
    ):
        event_id, base_revision = submitted_handoff(tool_name)
        call(
            tool_name,
            {
                "event_id": event_id,
                "actor_id": "integrator",
                "actor_role": "integrator",
                "base_revision": base_revision,
                "decision_note": f"decision via {tool_name}",
                **extra,
            },
        )

    assert set(acknowledgements) == EVENT_ACK_TOOLS


def test_claim_assignment_mcp_response_remains_a_domain_object(tmp_path: Path) -> None:
    memory = open_memory(tmp_path)
    assignment = memory.create_assignment(
        assignment_id="claim-not-event-ack",
        title="Claim response stays complete",
        actor_id="integrator",
        actor_role="integrator",
        base_revision=0,
    )
    mcp = build_mcp_server(memory)

    _content, claimed = asyncio.run(
        mcp.call_tool(
            "claim_assignment",
            {
                "assignment_id": assignment["assignment_id"],
                "actor_id": "claim-agent",
                "actor_role": "agent",
                "base_revision": assignment["revision"],
            },
        )
    )

    assert claimed["assignment_id"] == assignment["assignment_id"]
    assert claimed["active_run_id"].startswith("run_")
    assert "revision" in claimed
    assert set(claimed) != EVENT_ACK_KEYS


def test_assignment_and_run_detail_mcp_tools_preserve_full_sentinels(tmp_path: Path) -> None:
    memory = open_memory(tmp_path)
    sentinel = "FULL_DETAIL_SENTINEL_" + "x" * 4096
    assignment = memory.create_assignment(
        assignment_id="full-detail-assignment",
        title="Full detail assignment",
        actor_id="integrator",
        actor_role="integrator",
        base_revision=0,
        allowed_paths=[f"src/{sentinel}"],
        acceptance_criteria=[sentinel],
        metadata={"detail": sentinel},
    )
    claimed = memory.claim_assignment(
        assignment_id=assignment["assignment_id"],
        actor_id="detail-agent",
        actor_role="agent",
        base_revision=assignment["revision"],
        session_kind="codex_thread",
        session_ref=sentinel,
    )
    run_id = claimed["active_run_id"]
    binding_event = memory.record_run_binding(
        run_id=run_id,
        actor_id="detail-agent",
        actor_role="agent",
        binding_patch={"detail": sentinel},
        event_payload={"detail": sentinel},
    )
    payload_event = memory.append_event(
        assignment_id=assignment["assignment_id"],
        event_type="evidence_report",
        status="observed",
        actor_id="detail-agent",
        actor_role="agent",
        base_revision=claimed["revision"],
        payload={"detail": sentinel},
    )
    mcp = build_mcp_server(memory)

    _content, assignment_detail = asyncio.run(
        mcp.call_tool(
            "get_assignment_detail",
            {"assignment_id": assignment["assignment_id"]},
        )
    )
    _content, run_detail = asyncio.run(mcp.call_tool("get_run_detail", {"run_id": run_id}))

    assert assignment_detail["assignment"]["allowed_paths"] == [f"src/{sentinel}"]
    assert assignment_detail["assignment"]["acceptance_criteria"] == [sentinel]
    assert assignment_detail["assignment"]["metadata"] == {"detail": sentinel}
    assert assignment_detail["runs"][0]["session_ref"] == sentinel
    assert assignment_detail["runs"][0]["metadata"] == {"detail": sentinel}
    assignment_events = {event["event_id"]: event for event in assignment_detail["events"]}
    assert assignment_events[binding_event["event_id"]]["payload"]["event_payload"] == {
        "detail": sentinel
    }
    assert assignment_events[payload_event["event_id"]]["payload"] == {"detail": sentinel}

    assert run_detail["session_ref"] == sentinel
    assert run_detail["metadata"] == {"detail": sentinel}
    run_events = {event["event_id"]: event for event in run_detail["events"]}
    assert run_events[binding_event["event_id"]]["payload"]["binding_patch"] == {"detail": sentinel}
    assert run_events[payload_event["event_id"]]["payload"] == {"detail": sentinel}


def test_contract_detail_mcp_tool_preserves_full_governance_detail(tmp_path: Path) -> None:
    memory = open_memory(tmp_path)
    sentinel = "FULL_CONTRACT_DETAIL_SENTINEL_" + "x" * 4096
    contract = memory.create_acceptance_contract(
        contract_id="full-detail-contract",
        title="Full detail contract",
        goal_statement=sentinel,
        actor_id="integrator",
        actor_role="integrator",
        base_revision=0,
        metadata={"detail": sentinel},
    )
    contract = memory.add_invariant(
        contract_id=contract["contract_id"],
        key="full-detail-invariant",
        description=sentinel,
        probe_kind="command",
        probe_spec={"detail": sentinel},
        actor_id="integrator",
        actor_role="integrator",
        base_revision=contract["revision"],
        is_negative=True,
        is_second_instance=True,
    )
    contract = memory.raise_deviation(
        contract_id=contract["contract_id"],
        title="Full detail deviation",
        description=sentinel,
        disposition="acceptable_this_phase",
        actor_id="detail-agent",
        actor_role="agent",
        base_revision=contract["revision"],
    )
    contract = memory.seal_contract(
        contract_id=contract["contract_id"],
        acceptor_actor_id="detail-acceptor",
        actor_id="integrator",
        actor_role="integrator",
        base_revision=contract["revision"],
    )
    memory.report_verification(
        contract_id=contract["contract_id"],
        invariant_key="full-detail-invariant",
        outcome="passed",
        actor_id="detail-verifier",
        actor_role="agent",
        evidence={"detail": sentinel},
    )
    mcp = build_mcp_server(memory)

    _content, detail = asyncio.run(
        mcp.call_tool(
            "get_contract_detail",
            {"contract_id": contract["contract_id"]},
        )
    )

    assert detail["contract"]["goal_statement"] == sentinel
    assert detail["contract"]["metadata"] == {"detail": sentinel}
    assert len(detail["invariants"]) == 1
    invariant = detail["invariants"][0]
    assert set(invariant) == {
        "invariant_id",
        "key",
        "description",
        "probe_kind",
        "probe_spec",
        "required",
        "is_negative",
        "is_second_instance",
    }
    assert invariant["key"] == "full-detail-invariant"
    assert invariant["description"] == sentinel
    assert invariant["probe_kind"] == "command"
    assert invariant["probe_spec"] == {"detail": sentinel}
    assert invariant["required"] is True
    assert invariant["is_negative"] is True
    assert invariant["is_second_instance"] is True
    assert detail["deviations"][0]["description"] == sentinel
    assert detail["deviations"][0]["disposition"] == "acceptable_this_phase"
    assert detail["verifications"][0]["invariant_key"] == "full-detail-invariant"
    assert detail["verifications"][0]["outcome"] == "passed"
    assert detail["latest_verifications"] == {"full-detail-invariant": "passed"}
    event_types = [event["event_type"] for event in detail["events"]]
    assert event_types == [
        "contract_created",
        "invariant_added",
        "deviation_raised",
        "contract_sealed",
        "verification_reported",
    ]
    assert detail["events"][0]["payload"]["goal_statement"] == sentinel
