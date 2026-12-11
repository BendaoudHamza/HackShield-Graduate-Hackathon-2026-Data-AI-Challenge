# VeriClaim — Target Architecture & Migration Blueprint

**Document type:** Architecture decision and implementation blueprint  
**Project:** VeriClaim — AXA HackShield Graduate Hackathon 2026, Data & AI Challenge  
**Status:** Proposed target architecture — ready for repository mapping and incremental implementation  
**Primary implementation owner:** Yassir  
**Multimodal agent owners:** Salim (Image Analysis Agent and PDF Analysis Agent)  
**Scope:** Evolve the existing implementation without discarding working components or disrupting parallel work.

---

## 1. Purpose of This Document

This document defines the target architecture for VeriClaim and explains how to evolve the current codebase toward it **incrementally**.

It is intended to be the architecture reference for Antigravity and the development team. It must be read before proposing or making architectural changes.

The goal is not to rewrite VeriClaim. The goal is to preserve and reuse the existing evidence-processing foundation, then add policy resolution, coverage evaluation, fraud assessment, final decision aggregation, and routing around it.

The target design is a **policy-aware progressive claims pipeline with conditional deep evidence analysis and guarded early exit**.

Key principles:

1. Evaluate policy applicability before spending resources on unnecessary deep analysis.
2. Never make an adverse coverage decision from an unverified model inference.
3. Keep evidence quality, coverage, fraud risk, and routing as separate concerns.
4. Use deterministic code for contractual rule evaluation, arithmetic, validation, and routing.
5. Use LLMs and multimodal models for bounded extraction and evidence interpretation, not for inventing policy rules or making unsupported final decisions.
6. Preserve provenance from original artifacts to every fact, evidence item, policy clause, rule evaluation, and final decision.
7. Do not process every claim at the same depth. Escalate only when evidence or business rules require it.
8. Implement the reliable full decision path first. Add automatic early exit as an optimization only after the full path is tested.

---

## 2. Project Context

VeriClaim analyzes **synthetic automobile insurance claims** containing combinations of:

- Structured claim forms.
- PDF documents, such as repair estimates and insurance documents.
- Vehicle damage images.
- Insurance policy documents and contractual clauses.

The system should produce an explainable assessment of:

- What is known about the reported incident.
- Which evidence supports each fact.
- Whether the evidence is relevant, consistent, and sufficient.
- Whether a policy coverage applies.
- Whether exclusions, endorsements, conditions, or deductibles affect the claim.
- Whether explainable fraud indicators are present.
- Whether the claim can be processed automatically or needs human/fraud review.

All current hackathon fixtures are synthetic. Do not introduce real customer PII or external real-claim data.

### 2.1 Existing implementation foundation

The project has already implemented an evidence-processing and multi-agent validation foundation. The current architecture includes, at minimum, the following concepts and components:

- Evidence ingestion and structured evidence models.
- `EvidenceStore` for evidence values, IDs, provenance, relevance, and analysis state.
- Multimodal contracts and adapters.
- Image Analysis Agent and PDF Analysis Agent work in progress under Salim's ownership.
- `GeneratorAgent` for the initial structured evidence analysis.
- `ReflectionAgent` for reviewing generator findings and validating reasoning.
- `EvidenceValidator` for evidence integrity, consistency, relevance, completeness, and control coverage.
- `AgentOrchestrator` for coordinating the evidence-analysis flow.
- Deterministic evidence tools and validators.

The Phase 3 implementation has been reported by the team as passing **343 offline tests**. This is a reported baseline, not an independent verification by this document. Antigravity must run the actual local test suite before changing code and record the real baseline.

### 2.2 What is not yet complete

The following target capabilities are not yet considered implemented end-to-end:

- Structured policy package resolution.
- Policy-aware evidence requirements / manifest evaluation.
- Preliminary and final coverage evaluation.
- Three-valued contractual rule evaluation.
- Fraud Level 1 and Level 2 assessment contracts and engines.
- Final decision aggregation and routing.
- Guarded early-exit logic.
- Extended evaluation of live LLM and multimodal behavior.

### 2.3 Existing work must be preserved

The evidence pipeline is not obsolete. It becomes the **deep Evidence Analysis stage** in the target architecture.

Do not replace or rewrite `EvidenceStore`, `GeneratorAgent`, `ReflectionAgent`, `EvidenceValidator`, or `AgentOrchestrator` merely to fit the new architecture. First inspect their real interfaces and reuse them. Propose only the smallest compatible extensions that are necessary.

---

## 3. Team Ownership and Integration Boundaries

This section is mandatory. Salim is still developing the Image Analysis Agent and PDF Analysis Agent while the policy and decision architecture is being designed and implemented.

### 3.1 Ownership

**Yassir owns:**

- Policy service and structured policy catalogue.
- Coverage engine and coverage contracts.
- Fraud assessment logic and fraud contracts, coordinated where shared schemas are involved.
- Decision aggregation and routing.
- Basic fact extraction orchestration and integration.
- Evidence orchestration and validation outside Salim-owned agent implementations.
- End-to-end business logic and evaluation.

**Salim owns:**

