package com.hackshield.vericlaim;

import static org.assertj.core.api.Assertions.assertThat;

import com.hackshield.vericlaim.domain.Attachment;
import com.hackshield.vericlaim.domain.ClaimSubmission;
import com.hackshield.vericlaim.domain.Incident;
import com.hackshield.vericlaim.orchestration.ClaimService;
import com.hackshield.vericlaim.orchestration.ProcessedClaim;
import java.time.LocalDate;
import java.util.List;
import org.junit.jupiter.api.DisplayName;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.context.SpringBootTest;

/**
 * Degradation behaviour: the perturbations the brief requires the prototype to survive.
 *
 * <p>The property under test throughout is that a damaged input never yields a confident automatic
 * verdict, and never yields an unexplained one. Each case asserts both the routing and the error
 * state, because a file that silently goes to review without saying why is as unusable to an
 * operator as a wrong answer.
 */
@SpringBootTest
class PerturbationTest {

    @Autowired
    private ClaimService claimService;

    @Test
    @DisplayName("A missing attachment is reported and routed, never silently ignored")
    void missingAttachmentIsVisible() {
        ClaimSubmission submission = new ClaimSubmission(
                "CLM-PERT-MISSING", "auto", "POL-SYN-AUTO-001", null,
                new Incident(LocalDate.of(2026, 11, 17), "collision", "Choc lateral.", null, 1850),
                1850,
                List.of(new Attachment("image", "../sample-claim/does-not-exist.svg"),
                        new Attachment("pdf", "../sample-claim/repair-estimate.txt")),
                "policyholder", null);

        ProcessedClaim processed = claimService.submit(submission);

        assertThat(processed.intake().accepted()).isTrue();
        assertThat(processed.intake().hasMissingFiles()).isTrue();
        assertThat(processed.intake().warnings())
                .anySatisfy(warning -> assertThat(warning).contains("does-not-exist.svg"));

        // The inventory evidence makes the gap visible to the arbiter, which has no other way to know.
        assertThat(processed.evidenceStore().byId("ev-form-attachment-inventory")).isPresent();
        assertThat(processed.decision().route().isHuman()).isTrue();
        assertThat(processed.decision().needsHumanReview()).isTrue();
        assertThat(processed.decision().errorStates()).contains("needs_human_review");
        assertThat(processed.decision().explanation()).isNotBlank();
    }

    @Test
    @DisplayName("A structurally invalid claim is rejected as invalid_input with no analysis run")
    void invalidInputIsRejectedUpFront() {
        ClaimSubmission submission = new ClaimSubmission(
                "CLM-PERT-INVALID", "auto", null, null,
                new Incident(null, null, null, null, null),
                null, List.of(), "policyholder", null);

        ProcessedClaim processed = claimService.submit(submission);

        assertThat(processed.intake().accepted()).isFalse();
        assertThat(processed.decision().errorStates()).contains("invalid_input", "needs_human_review");
        assertThat(processed.decision().decision().value()).isEqualTo("undetermined");
        assertThat(processed.decision().route().value()).isEqualTo("human_review");
        assertThat(processed.decision().confidence()).isZero();
        // Nothing was extracted, because nothing should have been attempted.
        assertThat(processed.evidenceStore().evidences()).isEmpty();
        assertThat(processed.decision().citations()).isEmpty();
    }

    @Test
    @DisplayName("An unsupported file type is flagged and the claim still proceeds on what remains")
    void unsupportedFileTypeDegradesGracefully() {
        ClaimSubmission submission = new ClaimSubmission(
                "CLM-PERT-UNSUPPORTED", "auto", "POL-SYN-AUTO-001", null,
                new Incident(LocalDate.of(2026, 11, 17), "collision", "Choc lateral.", null, 1850),
                1850,
                List.of(new Attachment("video", "../sample-claim/dashcam.mov"),
                        new Attachment("image", "../sample-claim/damage-left-side.svg"),
                        new Attachment("pdf", "../sample-claim/repair-estimate.txt")),
                "policyholder", null);

        ProcessedClaim processed = claimService.submit(submission);

        assertThat(processed.intake().unsupportedAttachments()).hasSize(1);
        assertThat(processed.intake().warnings())
                .anySatisfy(warning -> assertThat(warning).contains("dashcam.mov"));
        // The supported pieces were still analysed rather than the whole file being thrown out.
        assertThat(processed.evidenceStore().hasModality(com.hackshield.vericlaim.domain.SourceType.IMAGE))
                .isTrue();
        assertThat(processed.evidenceStore().hasModality(com.hackshield.vericlaim.domain.SourceType.PDF))
                .isTrue();
        assertThat(processed.decision().decision().value()).isEqualTo("covered");
    }

