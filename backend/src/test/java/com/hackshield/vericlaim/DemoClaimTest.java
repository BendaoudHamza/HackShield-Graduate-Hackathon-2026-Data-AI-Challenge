package com.hackshield.vericlaim;

import static org.assertj.core.api.Assertions.assertThat;

import com.hackshield.vericlaim.domain.SourceType;
import com.hackshield.vericlaim.orchestration.ClaimService;
import com.hackshield.vericlaim.orchestration.ProcessedClaim;
import org.junit.jupiter.api.DisplayName;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.context.SpringBootTest;

/**
 * The demonstration file in data/sample-claim, which exercises two things the synthetic cases do not:
 * three images in one claim, and a claim file that omits {@code incident.type} and references a
 * contract absent from the policy book.
 *
 * <p>data/sample-claim/expected-evidence-store.json describes what the organisers expect this file
 * to yield, and this test holds the pipeline to it: one damaged panel, two intact views, a
 * documented amount, a consistent file and a low fraud score.
 */
@SpringBootTest
class DemoClaimTest {

    @Autowired
    private ClaimService claimService;

    @Test
    @DisplayName("The demo claim is processed despite an absent incident type and an off-book policy")
    void processesTheDemonstrationClaim() {
        ProcessedClaim processed = claimService.runSampleClaim();

        assertThat(processed.claimId()).isEqualTo("CLM-DEMO-001");
        assertThat(processed.intake().accepted()).isTrue();

        // The type is absent from the file and is inferred from "Choc lateral gauche ...".
        assertThat(processed.evidenceStore().byId("ev-form-incident-type")).isPresent();
        assertThat(processed.evidenceStore().byId("ev-form-incident-type").orElseThrow()
                .attribute("inferred", Boolean.class)).isTrue();
        assertThat(processed.evidenceStore().byId("ev-form-incident-type").orElseThrow()
                .stringAttribute("incident_type")).isEqualTo("collision");

        // All three images were analysed: one damaged panel and two intact views.
        assertThat(processed.evidenceStore().byModality(SourceType.IMAGE)).hasSize(3);
        assertThat(processed.evidenceStore().byModality(SourceType.IMAGE))
                .filteredOn(e -> Boolean.TRUE.equals(e.attribute("shows_damage", Boolean.class)))
                .hasSize(1);
        assertThat(processed.evidenceStore().byId("ev-image-left-side-damage")).isPresent();
        assertThat(processed.evidenceStore().byId("ev-image-front-bumper-clear")).isPresent();
        assertThat(processed.evidenceStore().byId("ev-image-rear-view-clear")).isPresent();

        // The repair estimate was read.
        assertThat(processed.evidenceStore().byId("ev-pdf-estimate-amount")).isPresent();
        assertThat(processed.evidenceStore().byId("ev-pdf-estimate-amount").orElseThrow()
                .numericAttribute("amount_eur")).isEqualTo(1850.0);

        // Expected outcome: a consistent, low-risk, covered file, 1850 less the 300 deductible.
        assertThat(processed.evidenceStore().consistency().status().value()).isEqualTo("consistent");
        assertThat(processed.decision().fraudRisk().value()).isEqualTo("low");
        assertThat(processed.decision().decision().value()).isEqualTo("covered");
        assertThat(processed.decision().eligibleAmountEur()).isEqualTo(1550);
        assertThat(processed.decision().citations()).contains("C-01", "C-05");

        // Confidence is reduced because the incident type was inferred rather than declared.
        assertThat(processed.decision().confidence()).isLessThan(0.96);
    }
}
