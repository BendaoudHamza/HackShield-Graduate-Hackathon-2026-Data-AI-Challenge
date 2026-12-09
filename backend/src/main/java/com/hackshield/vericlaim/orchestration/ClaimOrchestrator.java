package com.hackshield.vericlaim.orchestration;

import com.hackshield.vericlaim.agents.AgentContext;
import com.hackshield.vericlaim.agents.AgentResult;
import com.hackshield.vericlaim.agents.EvidenceAgent;
import com.hackshield.vericlaim.agents.ImageAgent;
import com.hackshield.vericlaim.arbiter.BlindArbiter;
import com.hackshield.vericlaim.config.VeriClaimProperties;
import com.hackshield.vericlaim.consistency.ConsistencyAuditor;
import com.hackshield.vericlaim.contract.ContractReasoner;
import com.hackshield.vericlaim.domain.ClaimDecision;
import com.hackshield.vericlaim.domain.ClaimSubmission;
import com.hackshield.vericlaim.domain.ClauseFinding;
import com.hackshield.vericlaim.domain.ConsistencyReport;
import com.hackshield.vericlaim.domain.ConsistencyStatus;
import com.hackshield.vericlaim.domain.CoverageDecision;
import com.hackshield.vericlaim.domain.ErrorState;
import com.hackshield.vericlaim.domain.EvidenceStore;
import com.hackshield.vericlaim.domain.FraudAssessment;
import com.hackshield.vericlaim.domain.FraudRisk;
import com.hackshield.vericlaim.domain.Policy;
import com.hackshield.vericlaim.domain.ProcessingTrace;
import com.hackshield.vericlaim.domain.Route;
import com.hackshield.vericlaim.domain.SourceType;
import com.hackshield.vericlaim.domain.TraceStep;
import com.hackshield.vericlaim.evidence.CitationCheck;
import com.hackshield.vericlaim.evidence.CitationValidator;
import com.hackshield.vericlaim.evidence.EvidenceStoreAssembler;
import com.hackshield.vericlaim.evidence.EvidenceStoreSchemaValidator;
import com.hackshield.vericlaim.evidence.SchemaValidationResult;
import com.hackshield.vericlaim.facts.ClaimFacts;
import com.hackshield.vericlaim.facts.FactProjector;
import com.hackshield.vericlaim.fraud.FraudAggregator;
import com.hackshield.vericlaim.intake.ClaimIntakeValidator;
import com.hackshield.vericlaim.intake.IntakeReport;
import com.hackshield.vericlaim.letter.LetterGenerator;
import com.hackshield.vericlaim.metrics.MetricsService;
import com.hackshield.vericlaim.store.PolicyRepository;
import jakarta.annotation.PostConstruct;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.concurrent.CompletableFuture;
import java.util.concurrent.ExecutorService;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.stereotype.Service;

/**
 * The coordinator, and it is ordinary code.
 *
 * <p>ARCHITECTURE.md requires that no language model decide which control steps run. The sequence
 * here is therefore fixed, the retries are counted in a loop, and every outcome including failure
 * is written to the trace. A model, when configured at all, is reachable from exactly two places:
 * the image agent's analyzer port and the letter generator.
 *
 * <p>The five error states are produced here:
 * {@code invalid_input} by intake, {@code low_quality} and {@code extraction_failed} by the agents,
 * {@code citation_invalid} by the citation guard, and {@code needs_human_review} by the arbiter or
 * by any of the above that leaves the file undecidable.
 */
@Service
public class ClaimOrchestrator {

    private static final Logger log = LoggerFactory.getLogger(ClaimOrchestrator.class);

    private final ClaimIntakeValidator intakeValidator;
    private final List<EvidenceAgent> agents;
    private final ImageAgent imageAgent;
    private final EvidenceStoreAssembler assembler;
    private final EvidenceStoreSchemaValidator schemaValidator;
    private final FactProjector factProjector;
    private final ConsistencyAuditor consistencyAuditor;
    private final FraudAggregator fraudAggregator;
    private final ContractReasoner contractReasoner;
    private final BlindArbiter arbiter;
    private final CitationValidator citationValidator;
    private final LetterGenerator letterGenerator;
    private final PolicyRepository policyRepository;
    private final MetricsService metrics;
    private final VeriClaimProperties properties;
    private final ExecutorService agentExecutor;

