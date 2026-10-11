from __future__ import annotations

import asyncio
import json
from pathlib import Path

import pytest

from coordination_memory_mcp.scaffold import run_init
from coordination_memory_mcp.server import build_mcp_server
from coordination_memory_mcp.store import (
    MAX_CONTRACT_FIELD_BYTES,
    AuthorizationError,
    CoordinationMemory,
    ValidationError,
)


def open_memory(tmp_path: Path) -> CoordinationMemory:
    return CoordinationMemory(tmp_path / "coordination.sqlite3")


def _setup_base_actors(memory: CoordinationMemory) -> None:
    memory.register_actor(
        actor_id="integrator",
        actor_kind="human",
        display_name="Integrator",
    )
    memory.register_actor(
        actor_id="agent-1",
        actor_kind="agent",
        display_name="Worker Agent 1",
    )


def test_assignment_contract_returns_authoritative_boundary_and_whitelisted_metadata(
    tmp_path: Path,
) -> None:
    memory = open_memory(tmp_path)
    _setup_base_actors(memory)

    large_unrelated = "UNRELATED_LARGE_METADATA_" * 1000
    assignment = memory.create_assignment(
        assignment_id="contract-task-1",
        title="Authoritative task contract",
        actor_id="integrator",
        actor_role="integrator",
        base_revision=0,
        allowed_paths=["src/auth/**", "src/models/**"],
        acceptance_criteria=["all auth tests pass", "clean typecheck"],
        metadata={
            "context_refs": ["harness/README.md", "docs/specs/auth.md"],
            "session_bind": {
                "target_actor_id": "agent-1",
                "session_kind": "codex_thread",
            },
            "assigned_actor_hint": "agent-1",
            "task_type": "l2_feature",
            "phase_key": "phase_auth",
            "large_unrelated_blob": large_unrelated,
        },
    )

    contract = memory.get_assignment_contract("contract-task-1")

    assert contract["assignment_id"] == "contract-task-1"
    assert contract["revision"] == assignment["revision"]
    assert contract["title"] == "Authoritative task contract"
    assert contract["allowed_paths"] == ["src/auth/**", "src/models/**"]
    assert contract["task_boundary"] == {"allowed_paths": ["src/auth/**", "src/models/**"]}
    assert contract["acceptance_criteria"] == ["all auth tests pass", "clean typecheck"]
    assert contract["context_refs"] == ["harness/README.md", "docs/specs/auth.md"]

    # Verify execution_metadata whitelisting: large arbitrary blob is NOT echoed
    exec_meta = contract["execution_metadata"]
    assert exec_meta["session_bind"]["target_actor_id"] == "agent-1"
    assert exec_meta["session_bind"]["session_kind"] == "codex_thread"
    assert exec_meta["assigned_actor_hint"] == "agent-1"
    assert exec_meta["task_type"] == "l2_feature"
    assert exec_meta["phase_key"] == "phase_auth"
    assert "large_unrelated_blob" not in exec_meta
    assert "large_unrelated_blob" in exec_meta.get("omitted_metadata_keys", [])

    # Verify no run or event history is attached
    assert "runs" not in contract
    assert "events" not in contract


def test_assignment_contract_oversize_notice_without_silent_truncation(
    tmp_path: Path,
) -> None:
    memory = open_memory(tmp_path)
    _setup_base_actors(memory)

    oversized_criteria = ["Criteria item " + "x" * 200 for _ in range(350)]
    criteria_json = json.dumps(oversized_criteria)
    assert len(criteria_json.encode("utf-8")) > MAX_CONTRACT_FIELD_BYTES

    memory.create_assignment(
        assignment_id="oversized-task",
        title="Oversized criteria task",
        actor_id="integrator",
        actor_role="integrator",
        base_revision=0,
        allowed_paths=["src/**"],
        acceptance_criteria=oversized_criteria,
    )

    contract = memory.get_assignment_contract("oversized-task")

    # Content is NOT silently truncated
    assert len(contract["acceptance_criteria"]) == 350
    assert contract["acceptance_criteria"] == oversized_criteria

    # Notice is present pointing to full details
    assert "contract_oversize_notice" in contract
    assert "acceptance_criteria" in contract["contract_oversize_notice"]
    assert "get_assignment_detail" in contract["contract_oversize_notice"]


