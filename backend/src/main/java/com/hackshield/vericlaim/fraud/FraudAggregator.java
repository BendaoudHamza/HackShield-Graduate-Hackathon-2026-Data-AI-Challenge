package com.hackshield.vericlaim.fraud;

import com.hackshield.vericlaim.config.VeriClaimProperties;
import com.hackshield.vericlaim.domain.ConsistencyReport;
import com.hackshield.vericlaim.domain.FraudAssessment;
import com.hackshield.vericlaim.domain.FraudRisk;
import com.hackshield.vericlaim.domain.FraudSignalDetail;
import com.hackshield.vericlaim.facts.ClaimFacts;
import java.util.ArrayList;
import java.util.Comparator;
import java.util.List;
import org.springframework.stereotype.Component;

/**
 * Combines the fraud rules into one score.
 *
 * <p>Signals are combined with a noisy-OR rather than summed:
 * {@code score = 1 - (1 - base) * PRODUCT(1 - weight_i)}. Summing would let three weak signals
 * exceed one decisive one and would need an arbitrary clamp at 1.0; noisy-OR treats each signal as
 * independent evidence, stays inside [0,1] by construction, and keeps the marginal effect of the
 * fourth weak signal small. The base term is the portfolio prior, so a clean file scores the book's
 * base rate and never exactly zero: no fraud verdict is presented as a certainty.
 *
 * <p>Assessability is tracked separately from the score. A file missing a required piece yields
 * {@link FraudRisk#UNKNOWN} whatever the arithmetic says, because scoring an incomplete file would
 * convert an absence into a suspicion, which clause C-03 forbids.
 */
@Component
public class FraudAggregator {

    private final List<FraudRule> rules;
    private final VeriClaimProperties properties;

    public FraudAggregator(List<FraudRule> rules, VeriClaimProperties properties) {
        this.rules = rules;
        this.properties = properties;
    }

    public List<FraudRule> ruleBook() {
        return List.copyOf(rules);
    }

    public FraudAssessment assess(ClaimFacts facts, ConsistencyReport consistency) {
        List<FraudSignalDetail> fired = new ArrayList<>();
        for (FraudRule rule : rules) {
            rule.evaluate(facts, consistency).ifPresent(fired::add);
        }
        fired.sort(Comparator.comparingDouble(FraudSignalDetail::weight).reversed());

        double base = properties.getFraud().getBaseRate();
        double complement = 1.0 - base;
        for (FraudSignalDetail signal : fired) {
            complement *= (1.0 - clamp(signal.weight()));
        }
        double score = round(clamp(1.0 - complement));

        boolean assessable = isAssessable(facts);
        FraudRisk risk = assessable ? band(score) : FraudRisk.UNKNOWN;

        List<String> signalStrings = fired.isEmpty()
                ? List.of("Aucun signal de fraude declenche ; le score reflete le taux de base du portefeuille ("
                        + base + ").")
                : fired.stream().map(FraudSignalDetail::toSignalString).toList();

        String note = assessable
                ? null
                : "Risque non evaluable : " + String.join(", ", facts.missingRequiredEvidence())
                        + " (clause C-03). Une piece manquante n'est pas un indice de fraude.";

        return new FraudAssessment(score, signalStrings, fired, risk, assessable, note);
    }

    /**
     * A collision claim can only be scored once the damage and its cost are documented. A claim
     * whose guarantee is absent needs no fraud assessment at all: it is refused on coverage, so it
     * is reported as assessable with whatever signals fired, which in practice is the base rate.
     */
    private boolean isAssessable(ClaimFacts facts) {
        if (!Boolean.TRUE.equals(facts.guaranteePresent().value())) {
            return true;
        }
        if (!facts.isCollision()) {
            return true;
        }
        return facts.hasRequiredEvidenceForPayout();
    }

    private FraudRisk band(double score) {
        if (score >= properties.getFraud().getHighThreshold()) {
            return FraudRisk.HIGH;
        }
        if (score >= properties.getFraud().getMediumThreshold()) {
            return FraudRisk.MEDIUM;
        }
        return FraudRisk.LOW;
    }

    private static double clamp(double value) {
        return Math.max(0.0, Math.min(1.0, value));
    }

    private static double round(double value) {
        return Math.round(value * 1000.0) / 1000.0;
    }
}