    public ClaimOrchestrator(ClaimIntakeValidator intakeValidator,
                             List<EvidenceAgent> agents,
                             ImageAgent imageAgent,
                             EvidenceStoreAssembler assembler,
                             EvidenceStoreSchemaValidator schemaValidator,
                             FactProjector factProjector,
                             ConsistencyAuditor consistencyAuditor,
                             FraudAggregator fraudAggregator,
                             ContractReasoner contractReasoner,
                             BlindArbiter arbiter,
                             CitationValidator citationValidator,
                             LetterGenerator letterGenerator,
                             PolicyRepository policyRepository,
                             MetricsService metrics,
                             VeriClaimProperties properties,
                             ExecutorService agentExecutor) {
        this.intakeValidator = intakeValidator;
        this.agents = agents;
        this.imageAgent = imageAgent;
        this.assembler = assembler;
        this.schemaValidator = schemaValidator;
        this.factProjector = factProjector;
        this.consistencyAuditor = consistencyAuditor;
        this.fraudAggregator = fraudAggregator;
        this.contractReasoner = contractReasoner;
        this.arbiter = arbiter;
        this.citationValidator = citationValidator;
        this.letterGenerator = letterGenerator;
        this.policyRepository = policyRepository;
        this.metrics = metrics;
        this.properties = properties;
        this.agentExecutor = agentExecutor;
    }

    @PostConstruct
    void describeRuntime() {
        metrics.describeRuntime(imageAgent.analyzerName(), letterGenerator.llmEnabled());
    }