- `agents/image_analysis/` implementation.
- `agents/pdf_analysis/` implementation.
- Their internal prompts, model choices, extraction logic, and agent-specific tests.

**Shared ownership / coordination required:**

- Shared Pydantic schemas and multimodal contracts.
- Evidence adapters.
- Interfaces between Image/PDF agents and `EvidenceStore` / `AgentOrchestrator`.
- Any change that would require Salim to change the output shape or behavior of his agents.

### 3.2 Protected areas while Salim is working

Unless Yassir and Salim explicitly agree otherwise, Antigravity must not modify:

- `src/vericlaim/agents/image_analysis/**`
- `src/vericlaim/agents/pdf_analysis/**`
- Shared multimodal contracts used by those agents.
- Shared adapters used by those agents.
- Salim-owned tests, prompts, or model configuration.

The exact repository paths must be confirmed from the current checkout. The paths above describe the expected ownership areas, not permission to assume they exist exactly as written.

### 3.3 Integration rules

1. Inspect Salim's current interfaces read-only before designing integrations.
2. Do not assume the Image/PDF agents are finished or that a proposed API already exists.
3. Do not create fake replacement Image/PDF agents, duplicate their extraction logic, or build parallel document/image parsers that compete with their work.
4. Treat their outputs as observations/evidence with provenance, not as coverage decisions or fraud verdicts.
5. If an integration field is missing, document the proposed minimal contract change and coordinate it before implementation.
6. Prefer an adapter outside Salim-owned directories when a compatibility layer is sufficient.
7. Do not break a currently working contract merely to make a new module easier to implement.
8. Until Salim's agents are ready, policy and decision modules must be testable with existing fixtures and controlled EvidenceStore test data. Do not block unrelated development on incomplete multimodal functionality.

---

## 4. Business Rules and Expected Outcomes

The following principles are non-negotiable.

### 4.1 Coverage and fraud are independent

Coverage answers whether a contractual coverage applies. Fraud assessment answers whether suspicious indicators warrant investigation. Neither result may be inferred from the other.

Examples:

- `not_covered` does not imply `fraud_risk=low`.
- `covered` does not imply `fraud_risk=low`.
- `undetermined` does not imply fraud.
- A material contradiction can be a fraud signal, not proof of fraud.

### 4.2 Missing evidence is not fraud

A missing or unreadable document may prevent a reliable coverage or amount decision. It is not, by itself, evidence of dishonest intent.

### 4.3 Human review is selective

Do not route every incomplete claim to a human. Determine whether the missing or uncertain fact can change the coverage outcome, deductible, payable amount, or fraud assessment.

An uncertainty that cannot change the relevant result may be recorded as a limitation without blocking automatic processing.

### 4.4 Early rejection must be safe

An early `not_covered` result is permitted only when:

- The applicable policy and version are resolved for the incident date.
- All relevant coverage parts and endorsements have been considered.
- The exclusion's trigger facts are established, not merely inferred from ambiguous free text.
- No unresolved source conflict could change the outcome.
- No applicable grant or endorsement could still cover the event.
- Clause and evidence provenance can be verified.
- Fraud Level 1 is not elevated or unassessable in a material way.

If any condition fails, cancel early exit and continue with appropriate evidence analysis or review.

### 4.5 Unknown is a first-class state

Missing or uncertain facts must not be silently converted to `false`, `not_covered`, `consistent`, or `low risk`.

Use three-valued logic for policy predicates:

- `TRUE`: supported by established facts.
- `FALSE`: disproved by established facts.
- `UNKNOWN`: unavailable, uncertain, conflicting, or not yet validated.

A coverage result is determinate only when plausible values of unresolved facts cannot change the result. This is the **outcome-invariance test**.

### 4.6 Expected synthetic scenarios

Preserve these expected results while implementing the new architecture:

| Claim | Scenario | Coverage | Fraud risk | Expected route | Policy basis |
|---|---|---|---|---|---|
| `CLM-SYN-001` | Covered collision damage, consistent evidence, deductible applies | `covered` | `low` | `automatic` | C-01 and C-05 |
| `CLM-SYN-002` | Required evidence missing; reliable conclusion cannot be reached | `undetermined` | `unknown` | `human_review` | C-03 |
| `CLM-SYN-003` | Material contradictions requiring investigation | `undetermined` | `high` | `fraud_review` | C-04; retain any other clause only when supported by the actual policy and evidence |
| `CLM-SYN-004` | Mechanical failure excluded from the applicable collision coverage | `not_covered` | `low` | `automatic` | C-02 |

Do not hardcode behavior by claim ID. These are regression scenarios, not business rules to embed in production code.

**Important unresolved policy input:** confirm the exact wording and causation scope of C-02, any additional coverages or endorsements, and the exact mandatory-document requirements. Do not infer these details from clause labels alone.

---

## 5. Target Architecture at a Glance

The target is a **progressive, policy-aware pipeline**.

Basic facts, policy context, and basic fraud screening are established early. A preliminary coverage evaluation decides whether deeper analysis is needed. The existing multi-agent evidence pipeline is invoked conditionally. Final coverage and fraud assessments are then performed, followed by one deterministic decision/router component.

