package com.hackshield.vericlaim.fraud;

import com.hackshield.vericlaim.domain.ConsistencyReport;
import com.hackshield.vericlaim.domain.FraudSignalDetail;
import com.hackshield.vericlaim.facts.ClaimFacts;
import java.util.Optional;

/**
 * One named, independently testable fraud indicator.
 *
 * <p>Rules return an {@link Optional}: firing is a decision the rule owns, and a rule that does not
 * fire contributes nothing. Each rule carries its own weight so the report can list exactly what
 * raised a score and by how much.
 */
public interface FraudRule {

    String id();

    /** Weight in [0,1]: the probability this indicator alone would assign to the file. */
    double weight();

    /** Short description used in documentation and in the review portal. */
    String description();

    Optional<FraudSignalDetail> evaluate(ClaimFacts facts, ConsistencyReport consistency);
}