    public ProcessedClaim process(ClaimSubmission submission, Path claimRoot) {
        long startedNanos = System.nanoTime();
        List<TraceStep> steps = new ArrayList<>();
        String claimId = submission == null || submission.claimId() == null
                ? "UNKNOWN" : submission.claimId();

        // ---- Step 1: intake validation -------------------------------------------------------
        long stepStart = System.nanoTime();
        IntakeReport intake = intakeValidator.validate(submission, claimRoot);
        steps.add(new TraceStep("intake-validation",
                intake.accepted() ? TraceStep.OK : TraceStep.FAILED,
                elapsed(stepStart), 1,
                intake.accepted()
                        ? intake.warnings().isEmpty()
                                ? "Dossier recevable."
                                : "Dossier recevable avec reserves : " + String.join(" | ", intake.warnings())
                        : "Dossier rejete : " + String.join(" | ", intake.errors()),
                List.of()));

        if (!intake.accepted()) {
            return rejectInvalidInput(submission, claimId, intake, steps, startedNanos);
        }

        // ---- Step 2: classification and policy lookup ----------------------------------------
        stepStart = System.nanoTime();
        Policy policy = policyRepository.findById(submission.effectivePolicyId())
                .orElseGet(() -> PolicyRepository.fromInlineSummary(submission.policy()));
        Map<String, Long> modalityCounts = new LinkedHashMap<>();
        for (SourceType modality : List.of(SourceType.FORM, SourceType.PDF, SourceType.IMAGE, SourceType.AUDIO)) {
            long count = intake.resolvedAttachments().stream()
                    .filter(a -> a.inferredModality() == modality)
                    .count();
            if (count > 0) {
                modalityCounts.put(modality.value(), count);
            }
        }
        steps.add(new TraceStep("classification", TraceStep.OK, elapsed(stepStart), 1,
                "Modalites detectees : " + (modalityCounts.isEmpty() ? "formulaire seul" : modalityCounts)
                        + " ; contrat " + (policy == null ? "introuvable" : policy.policyId()),
                List.of()));

        // ---- Step 3: specialist agents, in parallel -------------------------------------------
        AgentContext context = new AgentContext(submission, claimRoot, policy, intake,
                com.hackshield.vericlaim.agents.IncidentTypeResolver.resolve(submission));
        List<AgentResult> results = runAgents(context, steps);
        results.forEach(metrics::recordAgent);

        boolean anyLowQuality = results.stream()
                .anyMatch(r -> r.status() == AgentResult.Status.LOW_QUALITY);
        boolean anyFailed = results.stream().anyMatch(r -> r.status() == AgentResult.Status.FAILED);

        // ---- Step 4: assemble and validate the EvidenceStore ---------------------------------
        stepStart = System.nanoTime();
        EvidenceStore store = assembler.assemble(claimId, submission.effectiveDomain(), results);
        SchemaValidationResult schemaResult = schemaValidator.validate(store);
        int schemaViolations = schemaResult.violations().size();
        int regenerations = 0;

        if (!schemaResult.valid()) {
            // An invalid store is never passed on. The offending evidence is dropped and the store
            // is rebuilt once; if it is still invalid the claim goes to a human.
            metrics.recordSchemaViolations(schemaViolations);
            log.warn("EvidenceStore for {} violated the schema: {}", claimId, schemaResult.summary());
            if (regenerations < properties.getDecision().getMaxRegenerations()) {
                regenerations++;
                metrics.recordRegeneration();
                List<AgentResult> sanitised = results.stream()
                        .map(ClaimOrchestrator::dropInvalidEvidence)
                        .toList();
                store = assembler.assemble(claimId, submission.effectiveDomain(), sanitised);
                schemaResult = schemaValidator.validate(store);
            }
        }
        steps.add(new TraceStep("evidence-store", schemaResult.valid() ? TraceStep.OK : TraceStep.FAILED,
                elapsed(stepStart), 1 + regenerations,
                "EvidenceStore " + schemaResult.summary() + " ; "
                        + store.evidences().size() + " preuve(s) retenue(s).",
                store.evidences().stream().map(e -> e.evidenceId()).toList()));

        if (!schemaResult.valid()) {
            return rejectInvalidStore(submission, claimId, intake, store, schemaResult, steps,
                    startedNanos, schemaViolations, regenerations);
        }

        // ---- Step 5: consistency audit --------------------------------------------------------
        stepStart = System.nanoTime();
        ClaimFacts facts = factProjector.project(store);
        ConsistencyReport consistency = consistencyAuditor.audit(facts);
        store = store.withConsistency(consistency);
        steps.add(new TraceStep("consistency-audit", TraceStep.OK, elapsed(stepStart), 1,
                "Statut " + consistency.status().value()
                        + (consistency.issues().isEmpty() ? "" : " : " + String.join(" | ", consistency.issues())),
                List.of()));

        // ---- Step 6: fraud aggregation --------------------------------------------------------
        stepStart = System.nanoTime();
        FraudAssessment fraud = fraudAggregator.assess(facts, consistency);
        store = store.withFraud(fraud);
        steps.add(new TraceStep("fraud-aggregation", TraceStep.OK, elapsed(stepStart), 1,
                "Score " + fraud.score() + " (" + fraud.risk().value() + "), "
                        + fraud.signalDetails().size() + " signal(aux) declenche(s).",
                fraud.signalDetails().stream().map(s -> s.signalId()).toList()));

        // ---- Step 7: contract reasoning -------------------------------------------------------
        stepStart = System.nanoTime();
        List<ClauseFinding> clauseFindings = contractReasoner.reason(facts, fraud, consistency);
        List<String> applicable = clauseFindings.stream()
                .filter(ClauseFinding::applicable)
                .map(ClauseFinding::clauseId)
                .toList();
        steps.add(new TraceStep("contract-reasoning", TraceStep.OK, elapsed(stepStart), 1,
                "Clauses applicables : " + (applicable.isEmpty() ? "aucune" : String.join(", ", applicable)),
                applicable));

        // ---- Step 8: blind arbitration + citation guard ---------------------------------------
        stepStart = System.nanoTime();
        ClaimDecision decision = arbiter.decide(store, clauseFindings);
        CitationCheck citationCheck = citationValidator.validate(decision, store, contractReasoner.contract());
        int arbitrationAttempts = 1;

        if (!citationCheck.valid()) {
            // citation_invalid: a decision citing something that does not exist is rejected outright.
            log.warn("Decision for {} cited unresolvable evidence {}", claimId, citationCheck.unknown());
            if (regenerations < properties.getDecision().getMaxRegenerations()) {
                regenerations++;
                arbitrationAttempts++;
                metrics.recordRegeneration();
                decision = arbiter.decide(store, clauseFindings);
                citationCheck = citationValidator.validate(decision, store, contractReasoner.contract());
            }
            if (!citationCheck.valid()) {
                decision = forceHumanReview(decision, citationCheck, store);
            }
        }
        metrics.recordCitations(citationCheck);
        steps.add(new TraceStep("blind-arbitration",
                citationCheck.valid() ? TraceStep.OK : TraceStep.DEGRADED,
                elapsed(stepStart), arbitrationAttempts,
                "Decision " + decision.decision().value() + " / " + decision.route().value()
                        + " ; " + citationCheck.checked() + " citation(s), "
                        + citationCheck.unknown().size() + " non resolue(s).",
                decision.citations()));

        // ---- Step 9: degradation from agent problems ------------------------------------------
        decision = applyAgentDegradation(decision, anyLowQuality, anyFailed, results);

        // ---- Step 10: outbound letter ---------------------------------------------------------
        stepStart = System.nanoTime();
        String letter = letterGenerator.draft(decision);
        decision = decision.withLetter(letter);
        steps.add(new TraceStep("letter-generation", TraceStep.OK, elapsed(stepStart), 1,
                letterGenerator.llmEnabled()
                        ? "Lettre generee par modele a partir du brouillon deterministe."
                        : "Lettre generee a partir du modele deterministe (aucun LLM configure).",
                List.of()));

        // ---- Trace, cost and metrics ----------------------------------------------------------
        long totalMs = elapsed(startedNanos);
        double cost = estimateCost(results);
        ProcessingTrace trace = new ProcessingTrace(claimId, steps, totalMs,
                letterGenerator.llmEnabled(), imageAgent.analyzerName(),
                schemaViolations, regenerations, cost);
        decision = decision.withTrace(trace);
        metrics.recordClaim(decision, totalMs, cost);

        return new ProcessedClaim(claimId, submission, intake, store, decision, schemaResult, citationCheck);
    }