def test_assignment_state_decoupled_from_history_and_large_payloads(
    tmp_path: Path,
) -> None:
    memory = open_memory(tmp_path)
    _setup_base_actors(memory)

    assignment = memory.create_assignment(
        assignment_id="state-scale-task",
        title="Scalable state task",
        actor_id="integrator",
        actor_role="integrator",
        base_revision=0,
    )
    claimed = memory.claim_assignment(
        assignment_id=assignment["assignment_id"],
        actor_id="agent-1",
        actor_role="agent",
        base_revision=assignment["revision"],
    )

    baseline_state = memory.get_assignment_state("state-scale-task")
    baseline_size = len(json.dumps(baseline_state))

    # Append 50 events each with 10KB of payload (~500KB total)
    rev = claimed["revision"]
    for i in range(50):
        ev = memory.append_event(
            assignment_id=assignment["assignment_id"],
            event_type="progress_report",
            status="observed",
            actor_id="agent-1",
            actor_role="agent",
            base_revision=rev,
            payload={"index": i, "blob": "LARGE_PAYLOAD_CHUNK_" * 500},
        )
        rev = ev["assignment_revision"]

    expanded_state = memory.get_assignment_state("state-scale-task")
    expanded_size = len(json.dumps(expanded_state))

    # Verify state response size does NOT scale linearly with history
    assert expanded_size < baseline_size + 2048
    assert expanded_size < 3000

    assert expanded_state["status"] == "claimed"
    assert expanded_state["active_run_id"] == claimed["active_run_id"]
    assert expanded_state["owner"] == "agent-1"
    assert expanded_state["latest_event_sequence"] >= 51
    assert expanded_state["active_run"]["run_id"] == claimed["active_run_id"]

    # Verify get_assignment_detail on the other hand scales with all payloads
    full_detail = memory.get_assignment_detail("state-scale-task")
    assert len(full_detail["events"]) >= 51
    full_detail_size = len(json.dumps(full_detail))
    assert full_detail_size > 500_000


def test_assignment_state_pending_items_and_resolution(tmp_path: Path) -> None:
    memory = open_memory(tmp_path)
    _setup_base_actors(memory)

    assignment = memory.create_assignment(
        assignment_id="pending-items-task",
        title="Pending items test",
        actor_id="integrator",
        actor_role="integrator",
        base_revision=0,
    )
    claimed = memory.claim_assignment(
        assignment_id=assignment["assignment_id"],
        actor_id="agent-1",
        actor_role="agent",
        base_revision=assignment["revision"],
    )

    # 1. Request an intervention
    intervention_event = memory.request_intervention(
        run_id=claimed["active_run_id"],
        actor_id="agent-1",
        actor_role="agent",
        prompt="Need direction on schema",
        intervention_kind="approval",
    )

    state = memory.get_assignment_state("pending-items-task")
    assert state["status"] == "awaiting_human"
    assert len(state["pending_items"]["interventions"]) == 1
    assert state["pending_items"]["interventions"][0]["event_id"] == intervention_event["event_id"]
    assert intervention_event["event_id"] in state["pending_item_refs"]

    # Respond to intervention
    memory.respond_intervention(
        run_id=claimed["active_run_id"],
        actor_id="integrator",
        actor_role="human",
        response="Proceed with schema v2",
        reviewed_event_id=intervention_event["event_id"],
    )

    state_after_resp = memory.get_assignment_state("pending-items-task")
    assert len(state_after_resp["pending_items"]["interventions"]) == 0

    # 2. Submit a handoff
    handoff_event = memory.submit_handoff(
        assignment_id=assignment["assignment_id"],
        actor_id="agent-1",
        actor_role="agent",
        base_revision=state_after_resp["revision"],
        payload={
            "handoff": {
                "summary": "Implementation complete",
                "result": "passed",
                "evidence": {"test_output": "10 passed"},
            }
        },
    )

    state_with_handoff = memory.get_assignment_state("pending-items-task")
    assert len(state_with_handoff["pending_items"]["reviews"]) == 1
    review_item = state_with_handoff["pending_items"]["reviews"][0]
    assert review_item["event_id"] == handoff_event["event_id"]
    assert review_item["event_type"] == "handoff_submitted"
    assert "test_output" not in review_item

    # Accept the handoff
    memory.accept_event(
        event_id=handoff_event["event_id"],
        actor_id="integrator",
        actor_role="integrator",
        base_revision=state_with_handoff["revision"],
        decision_note="Accepted implementation",
    )

    state_accepted = memory.get_assignment_state("pending-items-task")
    assert len(state_accepted["pending_items"]["reviews"]) == 0
    assert len(state_accepted["pending_item_refs"]) == 0