### 5.1 High-level flow

```mermaid
flowchart TD
    A[ S0 Claim Intake ] --> B[ S1 Basic Fact Extraction ]
    B --> C[ S2A Policy Resolution / PolicyPackage ]
    B --> D[ S2B Fraud Level 1 Screening ]
    C --> E[ S3 Preliminary Coverage Engine + Policy-aware Manifest Gate ]
    D --> E

    E -->|All early-exit guards pass| X[Eligible for guarded early exit]
    E -->|Potentially covered / uncertain / guard failed| F[ S4 Full Evidence Analysis ]
    E -->|Blocking required item absent and outcome-sensitive| H[Undetermined / Request evidence / Human review]

    F --> G[Policy-aware Evidence Sufficiency]
    G --> I[ S5A Final Coverage Engine ]
    G --> J[ S5B Fraud Level 2 ]

    X --> K[ S6 Decision Router + Coherence Checks ]
    H --> K
    I --> K
    J --> K

    K --> L[Automatic]
    K --> M[Human Review]
    K --> N[Fraud Review]
```

The diagram expresses dependencies, not a requirement to use microservices. Implement these as Python modules/functions within the current application unless the repository has a concrete reason to do otherwise.

### 5.2 Execution model

- S0 and S1 are sequential: policy resolution needs the policy identifier and incident date, while later stages need normalized facts.
- S2A (policy resolution) and S2B (Fraud L1) can run independently after S1 and may execute in parallel.
- S3 requires both the resolved policy context and BasicClaimFacts; it also considers the Fraud L1 result before early exit.
- Image and PDF extraction may run in parallel once Salim's interfaces are ready and the claim requires deep analysis.
- Generator, Reflection, and EvidenceValidator retain their existing orchestration semantics unless repository inspection demonstrates a necessary, agreed change.
- S5A (final coverage) and S5B (Fraud L2) can run in parallel after EvidenceAssessment is available. Fraud L2 must not use the coverage decision as an input to its risk calculation.
- S6 runs only after all assessments required for the selected path exist.

---

## 6. Detailed Pipeline Stages

### S0 — Claim Intake

**Responsibilities:**

- Validate the incoming claim structure.
- Create `ClaimContext`.
- Register the policy identifier and submitted artifacts.
- Assign stable artifact references and hashes where supported.
- Preserve the original source of every submitted value/document.

**Output:** `ClaimContext` plus artifact references.

No coverage or fraud decision is made here.

### S1 — Basic Fact Extraction

Extract only facts needed for policy resolution, preliminary eligibility, and basic fraud screening.

Potential facts:

- Incident date.
- Reported incident category.
- Incident description.
- Claimed amount, if provided.
- Vehicle identifier, if provided.
- Policy identifier.
- Other structured fields required by the policy catalogue.

Prefer deterministic reading of structured form fields. An LLM may map free text into a controlled taxonomy, but the output must remain explicitly provisional.

Each fact must carry enough metadata to distinguish its source and epistemic status. Recommended logical fields:

- `fact_id`
- `key`
- `value`
- `status`: `established`, `uncertain`, or `missing`
- `provenance_tier`: `declared_structured`, `document_parsed`, `model_inferred`, or `validated`
- `confidence` (optional; not proof of factual correctness)
- `source_ref` / `evidence_id`
- `extraction_method` and model/version, when applicable

A structured claimant declaration is an established **declaration**, not necessarily an established physical cause. Keep those semantics separate.

**Source-of-truth rule:** BasicClaimFacts should be a view or projection over provisional entries in the EvidenceStore where practical. Do not create a second, conflicting source of truth. If the current EvidenceStore schema cannot represent provisional facts cleanly, inspect it and propose the smallest backward-compatible extension rather than silently changing its meaning.

### S2A — Policy Resolution and PolicyPackage

Resolve the correct policy using the policy identifier and incident date.

The policy service must load the **whole applicable policy context**, not only the clauses matching the initially extracted incident category.

`PolicyPackage` should represent:

- Resolution status: `resolved`, `not_found`, `not_in_force`, or `ambiguous_version` (extend only when justified).
- Policy ID and pinned version.
- Effective dates and policy status on the incident date.
- All relevant coverage grants/parts.
- Exclusions.
- Endorsements and exceptions.
- Deductible rules and limits.
- Evidence requirements and their trigger conditions.
- Explicit clause precedence/override relationships, when established by the actual policy.
- Source document reference, clause IDs, source text, and text/span hashes where practical.

**Do not assume a universal legal precedence hierarchy.** Encode precedence and overrides from the actual policy/package. If overlapping clauses cannot be resolved using explicit policy rules, return a policy ambiguity; do not invent precedence.

For the hackathon MVP, prefer a hand-authored, versioned structured catalogue for C-01 to C-05, grounded in the actual provided policy text. RAG may retrieve exact clause text for traceability and explanation. It must not invent or autonomously rewrite executable contractual rules.

If policy resolution fails or the policy version is ambiguous, do not default to the latest policy version. Mark the coverage evaluation as unavailable/undetermined and route for resolution according to the business rules.

