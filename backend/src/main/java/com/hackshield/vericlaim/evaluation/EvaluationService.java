package com.hackshield.vericlaim.evaluation;

import com.fasterxml.jackson.databind.ObjectMapper;
import com.hackshield.vericlaim.config.VeriClaimProperties;
import com.hackshield.vericlaim.domain.ClaimDecision;
import com.hackshield.vericlaim.domain.FraudRisk;
import com.hackshield.vericlaim.domain.Route;
import com.hackshield.vericlaim.metrics.MetricsService;
import com.hackshield.vericlaim.metrics.MetricsSnapshot;
import com.hackshield.vericlaim.orchestration.ClaimService;
import com.hackshield.vericlaim.orchestration.ProcessedClaim;
import com.hackshield.vericlaim.store.SyntheticCaseRepository;
import java.nio.file.Files;
import java.nio.file.Path;
import java.time.OffsetDateTime;
import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.stereotype.Service;

/**
 * Runs the four supplied cases and measures the result against the organisers' expected outcomes.
 *
 * <p>This is the experimental protocol in executable form: one run, every metric
 * RESULTS_EXPECTATIONS.md asks for, and the artefacts written to {@code results/} so the figures in
 * the report can be regenerated rather than transcribed.
 */
@Service
public class EvaluationService {

    private static final Logger log = LoggerFactory.getLogger(EvaluationService.class);

    private final ClaimService claimService;
    private final SyntheticCaseRepository syntheticCases;
    private final MetricsService metrics;
    private final VeriClaimProperties properties;
    private final ObjectMapper objectMapper;

    public EvaluationService(ClaimService claimService, SyntheticCaseRepository syntheticCases,
                             MetricsService metrics, VeriClaimProperties properties,
                             ObjectMapper objectMapper) {
        this.claimService = claimService;
        this.syntheticCases = syntheticCases;
        this.metrics = metrics;
        this.properties = properties;
        this.objectMapper = objectMapper;
    }

    /**
     * @param writeArtefacts whether to write results/ to disk; the test suite runs with this off
     *                       except for the one test that regenerates the committed artefacts
     */
    public EvaluationReport run(boolean writeArtefacts) {
        metrics.reset();
        List<ProcessedClaim> processed = claimService.runAllSyntheticCases();

        List<CaseOutcome> outcomes = new ArrayList<>();
        int decisionMatches = 0;
        int routeMatches = 0;
        int fraudMatches = 0;
        int fullyCorrect = 0;
        int requiredCitationsTotal = 0;
        int requiredCitationsFound = 0;
        int truePositives = 0;
        int falsePositives = 0;
        int trueNegatives = 0;
        int falseNegatives = 0;
        List<String> falsePositiveCases = new ArrayList<>();
        List<String> falseNegativeCases = new ArrayList<>();
        Map<String, Double> fraudScores = new LinkedHashMap<>();
        Map<String, Long> routeDistribution = new LinkedHashMap<>();
        Map<String, Long> decisionDistribution = new LinkedHashMap<>();

        for (ProcessedClaim claim : processed) {
            ClaimDecision decision = claim.decision();
            SyntheticCaseRepository.ExpectedResult expected =
                    syntheticCases.findExpected(claim.claimId()).orElse(null);

            String expectedDecision = expected == null ? null : expected.coverageDecision();
            String expectedRoute = expected == null ? null : expected.route();
            String expectedRisk = expected == null ? null : expected.fraudRisk();

            boolean decisionOk = expectedDecision != null
                    && expectedDecision.equalsIgnoreCase(decision.decision().value());
            boolean routeOk = expectedRoute != null
                    && expectedRoute.equalsIgnoreCase(decision.route().value());
            boolean riskOk = expectedRisk != null
                    && expectedRisk.equalsIgnoreCase(decision.fraudRisk().value());

            List<String> required = expected == null ? List.of() : expected.requiredCitations();
            List<String> missing = required.stream()
                    .filter(citation -> !decision.citations().contains(citation))
                    .toList();
            requiredCitationsTotal += required.size();
            requiredCitationsFound += required.size() - missing.size();

            if (decisionOk) {
                decisionMatches++;
            }
            if (routeOk) {
                routeMatches++;
            }
            if (riskOk) {
                fraudMatches++;
            }

            // Fraud confusion: positive means "should be escalated as a fraud risk".
            boolean expectedPositive = "high".equalsIgnoreCase(String.valueOf(expectedRisk));
            boolean predictedPositive = decision.route() == Route.FRAUD_REVIEW
                    || decision.fraudRisk() == FraudRisk.HIGH;
            if (expectedPositive && predictedPositive) {
                truePositives++;
            } else if (!expectedPositive && predictedPositive) {
                falsePositives++;
                falsePositiveCases.add(claim.claimId());
            } else if (expectedPositive) {
                falseNegatives++;
                falseNegativeCases.add(claim.claimId());
            } else {
                trueNegatives++;
            }

            fraudScores.put(claim.claimId(), decision.fraudScore());
            routeDistribution.merge(decision.route().value(), 1L, Long::sum);
            decisionDistribution.merge(decision.decision().value(), 1L, Long::sum);

            CaseOutcome outcome = new CaseOutcome(
                    claim.claimId(),
                    expectedDecision,
                    decision.decision().value(),
                    decisionOk,
                    expectedRoute,
                    decision.route().value(),
                    routeOk,
                    expectedRisk,
                    decision.fraudRisk().value(),
                    riskOk,
                    required,
                    decision.citations(),
                    missing,
                    missing.isEmpty(),
                    claim.citationCheck().unknown().isEmpty(),
                    decision.fraudScore(),
                    decision.fraudSignals(),
                    decision.eligibleAmountEur(),
                    decision.confidence(),
                    decision.errorStates(),
                    decision.trace() == null ? 0L : decision.trace().totalDurationMs(),
                    decision.trace() == null ? 0.0 : decision.trace().estimatedCostEur(),
                    claim.evidenceStore().evidences().size(),
                    claim.evidenceStore().consistency().status().value());
            if (outcome.fullyCorrect()) {
                fullyCorrect++;
            }
            outcomes.add(outcome);
        }

        int count = Math.max(1, processed.size());
        MetricsSnapshot snapshot = metrics.snapshot();
        ConfusionMatrix matrix = new ConfusionMatrix(truePositives, falsePositives,
                trueNegatives, falseNegatives);

        EvaluationReport report = new EvaluationReport(
                OffsetDateTime.now(),
                describeConfiguration(),
                processed.size(),
                rate(decisionMatches, count),
                rate(routeMatches, count),
                rate(fraudMatches, count),
                rate(fullyCorrect, count),
                requiredCitationsTotal == 0 ? 1.0 : rate(requiredCitationsFound, requiredCitationsTotal),
                snapshot.citationValidityRate(),
                snapshot.decisionsWithoutValidCitation(),
                snapshot.humanReviewRate(),
                snapshot.automaticRate(),
                routeDistribution,
                decisionDistribution,
                matrix,
                matrix.precision(),
                matrix.recall(),
                matrix.f1(),
                fraudScores,
                snapshot.avgLatencyMs(),
                snapshot.p95LatencyMs(),
                snapshot.estimatedCostPerClaimEur(),
                outcomes,
                falsePositiveCases,
                falseNegativeCases,
                snapshot);

        if (writeArtefacts) {
            writeArtefacts(report, processed);
        }
        log.info("Evaluation complete: decision accuracy {}, routing accuracy {}, human review rate {}",
                report.decisionAccuracy(), report.routeAccuracy(), report.humanReviewRate());
        return report;
    }