    /** Agents run concurrently; each one's failure is isolated and retried on its own budget. */
    private List<AgentResult> runAgents(AgentContext context, List<TraceStep> steps) {
        List<CompletableFuture<AgentResult>> futures = agents.stream()
                .map(agent -> CompletableFuture.supplyAsync(
                        () -> runWithRetries(agent, context), agentExecutor))
                .toList();

        List<AgentResult> results = new ArrayList<>();
        for (CompletableFuture<AgentResult> future : futures) {
            results.add(future.join());
        }
        results.sort((left, right) -> left.agentName().compareTo(right.agentName()));
        results.forEach(result -> steps.add(new TraceStep(
                "agent:" + result.agentName(), result.traceStatus(),
                result.durationMs(), result.attempts(), result.detail(),
                result.evidences().stream().map(e -> e.evidenceId()).toList())));
        return results;
    }

    private AgentResult runWithRetries(EvidenceAgent agent, AgentContext context) {
        int maxAttempts = 1 + Math.max(0, properties.getDecision().getAgentRetries());
        AgentResult last = null;
        for (int attempt = 1; attempt <= maxAttempts; attempt++) {
            try {
                AgentResult result = agent.run(context);
                last = new AgentResult(result.agentName(), result.modality(), result.evidences(),
                        result.status(), result.detail(), result.durationMs(), attempt);
                if (result.status() != AgentResult.Status.FAILED) {
                    return last;
                }
            } catch (RuntimeException e) {
                // An agent that throws is a bug, not a claim problem; it must not take the run down.
                log.error("Agent {} threw on attempt {}: {}", agent.name(), attempt, e.toString());
                last = new AgentResult(agent.name(), agent.modality(), List.of(),
                        AgentResult.Status.FAILED,
                        "Echec de l'agent : " + e.getClass().getSimpleName() + " - " + e.getMessage(),
                        0, attempt);
            }
        }
        return last;
    }