### S2B — Fraud Level 1 (Basic Screening)

Run a lightweight deterministic screen for every claim before early exit can be accepted.

Potential checks, only where the required data exists:

- Incident date close to policy inception/expiry.
- Reporting delay.
- Duplicate claim/artifact hashes.
- Duplicate or suspicious document metadata.
- Form-internal inconsistencies.
- Basic declared-amount outliers.
- Repeated identifiers across available synthetic records, if such data exists.

Do not implement cross-claim or network fraud detection without a dataset and a defined rule.

Output `FraudAssessment(level=basic)` with:

- `risk`: `low`, `medium`, `high`, or `unknown`.
- Signals and rule IDs.
- Supporting fact/evidence references.
- Limitations and unknown reasons.
- Whether escalation is required.

`low` means there was enough information to run the relevant screening and no material signals were found. `unknown` means the risk could not be assessed adequately. Absence of signals is not automatically `low` if the screening lacked required inputs.

An elevated or unknown material L1 result cancels early exit. The claim must follow a deeper assessment or review path. L1 elevation alone is not proof of fraud.

### S3 — Preliminary Coverage Engine and Policy-aware Manifest Gate

Use the resolved `PolicyPackage` and `BasicClaimFacts` to evaluate all potentially applicable coverage parts and endorsements.

This is a **preliminary assessment**, not an automatic final denial.

Use three-valued logic for policy predicates (`TRUE`, `FALSE`, `UNKNOWN`). Evaluate whether any plausible value of unresolved facts could change the coverage outcome.

The policy package also defines `EvidenceRequirement`s. Each requirement should express:

- What evidence/fact is required.
- The conditions under which the requirement applies (`triggered_by`).
- What it affects (`blocking_for`: coverage, payable amount, fraud confidence, or another explicit purpose).
- Whether alternative evidence is acceptable.
- Whether absence is blocking or merely a limitation.

The pre-analysis manifest check only checks submission/presence and basic metadata. It does not claim that a present file is readable or proves anything.

Suggested requirement statuses:

- `present` — a potentially relevant artifact exists.
- `missing` — no required artifact was submitted.
- `not_required` / `not_triggered` — the requirement does not apply.
- `unusable` — only after an attempted extraction/validation shows the submitted artifact cannot be used.

Do not classify a submitted but unreadable PDF as `missing`; distinguish absence from extraction failure.

#### Early-exit eligibility

The preliminary assessment may be marked `early_exit_eligible=true` only if **all** guards pass:

1. The policy is resolved, version-pinned, and in force on the incident date.
2. The preliminary engine determines `not_covered` across all possible coverage grants/parts and endorsements, not merely the category suggested by the form.
3. The result remains `not_covered` for every plausible value of unresolved facts that could otherwise matter (outcome invariance).
4. Every fact triggering the exclusion is established from a sufficiently reliable source. Model-inferred-only cause classification is insufficient.
5. No contradictory cheap-source fact or attached-document indicator could change the cause/category. If suspicious or contradictory artifacts exist, perform the appropriate evidence analysis.
6. All relevant endorsements, exceptions, and explicit policy overrides have been checked; clause provenance resolves to the actual policy version/text.
7. Fraud L1 is sufficiently assessable and not elevated.

If any guard fails, do not early-reject. Continue to deep evidence analysis or a documented review path.

**Important implementation order:** early-exit code must initially run in disabled/shadow mode. It may calculate and log eligibility, but it must not bypass full analysis or produce an automatic adverse decision until the full decision path has passed evaluation and the team explicitly enables it.

#### Blocking missing evidence

If a policy-triggered requirement is missing, assess whether it can change coverage or the payable amount:

- If it is non-blocking or outcome-invariant, record the limitation and continue.
- If it is outcome-sensitive and no available evidence can resolve it, produce an undetermined assessment with a recommended action such as `request_documents` / human review. Do not invoke an expensive parser for a document that was never submitted.
- If an alternative submitted artifact may satisfy the requirement, continue evidence analysis to evaluate that alternative.

Do not send every missing-document claim to a human automatically.

### S4 — Full Evidence Analysis (Existing Pipeline)

This stage reuses the current evidence-processing work.

When required and when Salim's integration interfaces are ready:

1. Run relevant Image Analysis and PDF Analysis work. Independent modality work can run in parallel.
2. Persist observations as evidence with source references and evidence IDs in the EvidenceStore.
3. Run the existing GeneratorAgent.
4. Run the existing ReflectionAgent.
5. Run the existing EvidenceValidator.
6. Run policy-aware evidence sufficiency checks against the `EvidenceRequirement`s from `PolicyPackage`.

Reuse existing Phase 3 safeguards, including:

- Recompute contradictions using actual EvidenceStore values.
- Preserve `relevant`, `uncertain`, and `not_applicable` distinctions.
- Do not equate missing evidence with fraud.
- Do not equate absent findings with successful validation.
- Keep citations and evidence IDs valid and specific to each check.
- Make tool failures and incomplete analyses observable.

#### Policy-aware sufficiency after extraction

For every triggered requirement, distinguish:

