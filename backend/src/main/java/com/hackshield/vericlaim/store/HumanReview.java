package com.hackshield.vericlaim.store;

import com.hackshield.vericlaim.domain.CoverageDecision;
import java.time.OffsetDateTime;

/**
 * A reviewer's verdict on a routed claim. Recorded next to the machine decision rather than
 * replacing it, so the two can be compared and the disagreement rate measured.
 */
public record HumanReview(
        String claimId,
        CoverageDecision humanDecision,
        Integer approvedAmountEur,
        String reviewer,
        String rationale,
        OffsetDateTime reviewedAt,
        CoverageDecision machineDecision,
        boolean agreesWithMachine) {
}
