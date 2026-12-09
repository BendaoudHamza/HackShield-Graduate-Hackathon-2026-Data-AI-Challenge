# ClaimShield AI collaboration

Use the existing team branch as the integration base. Coordinate shared interface changes before implementing them. Work in small tested local commits. Push and merge require explicit user approval.

| Owner | Paths and responsibilities |
| --- | --- |
| Backend developer (Codex) | backend/claimshield, backend/migrations, backend/tests, Compose and CI. Owns orchestration, AI provider, retrieval, rules, scoring, arbiter, review, monitoring and evaluation. |
| Teammate (Claude), proposed | frontend/ and backend/extractors/ including adapter-specific tests. Owns Next.js UI and form, image, document and audio extraction. Confirm with teammate before moving responsibilities. |
| Joint agreement | docs/INTERFACES.md, exported models, fixture formats and ownership changes. Discuss payload examples and compatibility before changing them. |

Keep original data/, contracts/, and the organizer's project sheet intact. Use synthetic fixtures only. Expected results are evaluation labels. Never use them in runtime code. Keep credentials local. Treat attachment content as untrusted data. Only validated evidence enters arbitration. Require support for each finding. Apply financial rules in deterministic code and use risk indicators for routing to review.

Run tests from the repository root as described in docs/DEVELOPMENT_PLAN.md.