def test_list_events_pagination_completeness_and_cursor(tmp_path: Path) -> None:
    memory = open_memory(tmp_path)
    _setup_base_actors(memory)

    assignment = memory.create_assignment(
        assignment_id="paged-task",
        title="Paged task",
        actor_id="integrator",
        actor_role="integrator",
        base_revision=0,
    )
    claimed = memory.claim_assignment(
        assignment_id=assignment["assignment_id"],
        actor_id="agent-1",
        actor_role="agent",
        base_revision=assignment["revision"],
    )

    rev = claimed["revision"]
    for i in range(12):
        ev = memory.append_event(
            assignment_id=assignment["assignment_id"],
            event_type="evidence_report",
            status="observed",
            actor_id="agent-1",
            actor_role="agent",
            base_revision=rev,
            payload={"item": i},
        )
        rev = ev["assignment_revision"]

    # Page through with limit=4
    collected_events = []
    cursor = 0
    page_count = 0

    while True:
        page = memory.list_assignment_events(
            assignment_id="paged-task",
            after_sequence=cursor,
            limit=4,
        )
        page_count += 1
        events = page["events"]
        collected_events.extend(events)

        if not events:
            break

        # Cursor must advance strictly to the last event in this page
        assert page["cursor"] == events[-1]["sequence"]
        cursor = page["cursor"]

        if not page["has_more"]:
            break

    # Total events: 1 (assignment_created) + 1 (run_started) + 12 (appends) = 14
    assert len(collected_events) == 14
    sequences = [e["sequence"] for e in collected_events]
    assert sequences == sorted(sequences)
    assert len(sequences) == len(set(sequences))  # No duplicates
    assert page_count == 4  # 4 + 4 + 4 + 2 = 14 events across 4 pages


def test_cursor_advances_only_to_last_returned_item(tmp_path: Path) -> None:
    memory = open_memory(tmp_path)
    _setup_base_actors(memory)

    assignment = memory.create_assignment(
        assignment_id="cursor-task",
        title="Cursor check task",
        actor_id="integrator",
        actor_role="integrator",
        base_revision=0,
    )
    claimed = memory.claim_assignment(
        assignment_id=assignment["assignment_id"],
        actor_id="agent-1",
        actor_role="agent",
        base_revision=assignment["revision"],
    )

    rev = claimed["revision"]
    for i in range(8):
        ev = memory.append_event(
            assignment_id=assignment["assignment_id"],
            event_type="evidence_report",
            status="observed",
            actor_id="agent-1",
            actor_role="agent",
            base_revision=rev,
            payload={"step": i},
        )
        rev = ev["assignment_revision"]

    # Total 10 events exist (1 create + 1 claim + 8 events)
    page1 = memory.list_assignment_events("cursor-task", after_sequence=0, limit=3)
    assert len(page1["events"]) == 3
    assert page1["has_more"] is True
    assert page1["cursor"] == page1["events"][-1]["sequence"]
    assert page1["cursor"] < 10

    # Advance with cursor from page 1
    page2 = memory.list_assignment_events("cursor-task", after_sequence=page1["cursor"], limit=3)
    assert len(page2["events"]) == 3
    assert page2["has_more"] is True
    assert page2["cursor"] == page2["events"][-1]["sequence"]

    # Empty query beyond max sequence: cursor stays at after_sequence
    page_empty = memory.list_assignment_events("cursor-task", after_sequence=999, limit=5)
    assert page_empty["events"] == []
    assert page_empty["cursor"] == 999
    assert page_empty["has_more"] is False


def test_concurrent_events_discovered_during_pagination(tmp_path: Path) -> None:
    memory = open_memory(tmp_path)
    _setup_base_actors(memory)

    assignment = memory.create_assignment(
        assignment_id="concurrent-task",
        title="Concurrent event task",
        actor_id="integrator",
        actor_role="integrator",
        base_revision=0,
    )
    claimed = memory.claim_assignment(
        assignment_id=assignment["assignment_id"],
        actor_id="agent-1",
        actor_role="agent",
        base_revision=assignment["revision"],
    )

    # Initial event
    ev1 = memory.append_event(
        assignment_id=assignment["assignment_id"],
        event_type="evidence_report",
        status="observed",
        actor_id="agent-1",
        actor_role="agent",
        base_revision=claimed["revision"],
        payload={"step": "first"},
    )

    # Read page 1 with limit=2 (returns creation and claim events)
    page1 = memory.list_assignment_events("concurrent-task", after_sequence=0, limit=2)
    assert len(page1["events"]) == 2
    assert page1["has_more"] is True
    cursor = page1["cursor"]

    # Concurrent worker appends 2 new events
    ev2 = memory.append_event(
        assignment_id=assignment["assignment_id"],
        event_type="evidence_report",
        status="observed",
        actor_id="agent-1",
        actor_role="agent",
        base_revision=ev1["assignment_revision"],
        payload={"step": "concurrent_1"},
    )
    memory.append_event(
        assignment_id=assignment["assignment_id"],
        event_type="evidence_report",
        status="observed",
        actor_id="agent-1",
        actor_role="agent",
        base_revision=ev2["assignment_revision"],
        payload={"step": "concurrent_2"},
    )

    # Next page using cursor from page 1 retrieves the previous unread event plus concurrent events
    page2 = memory.list_assignment_events("concurrent-task", after_sequence=cursor, limit=2)
    assert len(page2["events"]) == 2
    cursor2 = page2["cursor"]

    page3 = memory.list_assignment_events("concurrent-task", after_sequence=cursor2, limit=2)
    assert len(page3["events"]) == 1
    assert page3["events"][0]["payload_summary"]["has_evidence"] is True
    assert page3["has_more"] is False


