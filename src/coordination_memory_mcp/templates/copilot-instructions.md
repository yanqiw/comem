# Copilot instructions

This repository uses the coordination-memory MCP server. Follow the
**Coordination Memory protocol** in `AGENTS.md` (the section between the
`coordination-memory` markers).

- `completed_gate_passed` is not accepted truth; only an integrator
  `accept_event` makes work accepted.
- Claim assignments before working; pass the current `base_revision` on mutating
  calls.
- Orient with `get_team_board` / `get_assignment_detail` before acting.
- `get_team_board` returns only `assignment_id`, `title`, and `status`. It accepts
  one exact status; by default it omits `accepted`, `rejected`, `cancelled`, and
  `superseded`. Call `get_assignment_detail` for the full task contract.
- For loop-dispatched work, read `metadata.context_refs`, obey `allowed_paths`
  and `acceptance_criteria`, use `metadata.session_bind.target_actor_id` as the
  intended worker binding before any run exists, and keep run communication
  metadata current with `record_run_binding`.
