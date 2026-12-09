# Status

Updated by the person who finished the work, at each checkpoint. Last update: 2026-12-09 about 16:30 (MVP plan and real-clock schedule added).

**Current milestone:** M0, setup finished. Step 0 (confirm decisions with the second developer) is next; M1 not started (waiting for approval). Earliest deadline: Dec 11 00:00; plan to submit by Dec 10 22:00.

## Done (verified)
- Fork created; team branch `BRANCH_Leetdata` pushed. Pull request #6 into the organizer's `main` is open and follows the branch (keep it open, never merge it).
- Remotes: `origin` = our fork, `upstream` = organizer repo (push disabled).
- Starter documents, schema and synthetic data read.

## In progress
- Shared docs pushed: `CONTRACTS.md` v1.1, `DECISIONS.md` (including the MVP tiers and the Postgres and Docker proposals), `TEAM_PLAN.md`, `schema.sql`. The proposals wait for the second developer's yes at step 0.
- `docs/schema.sql` was tested on the `pgvector/pgvector:pg17` image: it loads, accepts the four official cases, the demo claim and their expected decisions, and rejects invalid rows. No application code, Dockerfile or compose file exists yet.

## Blockers / open decisions
- See "Deferred" in `DECISIONS.md` (API/database, model provider, image approach, rule order, result field names).
- Organizer question (repository, GitHub usernames, deadline) drafted, not sent.
- The second developer has not confirmed the split, the MVP tiers or the web stack (step 0).
- The PDF delivery question for the organizers is still unsent; a reply may not arrive before the deadline, so decide today whether to send it.

## Tests
- None yet. No application code exists.

## Next actions
1. Step 0 together (about 30 minutes): confirm the decisions, the MVP tiers and the split; check both machines (Python 3.12, uv, git email).
2. Approve and start M1: A1 shared models and the SYN-001 fixture (core), B1 SVG renderer check (extraction), in parallel. Gate: CP1 at Dec 10 00:15.

## Integration
- Nothing to integrate yet.