- Present and usable.
- Missing because it was not submitted.
- Submitted but unusable because extraction/validation failed.
- Not required or not triggered.
- Satisfied by an explicitly permitted alternative.

Determine whether each gap can change coverage, amount, or fraud confidence. An immaterial uncertainty can be retained as a limitation without automatically forcing human review.

The existing EvidenceValidator remains responsible for evidence integrity and analysis validity. Policy-derived sufficiency is an additional check that uses the policy requirements; do not overload the validator with contractual interpretation it does not own.

### S5A — Final Coverage Assessment

Run the **same CoverageEngine** used at S3, now with validated facts and the completed EvidenceAssessment.

Do not create a completely separate preliminary and final engine with duplicated rules.

Use one `CoverageAssessment` contract with a `stage` field:

- `preliminary`
- `final`

The final result must be one of:

- `covered`
- `not_covered`
- `undetermined`

The engine must:

- Evaluate all applicable coverage grants, exclusions, endorsements, and explicit precedence rules.
- Use three-valued logic and outcome invariance.
- Calculate deductible only when the required amount/basis is established.
- Explain which predicates were true, false, or unknown.
- Cite existing evidence/fact IDs and policy clause IDs/version.
- Distinguish a missing payable-amount input from a coverage question when the policy allows those decisions to be separated.

An LLM may help map free text to a controlled incident taxonomy or draft an explanation from the rule trace. It must not invent a new coverage rule or override the deterministic result.

### S5B — Fraud Level 2 (Full Assessment)

After full EvidenceAssessment, run Level 2 in parallel with final coverage evaluation where practical.

Level 2 should be based on explainable signals such as:

- Material cross-modal contradictions.
- Verified date/amount/location inconsistencies.
- Document manipulation indicators reported by a validated PDF/file-forensics component.
- Duplicate/reused document or image indicators, if implemented and supported by data.
- Other explicit rules with source references.

Use the Phase 3 ReflectionAgent outputs as potential inputs/signals, not as an automatic fraud verdict. A contradiction becomes a fraud signal only when the relevant rule and evidence support that interpretation.

Fraud Level 2 must not consume the coverage decision as an input to its risk score. Coverage and fraud results meet only at final aggregation/routing.

For a fully analyzed claim, a deterministic L2 rules pass over the available EvidenceAssessment is appropriate for the MVP. Do not introduce a trained fraud ML model without labeled data and evaluation.

### S6 — Decision Assembly and Routing

Use one deterministic `DecisionRouter` module to:

1. Verify that required assessments for the selected execution path exist.
2. Re-resolve every evidence/fact/clause/rule reference.
3. Check that the policy version is pinned and matches the assessment.
4. Check that no missing assessment is silently interpreted as successful.
5. Check coherence between coverage, evidence, and fraud results.
6. Apply explicit routing priorities.
7. Produce an immutable/auditable `FinalDecision`.

Do not create unnecessary separate microservices or agents for decision aggregation and routing. A small module with clear pure functions is sufficient.

---

## 7. Routing Rules

Coverage, fraud, and route must remain separate fields in the final result.

### 7.1 Recommended routing precedence

Use first-match routing, with the following safeguards:

1. **Critical processing/coherence failure:** `human_review` when required results, provenance, policy version, or deterministic validations cannot be trusted. A fraud route is allowed only when a high fraud signal is independently verified and is not itself derived from the failed component.
2. **Verified high fraud risk or elevated L1 that remains unresolved after required investigation:** `fraud_review`, regardless of coverage result. Preserve the coverage result; do not overwrite it.
3. **Coverage `undetermined`, unresolved policy ambiguity, or material outcome-sensitive uncertainty:** `human_review`.
4. **Fraud `unknown` because the risk could not be assessed sufficiently:** do not treat as low. Use `human_review` unless a documented early-exit policy explicitly permits the reduced assessment; default MVP behavior is human review.
5. **Fraud `medium`:** default to `human_review` for the MVP until a threshold and business handling rule are explicitly approved. Do not silently choose a routing policy.
6. **Determinate `covered` or `not_covered` with valid provenance and low fraud risk:** `automatic`, subject to any applicable human-confirmation/compliance configuration.

A `not_covered` claim with high fraud risk routes to `fraud_review`; its coverage status remains `not_covered`. Do not automatically notify/reject/pay while a fraud investigation is pending unless an approved business rule explicitly defines that behavior.

A `covered` claim with high fraud risk routes to `fraud_review`; coverage remains `covered`, while payment/release is held according to business policy.

### 7.2 Human review is about materiality

An uncertainty is material when at least one plausible value could change:

- Which policy coverage applies.
- Whether an exclusion applies.
- Whether an endorsement changes the result.
- Whether a required policy condition is satisfied.
- The deductible or payable amount, when that is a decision being made.

If the uncertainty cannot change the decision being made, record it as a limitation and continue where permitted.

---

## 8. Recommended Contracts and Ownership

The following are **logical contracts**. Before implementation, inspect the real repository models and reuse/extend them where sensible. Do not create duplicate models with overlapping meanings.

### 8.1 `BasicClaimFacts`