    /** Keeps only evidence that satisfies the contract, so a rebuilt store can pass validation. */
    private static AgentResult dropInvalidEvidence(AgentResult result) {
        List<com.hackshield.vericlaim.domain.Evidence> kept = result.evidences().stream()
                .filter(e -> com.hackshield.vericlaim.domain.Evidence.ID_PATTERN
                        .matcher(e.evidenceId()).matches())
                .filter(e -> e.confidence() >= 0.0 && e.confidence() <= 1.0)
                .filter(e -> e.claim() != null && !e.claim().isBlank())
                .toList();
        if (kept.size() == result.evidences().size()) {
            return result;
        }
        return new AgentResult(result.agentName(), result.modality(), kept,
                AgentResult.Status.DEGRADED,
                result.detail() + " | " + (result.evidences().size() - kept.size())
                        + " preuve(s) ecartee(s) pour non-conformite au schema.",
                result.durationMs(), result.attempts());
    }

    /** An unusable image or document cannot leave an automatic verdict standing. */
    private ClaimDecision applyAgentDegradation(ClaimDecision decision, boolean anyLowQuality,
                                                boolean anyFailed, List<AgentResult> results) {
        if (!anyLowQuality && !anyFailed) {
            return decision;
        }
        List<String> errorStates = new ArrayList<>(decision.errorStates());
        if (anyLowQuality && !errorStates.contains(ErrorState.LOW_QUALITY.value())) {
            errorStates.add(ErrorState.LOW_QUALITY.value());
        }
        if (anyFailed && !errorStates.contains(ErrorState.EXTRACTION_FAILED.value())) {
            errorStates.add(ErrorState.EXTRACTION_FAILED.value());
        }

        // A refusal on coverage stands: an unreadable photograph does not make an excluded claim payable.
        if (decision.decision() == CoverageDecision.NOT_COVERED) {
            return rebuild(decision, decision.route(), decision.needsHumanReview(), errorStates,
                    decision.explanation(), decision.confidence());
        }
        if (decision.route() != Route.AUTOMATIC) {
            return rebuild(decision, decision.route(), true, errorStates,
                    decision.explanation(), decision.confidence());
        }
        if (!errorStates.contains(ErrorState.NEEDS_HUMAN_REVIEW.value())) {
            errorStates.add(ErrorState.NEEDS_HUMAN_REVIEW.value());
        }
        String detail = results.stream()
                .filter(r -> r.status() == AgentResult.Status.LOW_QUALITY
                        || r.status() == AgentResult.Status.FAILED)
                .map(r -> r.agentName() + " (" + r.detail() + ")")
                .reduce((left, right) -> left + " ; " + right)
                .orElse("un agent");
        return rebuild(decision, Route.HUMAN_REVIEW, true, errorStates,
                decision.explanation() + " Revue humaine imposee : " + detail + ".",
                Math.min(decision.confidence(), 0.6));
    }

    /**
     * Last resort when citations still do not resolve: never ship an uncited decision.
     *
     * <p>The verdict is withdrawn rather than patched. The citations that do resolve are retained so
     * the reviewer can see what the pipeline had established before the decision was rejected.
     */
    private ClaimDecision forceHumanReview(ClaimDecision decision, CitationCheck check,
                                           EvidenceStore store) {
        List<String> errorStates = new ArrayList<>(decision.errorStates());
        if (!errorStates.contains(ErrorState.CITATION_INVALID.value())) {
            errorStates.add(ErrorState.CITATION_INVALID.value());
        }
        if (!errorStates.contains(ErrorState.NEEDS_HUMAN_REVIEW.value())) {
            errorStates.add(ErrorState.NEEDS_HUMAN_REVIEW.value());
        }
        List<String> resolvable = citationValidator.keepResolvable(
                decision.citations(), store, contractReasoner.contract());
        return new ClaimDecision(decision.claimId(), CoverageDecision.UNDETERMINED, Route.HUMAN_REVIEW,
                decision.fraudScore(), decision.fraudRisk(), decision.fraudSignals(), null,
                decision.deductibleAppliedEur(), resolvable,
                0.3, true,
                "Decision rejetee : citation(s) non resolue(s) " + check.unknown()
                        + ". Le dossier est transmis a un gestionnaire sans conclusion automatique.",
                errorStates, decision.clauseFindings(), null, decision.trace());
    }