def test_same_revision_heartbeats_incrementally_discovered(tmp_path: Path) -> None:
    memory = open_memory(tmp_path)
    _setup_base_actors(memory)

    assignment = memory.create_assignment(
        assignment_id="heartbeat-task",
        title="Heartbeat revision task",
        actor_id="integrator",
        actor_role="integrator",
        base_revision=0,
    )
    claimed = memory.claim_assignment(
        assignment_id=assignment["assignment_id"],
        actor_id="agent-1",
        actor_role="agent",
        base_revision=assignment["revision"],
    )
    base_revision = claimed["revision"]

    # Read initial state and cursor
    state1 = memory.get_assignment_state("heartbeat-task")
    assert state1["revision"] == base_revision
    initial_seq = state1["latest_event_sequence"]

    # Worker heartbeats 3 times under the SAME revision
    hb1 = memory.heartbeat_run(
        run_id=claimed["active_run_id"],
        actor_id="agent-1",
        actor_role="agent",
        summary="hb1",
    )
    hb2 = memory.heartbeat_run(
        run_id=claimed["active_run_id"],
        actor_id="agent-1",
        actor_role="agent",
        summary="hb2",
    )
    hb3 = memory.heartbeat_run(
        run_id=claimed["active_run_id"],
        actor_id="agent-1",
        actor_role="agent",
        summary="hb3",
    )

    state2 = memory.get_assignment_state("heartbeat-task")
    # Revision must NOT change
    assert state2["revision"] == base_revision
    # Event sequence must have advanced
    assert state2["latest_event_sequence"] == hb3["sequence"]
    assert state2["heartbeat_at"] is not None

    # Incremental read discovers all heartbeats
    incremental = memory.list_assignment_events(
        assignment_id="heartbeat-task",
        after_sequence=initial_seq,
        limit=10,
    )
    assert len(incremental["events"]) == 3
    hb_sequences = [e["sequence"] for e in incremental["events"]]
    assert hb_sequences == [hb1["sequence"], hb2["sequence"], hb3["sequence"]]
    for ev in incremental["events"]:
        assert ev["event_type"] in ("run_heartbeat", "heartbeat_run")
        assert ev["payload_summary"] == {"heartbeat": True}


def test_empty_page_and_limit_boundaries(tmp_path: Path) -> None:
    memory = open_memory(tmp_path)
    _setup_base_actors(memory)

    memory.create_assignment(
        assignment_id="boundary-task",
        title="Boundary task",
        actor_id="integrator",
        actor_role="integrator",
        base_revision=0,
    )

    # Query with limit=1
    page_one = memory.list_assignment_events("boundary-task", after_sequence=0, limit=1)
    assert len(page_one["events"]) == 1
    assert page_one["has_more"] is False

    # limit=100 succeeds
    page_max = memory.list_assignment_events("boundary-task", after_sequence=0, limit=100)
    assert len(page_max["events"]) == 1

    # Invalid limits
    with pytest.raises(ValidationError, match="limit must be a positive integer"):
        memory.list_assignment_events("boundary-task", after_sequence=0, limit=0)

    with pytest.raises(ValidationError, match="limit must be a positive integer"):
        memory.list_assignment_events("boundary-task", after_sequence=0, limit=-5)

    with pytest.raises(ValidationError, match="limit cannot exceed 100"):
        memory.list_assignment_events("boundary-task", after_sequence=0, limit=101)

    # Invalid after_sequence
    with pytest.raises(ValidationError, match="after_sequence must be a non-negative integer"):
        memory.list_assignment_events("boundary-task", after_sequence=-1, limit=10)

    # Invalid assignment_id
    with pytest.raises(ValidationError, match="assignment_id must be a non-empty string"):
        memory.list_assignment_events("", after_sequence=0, limit=10)

    with pytest.raises(ValidationError, match="assignment not found: non-existent"):
        memory.list_assignment_events("non-existent", after_sequence=0, limit=10)