A view/projection over provisional facts in the EvidenceStore, not a competing source of truth.

Core meaning:

- Facts needed for early policy evaluation.
- Value, epistemic status, provenance tier, confidence, source reference, extraction method.
- No fact is promoted to validated merely because an LLM returned high confidence.

### 8.2 `PolicyPackage`

A deterministic policy resolution result.

Core meaning:

- Policy resolution status and pinned version.
- All relevant coverages, exclusions, endorsements, deductibles, limits, and policy conditions.
- Evidence requirements with trigger and blocking semantics.
- Explicit override/precedence relations grounded in the actual contract.
- Clause IDs, effective dates, source text references/hashes.

### 8.3 `EvidenceAssessment`

Use the existing evidence-analysis output where possible. It should contain:

- Evidence integrity/analysis state.
- Relevance and consistency assessments.
- Contradictions and uncertainties.
- Ingestion/extraction issues.
- Valid evidence IDs and provenance.
- Policy-aware requirement status after the requirements are evaluated.
- Limitations and diagnostics.

### 8.4 `CoverageAssessment`

One contract reused at preliminary and final stages.

Recommended logical fields:

- `stage`: `preliminary` or `final`.
- `decision`: `covered`, `not_covered`, `undetermined`.
- `determinacy` / outcome-invariance result.
- `fact_basis`: `declared` or `validated`.
- `rule_trace`: rule result (`TRUE`, `FALSE`, `UNKNOWN`), fact/evidence IDs, clause ID and policy version.
- `blocking_unknowns` and possible resolving evidence/modality.
- Non-blocking limitations.
- Triggered evidence requirement statuses.
- Deductible and calculation trace, when calculable.
- `early_exit_eligible` plus per-guard result codes.
- Explanation derived from the rule trace.

### 8.5 `FraudAssessment`

One contract with an assessment level:

- `level`: `basic` or `full`.
- `risk`: `low`, `medium`, `high`, or `unknown`.
- Signals: signal ID, rule ID, severity, description, supporting fact/evidence IDs.
- Limitations and unknown reason.
- Investigation recommendation.

Never represent suspected fraud as proven fraud.

### 8.6 `FinalDecision`

An immutable audit result containing:

- Claim ID.
- Coverage decision and basis.
- Fraud risk and assessment level.
- Evidence status, including `not_analyzed_early_exit` when a permitted early exit is used.
- Final route: `automatic`, `human_review`, or `fraud_review`.
- Supporting evidence/fact IDs.
- Supporting policy clause IDs and policy version.
- Rule trace references.
- Reason codes and explanation.
- Limitations and recommended action.
- Coherence-check results.
- Relevant software/model/prompt/rule versions where available.

---

## 9. Deterministic vs LLM Responsibilities

| Component | Preferred approach | Boundary |
|---|---|---|
| Intake and artifact registration | Deterministic | Validate structure and preserve references |
| Structured form extraction | Deterministic | Do not infer physical truth from a declaration |
| Free-text incident taxonomy mapping | Bounded LLM or deterministic parser | Controlled enum, source span, uncertain state |
| Policy resolution/versioning | Deterministic | Never silently use latest version |
| Policy clause retrieval | Search/RAG or indexed lookup | Return exact source text and IDs |
| Policy rule catalogue | Curated, versioned, human-approved | No live LLM rule invention |
| Coverage evaluation | Deterministic | Three-valued logic and traceable rule execution |
| Image/PDF observations | Salim's multimodal agents | Output observations/evidence, not coverage decisions |
| Generator/Reflection | Existing bounded agent pipeline | Evidence reasoning, validated by deterministic code |
| Evidence integrity and citations | Deterministic validation | Recompute from actual EvidenceStore values |
| Fraud L1/L2 rules | Deterministic for MVP | Explainable signals with sources |
| Final aggregation and routing | Deterministic | Explicit priority and coherence rules |
| User-facing explanation wording | Optional LLM | Must be generated from a verified decision trace; cannot change the decision |

---

## 10. Migration Strategy: Evolve the Existing Architecture, Do Not Rewrite It

### 10.1 Target mapping

| Existing capability | Target role | Migration approach |
|---|---|---|
| Claim/data ingestion | S0 Intake | Reuse; add only missing artifact/policy context fields |
| EvidenceStore | Shared evidence/fact store | Preserve existing semantics; extend compatibly if required |
| Existing form/metadata parsing | S1 Basic facts | Reuse suitable extractors; avoid duplicate extraction |
| Image Analysis Agent (Salim) | S4 multimodal evidence | Integrate through agreed interface when ready; do not modify now |
| PDF Analysis Agent (Salim) | S4 multimodal evidence | Integrate through agreed interface when ready; do not modify now |
| GeneratorAgent | S4 evidence reasoning | Reuse |
| ReflectionAgent | S4 evidence review | Reuse Phase 3 protections |
| EvidenceValidator | S4 evidence validation | Reuse for policy-independent integrity/analysis validity |
| AgentOrchestrator | S4 coordination | Reuse; extend only after interface and behavior inspection |
| Deterministic evidence tools | S4 evidence support | Reuse; do not duplicate their responsibilities in CoverageEngine |
| New PolicyService | S2A | Add |
| New CoverageEngine | S3 and S5A | Add one engine, run at two stages |
| New FraudScreening | S2B and S5B | Add basic/full deterministic rules |
| New DecisionRouter | S6 | Add one module for aggregation, coherence checks, and routing |

