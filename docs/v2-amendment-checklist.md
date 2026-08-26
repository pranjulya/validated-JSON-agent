# How to add an amendment A-17+

1. Append a row to `Implementation.md` §1.1 table (`A-17 | What changed | Why`).
2. If it reverses §2.2, cite the backlog id (`BG-04`, etc.) in the ADR and the charter.
3. The ADR must list alternatives and a migration/rollback — not just the new flag.
4. Update tests and privacy checks; bump the contract only under `/v2` if breaking, else prove `/v1` clients can ignore additions.
5. Keep `AGENTS.md` one-phase-at-a-time; V1 tests must stay green.