def test_permissions_and_team_isolation(tmp_path: Path) -> None:
    memory = open_memory(tmp_path)
    _setup_base_actors(memory)

    memory.create_team(
        team_id="team-alpha",
        workspace_id="default",
        name="Alpha Team",
        owner_actor_id="integrator",
    )
    memory.create_team(
        team_id="team-beta",
        workspace_id="default",
        name="Beta Team",
        owner_actor_id="integrator",
    )

    memory.create_assignment(
        assignment_id="alpha-task",
        team_id="team-alpha",
        title="Alpha team task",
        actor_id="integrator",
        actor_role="integrator",
        base_revision=0,
    )

    # Correct team succeeds
    contract = memory.get_assignment_contract("alpha-task", team_id="team-alpha")
    assert contract["team_id"] == "team-alpha"

    state = memory.get_assignment_state("alpha-task", team_id="team-alpha")
    assert state["team_id"] == "team-alpha"

    events = memory.list_assignment_events("alpha-task", team_id="team-alpha")
    assert events["assignment_id"] == "alpha-task"

    # Mismatched team raises AuthorizationError
    with pytest.raises(AuthorizationError, match="does not belong to team team-beta"):
        memory.get_assignment_contract("alpha-task", team_id="team-beta")

    with pytest.raises(AuthorizationError, match="does not belong to team team-beta"):
        memory.get_assignment_state("alpha-task", team_id="team-beta")

    with pytest.raises(AuthorizationError, match="does not belong to team team-beta"):
        memory.list_assignment_events("alpha-task", team_id="team-beta")


def test_summary_does_not_copy_evidence_and_full_detail_available(tmp_path: Path) -> None:
    memory = open_memory(tmp_path)
    _setup_base_actors(memory)

    assignment = memory.create_assignment(
        assignment_id="evidence-task",
        title="Evidence summary task",
        actor_id="integrator",
        actor_role="integrator",
        base_revision=0,
    )
    claimed = memory.claim_assignment(
        assignment_id=assignment["assignment_id"],
        actor_id="agent-1",
        actor_role="agent",
        base_revision=assignment["revision"],
    )

    large_evidence = "DETAILED_EXECUTION_EVIDENCE_" * 2000
    handoff = memory.submit_handoff(
        assignment_id=assignment["assignment_id"],
        actor_id="agent-1",
        actor_role="agent",
        base_revision=claimed["revision"],
        payload={
            "handoff": {
                "summary": "All tests passed with flying colors",
                "result": "passed",
                "evidence": {"full_log": large_evidence},
            }
        },
    )

    # list_assignment_events returns lightweight summary
    paged = memory.list_assignment_events("evidence-task", after_sequence=0, limit=10)
    handoff_summary = next(e for e in paged["events"] if e["event_id"] == handoff["event_id"])
    payload_summary = handoff_summary["payload_summary"]

    assert payload_summary["summary"] == "All tests passed with flying colors"
    assert payload_summary["result"] == "passed"
    assert payload_summary["has_evidence"] is True
    # The large log is NOT copied into the summary
    assert "full_log" not in payload_summary
    assert "DETAILED_EXECUTION_EVIDENCE_" not in json.dumps(payload_summary)

    # Full payload is cleanly expanded via get_event_detail
    full_event = memory.get_event_detail(handoff["event_id"])
    assert full_event["payload"]["handoff"]["evidence"]["full_log"] == large_evidence