### 10.2 Compatibility rules

- Keep the existing EvidenceStore and Phase 3 contracts working while new policy/decision modules are introduced.
- Prefer additive fields and backward-compatible adapters over broad schema rewrites.
- Do not rename or move existing agents just to match this document's conceptual module names.
- Do not introduce a new framework, database, microservice, or agent orchestration platform unless the current project demonstrates a concrete need.
- Do not implement RAG over a complex policy corpus if the MVP has only a small, curated C-01..C-05 catalogue. A structured policy package plus exact clause retrieval is sufficient for the MVP.
- Do not implement full targeted modality orchestration until Salim's interfaces are stable and the full claim path works.

---

## 11. Incremental Implementation Roadmap

Implement one milestone at a time. Each milestone must have a small scope, explicit tests, and a review before moving to the next.

### Milestone 0 — Repository and Interface Inventory (READ-ONLY)

Before writing code, inspect the current repository and report:

1. Current branch, working tree, and test baseline.
2. Actual modules/models for EvidenceStore, claim context, evidence analysis, Generator, Reflection, EvidenceValidator, and AgentOrchestrator.
3. Existing policy/coverage/fraud/routing code, if any.
4. Actual Image/PDF agent interface status, current owners, and any uncommitted work visible in the checkout.
5. Shared schemas/adapters those agents consume or produce.
6. Which target contracts already exist and which are missing.
7. A file-by-file migration map: reuse, extend, add, or leave untouched.
8. Any mismatch between this document and the actual repository.

**Do not modify files during Milestone 0.** Do not run formatters that rewrite files. Do not commit, push, or switch branches.

### Milestone 1 — PolicyPackage and PolicyService

- Inspect the actual policy fixtures and clause text.
- Confirm C-01..C-05 meaning from source documents; do not infer missing wording.
- Create a small, structured, versioned policy catalogue.
- Resolve policy ID and incident date to a pinned `PolicyPackage`.
- Represent coverages, exclusions, endorsements, deductibles, and evidence requirements.
- Add tests for policy version, date validity, clause references, missing policy, and ambiguous resolution.
- Do not implement early rejection yet.

### Milestone 2 — CoverageEngine (FINAL path first)

- Implement deterministic three-valued predicate evaluation.
- Evaluate every applicable coverage and endorsement in the policy package.
- Implement outcome-invariance checks for unresolved facts.
- Support `covered`, `not_covered`, and `undetermined`.
- Apply deductible only when the amount basis is established.
- Produce a trace that references facts/evidence and clause IDs/version.
- Test C-01..C-05 semantics and negative/unknown cases.
- Do not activate early exit yet.

### Milestone 3 — FraudAssessment and DecisionRouter

- Implement deterministic Fraud L1 using available synthetic fields.
- Implement Fraud L2 as rules over the existing EvidenceAssessment / Reflection outputs.
- Keep fraud independent from coverage.
- Implement one DecisionRouter with coherence checks and explicit route priorities.
- Decide the default handling for `medium` risk; until the business rule is approved, use conservative human review.
- Test coverage/fraud combinations, especially `not_covered + high fraud` and `covered + high fraud`.

### Milestone 4 — Full End-to-End Decision Path

Integrate the existing evidence pipeline with PolicyService, final CoverageEngine, FraudAssessment, and DecisionRouter.

Required regression outcomes:

- CLM-SYN-001 → covered, low fraud, automatic.
- CLM-SYN-002 → undetermined, unknown fraud, human review.
- CLM-SYN-003 → undetermined, high fraud, fraud review.
- CLM-SYN-004 → not covered, low fraud, automatic.

Also test policy ambiguity, unusable documents, immaterial uncertainty, outcome-sensitive missing evidence, and processing failures.

At this milestone, the full decision path must work without relying on automatic early exit.

### Milestone 5 — Basic Facts, Preliminary Coverage, and Manifest Gate

- Formalize BasicClaimFacts with provenance tiers and status.
- Reuse existing fields/extractors; avoid creating duplicate sources of truth.
- Evaluate policy-derived manifest requirements before deep analysis.
- Add preliminary execution of the same CoverageEngine.
- Produce early-exit eligibility and explicit guard outcomes.
- Initially keep early exit disabled/shadow-only.

### Milestone 6 — Calibrate and Enable Guarded Early Exit

- Expand the synthetic evaluation set beyond the four golden claims (target at least 12–15 meaningful variants before enabling automatic early exit).
- Include misclassified incident categories, causation ambiguity, endorsement cases, missing/alternative evidence, conflicting attachments, and L1 fraud anomalies.
- Compare shadow early-exit results against full analysis.
- Measure false early-exit decisions, extraction accuracy, latency, and cost.
- Enable early exit only after the team reviews results and explicitly approves it.

### Milestone 7 — Post-MVP Improvements

