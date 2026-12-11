# Agent skills

Project skills for building VeriClaim. Each folder holds one `SKILL.md` with YAML front matter (`name`, `description`) and short instructions. The single source of truth is `docs/IMPLEMENTATION_PLAN.md`; skills point to it instead of copying it.

## Spec-driven workflow (one skill per phase)

Every feature goes through five phases. The artefacts live in `specs/NNN-feature/`.

```text
vericlaim-specify -> spec.md    what and why, acceptance criteria, contract checklist
vericlaim-plan    -> plan.md    modules, models, data flow, failure handling, gate
vericlaim-tasks   -> tasks.md   ordered, test-first tasks
vericlaim-implement             code, one task at a time, four cases stay green
vericlaim-verify  -> verify.md  tests, contract checks, metrics, nothing secret staged
```

| Skill | Phase | Use when |
|---|---|---|
| [vericlaim-specify](vericlaim-specify/SKILL.md) | 1 | starting any new feature, agent or change |
| [vericlaim-plan](vericlaim-plan/SKILL.md) | 2 | a spec.md is ready |
| [vericlaim-tasks](vericlaim-tasks/SKILL.md) | 3 | a plan.md is ready |
| [vericlaim-implement](vericlaim-implement/SKILL.md) | 4 | coding a task from tasks.md |
| [vericlaim-verify](vericlaim-verify/SKILL.md) | 5 | a feature is coded, before merge or demo |

## Contract skills (used in every phase)

| Skill | Use when |
|---|---|
| [vericlaim-rules](vericlaim-rules/SKILL.md) | changing the arbiter, routing, fraud score, citations or letter |
| [vericlaim-evidence](vericlaim-evidence/SKILL.md) | writing or changing a specialist agent |
| [vericlaim-add-case](vericlaim-add-case/SKILL.md) | adding a synthetic or perturbed test case |

The contract they all enforce: `docs/IMPLEMENTATION_PLAN.md` sections 3 to 6 (DecisionRecord values, routing order, fraud rules, the four traced cases), `contracts/evidence-store.schema.json`, and `data/synthetic-dataset/expected-results.json` as the acceptance tests.

## Use with Claude Code

```bash
mkdir -p .claude && ln -s ../skills .claude/skills
```

## Conventions

- Folder name = `name` in the front matter, lowercase with hyphens.
- `description` says what the skill does and when to use it, in the third person.
- Keep each `SKILL.md` short; put long details in the plan or in a file next to it.
- No secrets, keys or personal data in any skill.
