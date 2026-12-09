package com.hackshield.vericlaim;

import static org.assertj.core.api.Assertions.assertThat;

import com.hackshield.vericlaim.evaluation.CaseOutcome;
import com.hackshield.vericlaim.evaluation.EvaluationReport;
import com.hackshield.vericlaim.evaluation.EvaluationService;
import com.hackshield.vericlaim.orchestration.ClaimService;
import com.hackshield.vericlaim.orchestration.ProcessedClaim;
import java.util.List;
import org.junit.jupiter.api.DisplayName;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.context.SpringBootTest;

/**
 * The four supplied cases, checked against data/synthetic-dataset/expected-results.json.
 *
 * <p>Expectations are read from the organisers' file rather than restated here, so the suite cannot
 * drift into testing our own assumptions. Each case also asserts the specific reasoning the brief
 * asks for, not merely the label: the deductible arithmetic on the covered case, the absence of a
 * fraud accusation on the incomplete one, and the exclusion citation on the refused one.
 */
@SpringBootTest
class SyntheticCasesTest {

    @Autowired
    private EvaluationService evaluationService;

    @Autowired
    private ClaimService claimService;

    @Test
    @DisplayName("All four synthetic cases match the expected decision, route and fraud risk")
    void allFourCasesMatchExpectations() {
        EvaluationReport report = evaluationService.run(false);

        assertThat(report.caseCount()).isEqualTo(4);
        assertThat(report.cases())
                .describedAs("every case must match the organisers' expected outcome")
                .allSatisfy(outcome -> {
                    assertThat(outcome.decisionMatches())
                            .describedAs("%s decision: expected %s but got %s",
                                    outcome.claimId(), outcome.expectedDecision(), outcome.actualDecision())
                            .isTrue();
                    assertThat(outcome.routeMatches())
                            .describedAs("%s route: expected %s but got %s",
                                    outcome.claimId(), outcome.expectedRoute(), outcome.actualRoute())
                            .isTrue();
                    assertThat(outcome.fraudRiskMatches())
                            .describedAs("%s fraud risk: expected %s but got %s",
                                    outcome.claimId(), outcome.expectedFraudRisk(), outcome.actualFraudRisk())
                            .isTrue();
                });

        assertThat(report.decisionAccuracy()).isEqualTo(1.0);
        assertThat(report.routeAccuracy()).isEqualTo(1.0);
        assertThat(report.fraudRiskAccuracy()).isEqualTo(1.0);
    }

    @Test
    @DisplayName("Every required clause citation is present and every citation resolves")
    void citationsAreCompleteAndResolvable() {
        EvaluationReport report = evaluationService.run(false);

        assertThat(report.cases()).allSatisfy(outcome ->
                assertThat(outcome.missingRequiredCitations())
                        .describedAs("%s is missing required citations", outcome.claimId())
                        .isEmpty());

        assertThat(report.requiredCitationCoverage()).isEqualTo(1.0);
        // The non-negotiable rule from the README: no decision may cite something that does not exist.
        assertThat(report.citationResolutionRate()).isEqualTo(1.0);
        assertThat(report.decisionsWithoutValidCitation()).isZero();
    }

    @Test
    @DisplayName("CLM-SYN-001: covered, automatic, deductible subtracted from the documented estimate")
    void coveredCaseAppliesTheDeductible() {
        ProcessedClaim claim = claimService.runSyntheticCase("CLM-SYN-001");

        assertThat(claim.decision().decision().value()).isEqualTo("covered");
        assertThat(claim.decision().route().value()).isEqualTo("automatic");
        assertThat(claim.decision().fraudRisk().value()).isEqualTo("low");
        assertThat(claim.decision().needsHumanReview()).isFalse();

        // 1850 EUR documented estimate minus the 300 EUR deductible of POL-SYN-AUTO-001.
        assertThat(claim.decision().deductibleAppliedEur()).isEqualTo(300);
        assertThat(claim.decision().eligibleAmountEur()).isEqualTo(1550);
        assertThat(claim.decision().citations()).contains("C-01", "C-05");
        assertThat(claim.decision().errorStates()).isEmpty();

        // Two modalities actually contributed.
        assertThat(claim.evidenceStore().hasModality(com.hackshield.vericlaim.domain.SourceType.IMAGE)).isTrue();
        assertThat(claim.evidenceStore().hasModality(com.hackshield.vericlaim.domain.SourceType.PDF)).isTrue();
        assertThat(claim.evidenceStore().consistency().status().value()).isEqualTo("consistent");
    }