Only after the full path and guarded early exit are stable:

- Targeted modality invocation based on `blocking_unknowns`.
- More advanced semantic/vector/graph RAG if the policy corpus warrants it.
- Automated document-request workflow.
- Cross-claim fraud detection, only with appropriate data and evaluation.
- Learned fraud models, only with labeled data and proper validation.
- Reviewer UI, audit exports, and expanded observability.

---

## 12. Evaluation and Acceptance Criteria

A milestone is not complete merely because the happy-path fixture passes.

At minimum, test:

### Policy and coverage

- Correct policy version selected for the incident date.
- No silent fallback to the latest policy version.
- All relevant coverage parts and endorsements are checked.
- Exclusion and endorsement precedence follows explicit policy data.
- Unknown facts remain unknown.
- An unresolved fact that could change the result yields `undetermined`.
- An unresolved fact that cannot change the result does not unnecessarily block the decision.
- Deductible computation is deterministic and traceable.

### Evidence and provenance

- Every cited evidence ID resolves in EvidenceStore.
- Every cited clause ID resolves in the pinned PolicyPackage.
- Facts preserve source and provenance tier.
- `missing`, `unusable`, `not_required`, and `not_triggered` remain distinct.
- The existing Phase 3 guarantees remain intact.
- Image/PDF integration tests use Salim's actual interfaces when available; do not mock the real tool selection path when testing its behavior.

### Fraud and routing

- `not_covered` does not force fraud risk to low.
- Missing evidence alone does not produce high fraud.
- High fraud does not overwrite coverage status.
- `unknown` risk is not silently treated as low.
- `not_covered + high` routes to fraud review while preserving not-covered status.
- `covered + high` routes to fraud review and does not release payment automatically.
- A critical processing failure is observable and cannot be interpreted as a successful assessment.

### Early exit

- Model-inferred-only exclusion facts cannot trigger early exit.
- Conflicting cheap sources cancel early exit.
- An applicable endorsement cancels an otherwise apparent exclusion.
- Any elevated/unassessable material L1 fraud result cancels early exit.
- Policy ambiguity cancels early exit.
- Early exit remains disabled until shadow evaluation is reviewed.

### Quality gates

- Run the full test suite after each milestone.
- Keep existing tests passing; add new tests instead of weakening old ones.
- Record test count and command output in the milestone report.
- Inspect `git diff` and `git status` before finishing a milestone.
- No milestone may silently alter Salim-owned files or shared interfaces.

---

## 13. Antigravity Working Protocol

Antigravity must follow these rules whenever working on VeriClaim:

1. Read this document first and treat it as the target architecture reference unless Yassir explicitly changes it.
2. Inspect the current repository before assuming any file path, contract, owner, or feature exists.
3. Distinguish **current implementation**, **target design**, and **proposed changes** in every report.
4. Work incrementally, one milestone and one bounded task at a time.
5. Before editing, report the exact files expected to change and why.
6. Preserve all working Phase 3 behavior and tests.
7. Protect Salim's Image/PDF agent implementation and shared interfaces as described in Section 3.
8. Do not commit, push, or switch branches unless Yassir explicitly requests it.
9. Do not edit `.env`, secrets, or credentials. Use `.env.example` only when an explicitly approved configuration change is needed.
10. Do not begin the next milestone until the current one has tests, a concise completion report, and Yassir's review.
11. If this document conflicts with actual source behavior or policy text, stop and report the discrepancy. Do not silently invent a resolution.
12. Do not hardcode claim IDs or fixture-specific behavior in production logic.
13. Use deterministic business logic for coverage, fraud rules, evidence requirement evaluation, and routing. LLM outputs must be bounded, validated, and traceable.

### First task to give Antigravity after adding this document

> Read `VERICLAIM_TARGET_ARCHITECTURE.md` completely. Then perform **Milestone 0 only: Repository and Interface Inventory (READ-ONLY)**. Map the existing implementation to the target architecture, identify reusable components and missing modules, inspect Salim's current Image/PDF agent interfaces without modifying them, and provide a file-by-file migration plan. Run the existing test suite to establish the real baseline if doing so does not modify files. Do not create, edit, rename, or delete files. Do not format code. Do not commit, push, or switch branches. Stop after the inventory and wait for review.

---

## 14. Final Architectural Decision

The target architecture is a **progressive policy-aware claims pipeline**:

1. Intake and basic fact extraction.
2. Policy resolution and Fraud L1 screening.
3. Preliminary three-valued coverage evaluation and policy-aware manifest check.
4. Conditional reuse of the existing deep evidence-analysis pipeline.
5. Final coverage and Fraud L2 assessments.
6. Deterministic decision assembly and routing.
7. Guarded early exit enabled only after the complete path has been validated and shadow-tested.

The system must not confuse:

- A claimant declaration with a verified physical fact.
- A missing document with fraud.
- `UNKNOWN` with `FALSE`.
- `not_covered` with low fraud risk.
- An evidence-analysis failure with a successful assessment.
- A preliminary eligibility result with a final coverage decision.

**The migration objective is to add the missing business-decision layers around the existing evidence foundation, not to replace that foundation.**
