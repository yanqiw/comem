# Copilot instructions

This repository uses the coordination-memory MCP server. Follow the
**Coordination Memory protocol** in `AGENTS.md` (the section between the
`coordination-memory` markers).

- `completed_gate_passed` is not accepted truth; only an integrator
  `accept_event` makes work accepted.
- Claim assignments before working; pass the current `base_revision` on mutating
  calls.
- Discover with `list_workspaces`, then use `get_workspace_detail` (workspace_id)
  for compact teams and assignment counts. Choose one team and pass its required `team_id`
  to `get_team_board`, `list_pending_reviews`, `get_snapshot`, `list_contracts`,
  and `get_attention_board` before high-volume reads; there is no pagination.
- Use `get_event_detail`, `get_assignment_detail`, `get_run_detail`, or
  `get_contract_detail` only after choosing a specific ID from a compact read.
  Prefer `get_assignment_contract`, `get_assignment_state`, and `list_assignment_events`
  for lightweight reads without full history.
- `get_team_board` returns only `assignment_id`, `title`, and `status`.
  `get_team_board.status` is an optional, one exact status filter; omitting it
  excludes `accepted`, `rejected`, `cancelled`, and `superseded`. Call
  `get_assignment_detail` for the full task contract.
- Only these eleven Ack tools return a compact acknowledgement without a
  payload echo: `append_event`, `submit_handoff`, `heartbeat_run`,
  `checkpoint_run`, `raise_attention`, `record_run_binding`,
  `request_intervention`, `respond_intervention`, `review_event`,
  `accept_event`, and `reject_event`.
- `claim_assignment` and actor/workspace/team/assignment/contract mutations
  retain their existing responses; keep using `active_run_id` from
  `claim_assignment`.
- For loop-dispatched work, read `metadata.context_refs`, obey `allowed_paths`
  and `acceptance_criteria`, use `metadata.session_bind.target_actor_id` as the
  intended worker binding before any run exists, and keep run communication
  metadata current with `record_run_binding`.