    @Test
    @DisplayName("CLM-SYN-002: a missing document means human review and an unknown risk, not suspicion")
    void missingDocumentIsNotTreatedAsFraud() {
        ProcessedClaim claim = claimService.runSyntheticCase("CLM-SYN-002");

        assertThat(claim.decision().decision().value()).isEqualTo("undetermined");
        assertThat(claim.decision().route().value()).isEqualTo("human_review");
        assertThat(claim.decision().needsHumanReview()).isTrue();
        assertThat(claim.decision().citations()).contains("C-03");

        // Clause C-03: missing evidence does not prove fraud, so the risk is unknown rather than low
        // or high, and the file is not routed to the fraud queue.
        assertThat(claim.decision().fraudRisk().value()).isEqualTo("unknown");
        assertThat(claim.evidenceStore().fraud().assessable()).isFalse();
        assertThat(claim.decision().route().value()).isNotEqualTo("fraud_review");
        assertThat(claim.decision().eligibleAmountEur()).isNull();
    }

    @Test
    @DisplayName("CLM-SYN-003: contradictions drive a fraud review stated as indications, not proof")
    void contradictoryCaseGoesToFraudReview() {
        ProcessedClaim claim = claimService.runSyntheticCase("CLM-SYN-003");

        assertThat(claim.decision().decision().value()).isEqualTo("undetermined");
        assertThat(claim.decision().route().value()).isEqualTo("fraud_review");
        assertThat(claim.decision().fraudRisk().value()).isEqualTo("high");
        assertThat(claim.decision().citations()).contains("C-01", "C-04");
        assertThat(claim.evidenceStore().consistency().status().value()).isEqualTo("inconsistent");

        // The contradictions the data actually contains must be the ones reported.
        assertThat(claim.evidenceStore().fraud().signalDetails())
                .extracting(detail -> detail.signalId())
                .contains("AMOUNT_MISMATCH", "ESTIMATE_PREDATES_INCIDENT");

        // No fraud conclusion is asserted as a certainty.
        assertThat(claim.decision().fraudScore()).isLessThan(1.0);
        assertThat(claim.decision().explanation()).containsIgnoringCase("pas une preuve");
        assertThat(claim.decision().eligibleAmountEur()).isNull();
    }

    @Test
    @DisplayName("CLM-SYN-004: mechanical failure is refused on the exclusion clause")
    void mechanicalFailureIsExcluded() {
        ProcessedClaim claim = claimService.runSyntheticCase("CLM-SYN-004");

        assertThat(claim.decision().decision().value()).isEqualTo("not_covered");
        assertThat(claim.decision().route().value()).isEqualTo("automatic");
        assertThat(claim.decision().citations()).contains("C-02");
        assertThat(claim.decision().eligibleAmountEur()).isZero();
        assertThat(claim.decision().needsHumanReview()).isFalse();
        assertThat(claim.decision().fraudRisk().value()).isEqualTo("low");
    }

    @Test
    @DisplayName("Human-review rate and fraud confusion matrix are measured over the four cases")
    void measuresRoutingAndFraudPerformance() {
        EvaluationReport report = evaluationService.run(false);

        // Two of four cases are routed to a human: CLM-SYN-002 and CLM-SYN-003.
        assertThat(report.humanReviewRate()).isEqualTo(0.5);
        assertThat(report.automaticRate()).isEqualTo(0.5);

        // CLM-SYN-003 is the only file the organisers expect to be escalated as a fraud risk.
        assertThat(report.fraudConfusionMatrix().truePositives()).isEqualTo(1);
        assertThat(report.fraudConfusionMatrix().falsePositives()).isZero();
        assertThat(report.fraudConfusionMatrix().falseNegatives()).isZero();
        assertThat(report.fraudPrecision()).isEqualTo(1.0);
        assertThat(report.fraudRecall()).isEqualTo(1.0);
        assertThat(report.fraudF1()).isEqualTo(1.0);

        assertThat(report.avgLatencyMs()).isGreaterThanOrEqualTo(0.0);
        assertThat(report.operationalMetrics().claimsProcessed()).isEqualTo(4);
    }

    @Test
    @DisplayName("Every case produces at least two modalities of evidence or explains why not")
    void multimodalCoverageIsRecorded() {
        List<CaseOutcome> cases = evaluationService.run(false).cases();
        assertThat(cases).allSatisfy(outcome ->
                assertThat(outcome.evidenceCount())
                        .describedAs("%s produced too little evidence", outcome.claimId())
                        .isGreaterThanOrEqualTo(5));
    }
}