    private ClaimDecision rebuild(ClaimDecision decision, Route route, boolean needsReview,
                                  List<String> errorStates, String explanation, double confidence) {
        return new ClaimDecision(decision.claimId(), decision.decision(), route,
                decision.fraudScore(), decision.fraudRisk(), decision.fraudSignals(),
                decision.eligibleAmountEur(), decision.deductibleAppliedEur(), decision.citations(),
                confidence, needsReview, explanation, errorStates, decision.clauseFindings(),
                decision.letterDraft(), decision.trace());
    }

    private ProcessedClaim rejectInvalidInput(ClaimSubmission submission, String claimId,
                                              IntakeReport intake, List<TraceStep> steps,
                                              long startedNanos) {
        long totalMs = elapsed(startedNanos);
        ClaimDecision decision = new ClaimDecision(claimId, CoverageDecision.UNDETERMINED,
                Route.HUMAN_REVIEW, 0.0, FraudRisk.UNKNOWN, List.of(), null, null, List.of(),
                0.0, true,
                "Dossier non recevable : " + String.join(" | ", intake.errors())
                        + " Aucune analyse n'a ete executee.",
                List.of(ErrorState.INVALID_INPUT.value(), ErrorState.NEEDS_HUMAN_REVIEW.value()),
                List.of(), null,
                new ProcessingTrace(claimId, steps, totalMs, false, imageAgent.analyzerName(),
                        0, 0, 0.0));
        metrics.recordClaim(decision, totalMs, 0.0);
        EvidenceStore empty = new EvidenceStore(claimId, "auto", List.of(),
                new FraudAssessment(0.0, List.of(), List.of(), FraudRisk.UNKNOWN, false,
                        "Dossier non recevable."),
                new ConsistencyReport(ConsistencyStatus.AMBIGUOUS,
                        List.of("Dossier non recevable : aucun audit execute.")));
        return new ProcessedClaim(claimId, submission, intake, empty, decision,
                new SchemaValidationResult(true, List.of()),
                new CitationCheck(true, List.of(), List.of(), 0));
    }

    private ProcessedClaim rejectInvalidStore(ClaimSubmission submission, String claimId,
                                              IntakeReport intake, EvidenceStore store,
                                              SchemaValidationResult schemaResult,
                                              List<TraceStep> steps, long startedNanos,
                                              int schemaViolations, int regenerations) {
        long totalMs = elapsed(startedNanos);
        ClaimDecision decision = new ClaimDecision(claimId, CoverageDecision.UNDETERMINED,
                Route.HUMAN_REVIEW, 0.0, FraudRisk.UNKNOWN, List.of(), null, null, List.of(),
                0.0, true,
                "EvidenceStore non conforme au contrat apres " + regenerations
                        + " regeneration(s) : " + schemaResult.summary()
                        + " Aucune decision n'est produite sur une base invalide.",
                List.of(ErrorState.EXTRACTION_FAILED.value(), ErrorState.NEEDS_HUMAN_REVIEW.value()),
                List.of(), null,
                new ProcessingTrace(claimId, steps, totalMs, false, imageAgent.analyzerName(),
                        schemaViolations, regenerations, 0.0));
        metrics.recordClaim(decision, totalMs, 0.0);
        return new ProcessedClaim(claimId, submission, intake, store, decision, schemaResult,
                new CitationCheck(true, List.of(), List.of(), 0));
    }

    /**
     * Cost model: one local run always, plus one remote vision call per image when a vision service
     * is configured, plus one letter call when an LLM is configured. Stated as an estimate, since
     * the real figure depends on the provider's pricing.
     */
    private double estimateCost(List<AgentResult> results) {
        double cost = properties.getCost().getLocalRunEur();
        long images = results.stream()
                .filter(r -> r.modality() == SourceType.IMAGE)
                .mapToLong(r -> r.evidences().size())
                .sum();
        if (!properties.getAi().getDamageAnalyzerUrl().isBlank()) {
            cost += images * properties.getCost().getVisionCallEur();
        }
        if (letterGenerator.llmEnabled()) {
            cost += properties.getCost().getLlmCallEur();
        }
        return Math.round(cost * 100000.0) / 100000.0;
    }

    private static long elapsed(long startNanos) {
        return (System.nanoTime() - startNanos) / 1_000_000;
    }
}