def test_mcp_server_tools_registered_and_callable(tmp_path: Path) -> None:
    memory = open_memory(tmp_path)
    _setup_base_actors(memory)

    memory.create_assignment(
        assignment_id="mcp-task-1",
        title="MCP tool check",
        actor_id="integrator",
        actor_role="integrator",
        base_revision=0,
        allowed_paths=["src/**"],
        acceptance_criteria=["passes"],
    )

    mcp = build_mcp_server(memory)
    tools = {tool.name: tool for tool in asyncio.run(mcp.list_tools())}

    # Verify new tools are registered
    for tool_name in ["get_assignment_contract", "get_assignment_state", "list_assignment_events"]:
        assert tool_name in tools, f"tool {tool_name} not registered in MCP server"

    # Test get_assignment_contract via MCP
    _content, contract = asyncio.run(
        mcp.call_tool("get_assignment_contract", {"assignment_id": "mcp-task-1"})
    )
    assert contract["assignment_id"] == "mcp-task-1"
    assert contract["allowed_paths"] == ["src/**"]

    # Test get_assignment_state via MCP
    _content, state = asyncio.run(
        mcp.call_tool("get_assignment_state", {"assignment_id": "mcp-task-1"})
    )
    assert state["assignment_id"] == "mcp-task-1"
    assert state["status"] == "ready"

    # Test list_assignment_events via MCP
    _content, events = asyncio.run(
        mcp.call_tool("list_assignment_events", {"assignment_id": "mcp-task-1", "limit": 10})
    )
    assert events["assignment_id"] == "mcp-task-1"
    assert len(events["events"]) == 1
    assert events["events"][0]["event_type"] == "assignment_created"


def test_existing_detail_endpoint_remains_backward_compatible(tmp_path: Path) -> None:
    memory = open_memory(tmp_path)
    _setup_base_actors(memory)

    sentinel = "COMPAT_SENTINEL_" + "y" * 1024
    assignment = memory.create_assignment(
        assignment_id="compat-task",
        title="Compat task",
        actor_id="integrator",
        actor_role="integrator",
        base_revision=0,
        allowed_paths=[f"src/{sentinel}"],
        acceptance_criteria=[sentinel],
        metadata={"detail": sentinel},
    )
    claimed = memory.claim_assignment(
        assignment_id=assignment["assignment_id"],
        actor_id="agent-1",
        actor_role="agent",
        base_revision=assignment["revision"],
    )
    memory.append_event(
        assignment_id=assignment["assignment_id"],
        event_type="evidence_report",
        status="observed",
        actor_id="agent-1",
        actor_role="agent",
        base_revision=claimed["revision"],
        payload={"large": sentinel},
    )

    detail = memory.get_assignment_detail("compat-task")
    assert detail["assignment"]["allowed_paths"] == [f"src/{sentinel}"]
    assert detail["assignment"]["acceptance_criteria"] == [sentinel]
    assert detail["assignment"]["metadata"] == {"detail": sentinel}
    assert len(detail["runs"]) == 1
    assert len(detail["events"]) == 3
    assert detail["events"][2]["payload"] == {"large": sentinel}


def test_review_pending_reviews_are_not_silently_lost(tmp_path: Path) -> None:
    memory = open_memory(tmp_path)
    _setup_base_actors(memory)
    assignment = memory.create_assignment(
        assignment_id="review-task-lost",
        title="Review lightweight reads",
        actor_id="integrator",
        actor_role="integrator",
        base_revision=0,
    )
    claim = memory.claim_assignment(
        assignment_id="review-task-lost",
        actor_id="agent-1",
        actor_role="agent",
        base_revision=assignment["revision"],
    )
    revision = claim["revision"]
    expected_ids = set()
    for index in range(21):
        event = memory.append_event(
            assignment_id="review-task-lost",
            actor_id="agent-1",
            actor_role="agent",
            base_revision=revision,
            event_type="evidence_report",
            status="observed",
            payload={"summary": f"Evidence {index}"},
        )
        revision = event["assignment_revision"]
        expected_ids.add(event["event_id"])
    state = memory.get_assignment_state("review-task-lost")
    actual_ids = {item["event_id"] for item in state["pending_items"]["reviews"]}
    assert actual_ids == expected_ids or state.get("pending_reviews_has_more") is True
    assert state.get("pending_reviews_count") == 21
    assert "pending_reviews_notice" in state


def test_review_finished_run_intervention_is_not_current(tmp_path: Path) -> None:
    memory = open_memory(tmp_path)
    _setup_base_actors(memory)
    assignment = memory.create_assignment(
        assignment_id="review-task-intervention",
        title="Review lightweight reads",
        actor_id="integrator",
        actor_role="integrator",
        base_revision=0,
    )
    claim = memory.claim_assignment(
        assignment_id="review-task-intervention",
        actor_id="agent-1",
        actor_role="agent",
        base_revision=assignment["revision"],
    )
    memory.request_intervention(
        run_id=claim["active_run_id"],
        actor_id="agent-1",
        actor_role="agent",
        prompt="Review the eventual result",
        intervention_kind="review",
    )
    memory.submit_handoff(
        assignment_id="review-task-intervention",
        actor_id="agent-1",
        actor_role="agent",
        base_revision=claim["revision"],
        payload={"summary": "Ready for review"},
    )
    assert memory.get_attention_board("default")["counts"]["red"] == 0
    state = memory.get_assignment_state("review-task-intervention")
    assert state["active_run"]["status"] == "completed_gate_passed"
    assert state["pending_items"]["interventions"] == []


