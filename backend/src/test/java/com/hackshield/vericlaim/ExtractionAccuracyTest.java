package com.hackshield.vericlaim;

import static org.assertj.core.api.Assertions.assertThat;

import com.hackshield.vericlaim.domain.Evidence;
import com.hackshield.vericlaim.domain.EvidenceStore;
import com.hackshield.vericlaim.orchestration.ClaimService;
import com.hackshield.vericlaim.store.PolicyRepository;
import com.hackshield.vericlaim.store.SyntheticCaseRepository;
import java.util.ArrayList;
import java.util.List;
import org.junit.jupiter.api.DisplayName;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.context.SpringBootTest;

/**
 * Field-level extraction accuracy, measured rather than asserted in prose.
 *
 * <p>RESULTS_EXPECTATIONS.md asks for the exact match of extracted fields. This test compares every
 * field the pipeline extracted against its value in the source data, and reports the figure quoted
 * in the report so that number cannot drift away from the code.
 */
@SpringBootTest
class ExtractionAccuracyTest {

    /** Ground truth transcribed from data/sample-claim/repair-estimate.txt. */
    private static final int ESTIMATE_AMOUNT = 1850;
    private static final String ESTIMATE_DATE = "2026-11-18";
    private static final String ESTIMATE_REFERENCE = "DEV-001";
    private static final String ESTIMATE_ZONE = "aile avant gauche et portiere avant gauche";

    @Autowired
    private ClaimService claimService;

    @Autowired
    private SyntheticCaseRepository syntheticCases;

    @Autowired
    private PolicyRepository policyRepository;

    private record FieldCheck(String claimId, String field, Object extracted, Object expected) {

        boolean matches() {
            return extracted != null
                    && String.valueOf(extracted).trim().equalsIgnoreCase(String.valueOf(expected).trim());
        }
    }

    @Test
    @DisplayName("Every extracted field matches its value in the source data")
    void extractionIsExact() {
        List<FieldCheck> checks = new ArrayList<>();

        for (var submission : syntheticCases.claims()) {
            EvidenceStore store = claimService.runSyntheticCase(submission.claimId()).evidenceStore();
            String claimId = submission.claimId();

            checks.add(check(claimId, "incident_date", store,
                    "ev-form-incident-date", "incident_date", submission.incident().date()));
            checks.add(check(claimId, "incident_type", store,
                    "ev-form-incident-type", "incident_type", submission.incident().type()));
            checks.add(check(claimId, "declared_amount_eur", store,
                    "ev-form-declared-amount", "amount_eur", submission.declaredAmountEur()));

            var policy = policyRepository.findById(submission.effectivePolicyId()).orElseThrow();
            checks.add(check(claimId, "deductible_eur", store,
                    "ev-policy-deductible", "deductible_eur", policy.deductibleEur()));

            boolean hasEstimate = submission.attachments().stream()
                    .anyMatch(a -> a.fileName().contains("repair-estimate"));
            if (hasEstimate) {
                checks.add(check(claimId, "estimate_amount_eur", store,
                        "ev-pdf-estimate-amount", "amount_eur", ESTIMATE_AMOUNT));
                checks.add(check(claimId, "estimate_date", store,
                        "ev-pdf-estimate-date", "document_date", ESTIMATE_DATE));
                checks.add(check(claimId, "estimate_reference", store,
                        "ev-pdf-estimate-reference", "reference", ESTIMATE_REFERENCE));
                checks.add(check(claimId, "estimate_zone", store,
                        "ev-pdf-estimate-zone", "zone", ESTIMATE_ZONE));
            }
        }

        List<FieldCheck> mismatches = checks.stream().filter(c -> !c.matches()).toList();
        long matched = checks.size() - mismatches.size();
        System.out.printf("Field-level extraction exact match: %d/%d (%.1f%%)%n",
                matched, checks.size(), 100.0 * matched / checks.size());
        mismatches.forEach(m -> System.out.printf("  MISMATCH %s %s: extracted=%s expected=%s%n",
                m.claimId(), m.field(), m.extracted(), m.expected()));

        // The figure quoted in REPORT.md section 8.
        assertThat(checks).hasSize(28);
        assertThat(mismatches).isEmpty();
    }

    private static FieldCheck check(String claimId, String field, EvidenceStore store,
                                    String evidenceId, String attribute, Object expected) {
        Object extracted = store.byId(evidenceId)
                .map(Evidence::attributes)
                .map(attributes -> attributes.get(attribute))
                .orElse(null);
        return new FieldCheck(claimId, field, extracted, expected);
    }
}