    @Test
    @DisplayName("An unreadable image yields low_quality and forces human review, not an assumption of no damage")
    void unanalysableImageForcesReview() throws Exception {
        // An empty .svg is syntactically an image but carries no vehicle to measure.
        java.nio.file.Path broken = java.nio.file.Path.of("../data/sample-claim/perturbation-broken.svg")
                .toAbsolutePath().normalize();
        java.nio.file.Files.writeString(broken, "<svg xmlns=\"http://www.w3.org/2000/svg\"></svg>");
        try {
            ClaimSubmission submission = new ClaimSubmission(
                    "CLM-PERT-LOWQ", "auto", "POL-SYN-AUTO-001", null,
                    new Incident(LocalDate.of(2026, 11, 17), "collision", "Choc lateral.", null, 1850),
                    1850,
                    List.of(new Attachment("image", "../sample-claim/perturbation-broken.svg"),
                            new Attachment("pdf", "../sample-claim/repair-estimate.txt")),
                    "policyholder", null);

            ProcessedClaim processed = claimService.submit(submission);

            assertThat(processed.decision().errorStates()).contains("low_quality");
            assertThat(processed.decision().route().isHuman()).isTrue();
            assertThat(processed.decision().needsHumanReview()).isTrue();
            // Crucially, an unreadable photograph must not read as "no damage visible".
            assertThat(processed.evidenceStore().byModality(
                    com.hackshield.vericlaim.domain.SourceType.IMAGE)).isEmpty();
        } finally {
            java.nio.file.Files.deleteIfExists(broken);
        }
    }

    @Test
    @DisplayName("An unknown policy leaves the claim undetermined instead of guessing cover")
    void unknownPolicyIsNotGuessed() {
        ClaimSubmission submission = new ClaimSubmission(
                "CLM-PERT-NOPOLICY", "auto", "POL-DOES-NOT-EXIST", null,
                new Incident(LocalDate.of(2026, 11, 17), "collision", "Choc lateral.", null, 1850),
                1850,
                List.of(new Attachment("image", "../sample-claim/damage-left-side.svg"),
                        new Attachment("pdf", "../sample-claim/repair-estimate.txt")),
                "policyholder", null);

        ProcessedClaim processed = claimService.submit(submission);

        assertThat(processed.evidenceStore().byId("ev-policy-not-found")).isPresent();
        assertThat(processed.decision().decision().value()).isEqualTo("undetermined");
        assertThat(processed.decision().route().value()).isEqualTo("human_review");
        assertThat(processed.decision().eligibleAmountEur()).isNull();
    }

    @Test
    @DisplayName("An out-of-period incident is refused on the policy period, with a citation")
    void outOfPeriodIncidentIsRefused() {
        ClaimSubmission submission = new ClaimSubmission(
                "CLM-PERT-PERIOD", "auto", "POL-SYN-AUTO-003", null,
                // POL-SYN-AUTO-003 only takes effect on 2026-06-01.
                new Incident(LocalDate.of(2026, 3, 1), "collision", "Choc lateral.", null, 1850),
                1850,
                List.of(new Attachment("image", "../sample-claim/damage-left-side.svg"),
                        new Attachment("pdf", "../sample-claim/repair-estimate.txt")),
                "policyholder", null);

        ProcessedClaim processed = claimService.submit(submission);

        assertThat(processed.decision().decision().value()).isEqualTo("not_covered");
        assertThat(processed.decision().citations()).isNotEmpty();
        assertThat(processed.decision().explanation()).containsIgnoringCase("vigueur");
    }
}