def test_review_state_does_not_echo_large_attention_text(tmp_path: Path) -> None:
    memory = open_memory(tmp_path)
    _setup_base_actors(memory)
    assignment = memory.create_assignment(
        assignment_id="review-task-attention",
        title="Review lightweight reads",
        actor_id="integrator",
        actor_role="integrator",
        base_revision=0,
    )
    claim = memory.claim_assignment(
        assignment_id="review-task-attention",
        actor_id="agent-1",
        actor_role="agent",
        base_revision=assignment["revision"],
    )
    baseline_size = len(json.dumps(memory.get_assignment_state("review-task-attention")))
    memory.raise_attention(
        run_id=claim["active_run_id"],
        actor_id="agent-1",
        actor_role="agent",
        client_update_id="review-attention",
        level="yellow",
        target="human",
        dedupe_key="review-large-text",
        reason_code="review",
        why_now="Large attention explanation. " * 3000,
        recommended_action="Inspect referenced event",
        source_event_ids=[],
    )
    state = memory.get_assignment_state("review-task-attention")
    assert len(json.dumps(state)) < baseline_size + 2048


def test_review_event_summary_does_not_echo_arbitrary_gate_object(tmp_path: Path) -> None:
    memory = open_memory(tmp_path)
    _setup_base_actors(memory)
    assignment = memory.create_assignment(
        assignment_id="review-task-gate",
        title="Review lightweight reads",
        actor_id="integrator",
        actor_role="integrator",
        base_revision=0,
    )
    claim = memory.claim_assignment(
        assignment_id="review-task-gate",
        actor_id="agent-1",
        actor_role="agent",
        base_revision=assignment["revision"],
    )
    event = memory.append_event(
        assignment_id="review-task-gate",
        actor_id="agent-1",
        actor_role="agent",
        base_revision=claim["revision"],
        event_type="gate_result",
        status="observed",
        payload={"gate": {"name": "local", "evidence": "Large gate log. " * 5000}, "passed": True},
    )
    page = memory.list_assignment_events("review-task-gate", after_sequence=event["sequence"] - 1)
    assert len(page["events"]) == 1
    assert len(json.dumps(page)) < 4096


def test_review_contract_projects_session_binding_fields(tmp_path: Path) -> None:
    memory = open_memory(tmp_path)
    _setup_base_actors(memory)
    large_detail = "Binding evidence log. " * 3000
    memory.create_assignment(
        assignment_id="review-task-session-bind",
        title="Review lightweight reads",
        actor_id="integrator",
        actor_role="integrator",
        base_revision=0,
        metadata={"session_bind": {"target_actor_id": "agent-1", "evidence": large_detail}},
    )
    contract = memory.get_assignment_contract("review-task-session-bind")
    assert contract["execution_metadata"]["session_bind"]["target_actor_id"] == "agent-1"
    assert large_detail not in json.dumps(contract)


def test_scaffold_init_preserves_harness_protocol_semantics(tmp_path: Path) -> None:
    # 1. Test clean init in an empty workspace
    agents_path = tmp_path / "AGENTS.md"
    run_init(tmp_path, tools=["codex"])
    generated = agents_path.read_text(encoding="utf-8")
    required = [
        "Reuse the user's existing choice;",
        "Run events such as heartbeat, binding and",
        "Follow\n`harness/WORKFLOW.md`",
        "get_assignment_contract",
        "get_assignment_state",
        "list_assignment_events",
    ]
    assert all(text in generated for text in required)

    # 2. Test idempotent update preserving existing pre/post content
    pre_content = "# Project Custom Rules\n\nExisting developer guidelines.\n\n"
    post_content = "\n\n## Local Environment Notes\n\nSpecific local setup.\n"
    sample_initial = pre_content + generated + post_content
    agents_path.write_text(sample_initial, encoding="utf-8")

    run_init(tmp_path, tools=["codex"])
    updated = agents_path.read_text(encoding="utf-8")
    assert updated.startswith(pre_content)
    assert updated.endswith(post_content)
    assert all(text in updated for text in required)