    private String describeConfiguration() {
        return ("fraud.base-rate=%s, fraud.medium=%s, fraud.high=%s, amount-tolerance=%s, "
                + "min-automatic-confidence=%s, damage-analyzer=%s, llm=%s")
                .formatted(
                        properties.getFraud().getBaseRate(),
                        properties.getFraud().getMediumThreshold(),
                        properties.getFraud().getHighThreshold(),
                        properties.getFraud().getAmountMismatchTolerance(),
                        properties.getDecision().getMinAutomaticConfidence(),
                        properties.getAi().getDamageAnalyzerUrl().isBlank()
                                ? "svg-geometry (local)" : properties.getAi().getDamageAnalyzerUrl(),
                        properties.getAi().getLlmUrl().isBlank() ? "disabled" : "enabled");
    }

    /** Writes the artefacts RESULTS_EXPECTATIONS.md asks each team to publish. */
    private void writeArtefacts(EvaluationReport report, List<ProcessedClaim> processed) {
        try {
            Path root = Path.of(properties.getData().getResultsDir()).toAbsolutePath();
            Path decisions = root.resolve("decisions");
            Path stores = root.resolve("evidence-stores");
            Path letters = root.resolve("letters");
            Files.createDirectories(decisions);
            Files.createDirectories(stores);
            Files.createDirectories(letters);

            objectMapper.writerWithDefaultPrettyPrinter()
                    .writeValue(root.resolve("evaluation-report.json").toFile(), report);

            for (ProcessedClaim claim : processed) {
                objectMapper.writerWithDefaultPrettyPrinter()
                        .writeValue(decisions.resolve(claim.claimId() + ".json").toFile(),
                                claim.decision());
                objectMapper.writerWithDefaultPrettyPrinter()
                        .writeValue(stores.resolve(claim.claimId() + ".json").toFile(),
                                claim.evidenceStore());
                if (claim.decision().letterDraft() != null) {
                    Files.writeString(letters.resolve(claim.claimId() + ".txt"),
                            claim.decision().letterDraft());
                }
            }

            // results/example-decision.json is the file the evaluators look for by name.
            processed.stream()
                    .filter(claim -> "CLM-SYN-001".equals(claim.claimId()))
                    .findFirst()
                    .or(() -> processed.stream().findFirst())
                    .ifPresent(claim -> {
                        try {
                            objectMapper.writerWithDefaultPrettyPrinter()
                                    .writeValue(root.resolve("example-decision.json").toFile(),
                                            claim.decision());
                        } catch (Exception e) {
                            log.error("Could not write example-decision.json: {}", e.toString());
                        }
                    });

            log.info("Evaluation artefacts written to {}", root);
        } catch (Exception e) {
            log.error("Could not write the evaluation artefacts: {}", e.toString());
        }
    }

    private static double rate(int numerator, int denominator) {
        return denominator == 0 ? 0.0 : Math.round((double) numerator / denominator * 1000.0) / 1000.0;
    }
}