def test_handoff_result_does_not_echo_nested_evidence(tmp_path: Path) -> None:
    memory = open_memory(tmp_path)
    _setup_base_actors(memory)
    assignment = memory.create_assignment(
        assignment_id="handoff-nested-evidence-task",
        title="Handoff nested evidence",
        actor_id="integrator",
        actor_role="integrator",
        base_revision=0,
    )
    claim = memory.claim_assignment(
        assignment_id="handoff-nested-evidence-task",
        actor_id="agent-1",
        actor_role="agent",
        base_revision=assignment["revision"],
    )
    large_detail = "Handoff result execution log. " * 3000
    event = memory.submit_handoff(
        assignment_id="handoff-nested-evidence-task",
        actor_id="agent-1",
        actor_role="agent",
        base_revision=claim["revision"],
        payload={
            "handoff": {
                "summary": "Ready for review",
                "result": {"status": "passed", "evidence": {"log": large_detail}},
            }
        },
    )
    page = memory.list_assignment_events(
        "handoff-nested-evidence-task", after_sequence=event["sequence"] - 1
    )
    assert len(page["events"]) == 1
    assert large_detail not in json.dumps(page)
    assert len(json.dumps(page)) < 4096
    summary = page["events"][0]["payload_summary"]
    assert summary["result"]["status"] == "passed"
    assert summary["result"]["has_evidence"] is True
    assert summary["has_evidence"] is True


def test_contract_does_not_echo_arbitrary_label_objects(tmp_path: Path) -> None:
    memory = open_memory(tmp_path)
    _setup_base_actors(memory)
    large_detail = "Label-associated execution log. " * 3000
    memory.create_assignment(
        assignment_id="label-objects-task",
        title="Label objects task",
        actor_id="integrator",
        actor_role="integrator",
        base_revision=0,
        metadata={
            "labels": {"category": "review", "evidence": {"log": large_detail}},
            "tags": ["alpha", "beta", "large_" * 100],
        },
    )
    contract = memory.get_assignment_contract("label-objects-task")
    assert large_detail not in json.dumps(contract)
    labels = contract["execution_metadata"]["labels"]
    assert labels["category"] == "review"
    assert "log" not in labels
    assert "evidence" in labels.get("omitted_label_keys", [])


def test_contract_preserves_actor_binding_identity(tmp_path: Path) -> None:
    memory = open_memory(tmp_path)
    prefix_actor = "worker-" + "a" * 193
    intended_actor = prefix_actor + "-intended"
    memory.register_actor(
        actor_id="integrator",
        actor_kind="human",
        display_name="Integrator",
    )
    memory.register_actor(
        actor_id=prefix_actor,
        actor_kind="agent",
        display_name="Prefix actor",
    )
    memory.register_actor(
        actor_id=intended_actor,
        actor_kind="agent",
        display_name="Intended actor",
    )
    memory.create_assignment(
        assignment_id="identity-task",
        title="Identity task",
        actor_id="integrator",
        actor_role="integrator",
        base_revision=0,
        metadata={"session_bind": {"target_actor_id": intended_actor, "status": "pending"}},
    )
    detail = memory.get_assignment_detail("identity-task")
    assert detail["assignment"]["metadata"]["session_bind"]["target_actor_id"] == intended_actor
    contract = memory.get_assignment_contract("identity-task")
    assert contract["execution_metadata"]["session_bind"]["target_actor_id"] == intended_actor


def test_handoff_result_text_remains_a_bounded_summary(tmp_path: Path) -> None:
    memory = open_memory(tmp_path)
    assignment = memory.create_assignment(
        assignment_id="handoff-text-task",
        title="Handoff text task",
        actor_id="integrator",
        actor_role="integrator",
        base_revision=0,
    )
    claim = memory.claim_assignment(
        assignment_id="handoff-text-task",
        actor_id="worker",
        actor_role="agent",
        base_revision=assignment["revision"],
    )
    long_result = "passed; execution details: " + "Detailed result log. " * 4000
    event = memory.submit_handoff(
        assignment_id="handoff-text-task",
        actor_id="worker",
        actor_role="agent",
        base_revision=claim["revision"],
        payload={"handoff": {"summary": "Ready for review", "result": long_result}},
    )
    full = memory.get_event_detail(event["event_id"])
    assert full["payload"]["handoff"]["result"] == long_result
    page = memory.list_assignment_events("handoff-text-task", after_sequence=event["sequence"] - 1)
    assert len(page["events"]) == 1
    assert len(json.dumps(page)) < 4096
    summary_result = page["events"][0]["payload_summary"]["result"]
    assert "... [truncated]" in summary_result
    assert len(summary_result) <= 220
