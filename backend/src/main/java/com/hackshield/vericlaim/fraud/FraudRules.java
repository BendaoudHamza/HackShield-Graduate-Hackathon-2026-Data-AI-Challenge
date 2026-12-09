package com.hackshield.vericlaim.fraud;

import com.hackshield.vericlaim.ai.DamageSeverity;
import com.hackshield.vericlaim.config.VeriClaimProperties;
import com.hackshield.vericlaim.domain.ConsistencyReport;
import com.hackshield.vericlaim.domain.FraudSignalDetail;
import com.hackshield.vericlaim.facts.ClaimFacts;
import java.util.List;
import java.util.Optional;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;

/**
 * The rule book.
 *
 * <p>Two design constraints run through all of it. First, no rule fires on the mere absence of a
 * document: clause C-03 states that missing evidence requires review and is not proof of fraud, so
 * absence is handled by routing, not by scoring. Second, the rules that express financial exposure
 * only fire when the guarantee is actually present, because there is nothing to defraud on a claim
 * that is excluded from cover.
 */
@Configuration
public class FraudRules {

    /**
     * A repair estimate dated before the incident cannot describe that incident's damage.
     *
     * <p>Like the other monetary rules, this one is gated on exposure. The anomaly is real either
     * way, and the consistency auditor records it regardless; but on a claim whose guarantee is
     * absent there is no payout to protect, and scoring it would inflate the fraud risk of files
     * that are simply being refused on cover.
     */
    @Bean
    public FraudRule estimatePredatesIncidentRule() {
        return new FraudRule() {
            @Override
            public String id() {
                return "ESTIMATE_PREDATES_INCIDENT";
            }

            @Override
            public double weight() {
                return 0.40;
            }

            @Override
            public String description() {
                return "Le devis de reparation est anterieur a la date du sinistre declaree.";
            }

            @Override
            public Optional<FraudSignalDetail> evaluate(ClaimFacts facts, ConsistencyReport consistency) {
                if (!exposureExists(facts)) {
                    return Optional.empty();
                }
                if (!facts.incidentDate().isPresent() || !facts.documentDate().isPresent()) {
                    return Optional.empty();
                }
                if (!facts.documentDate().value().isBefore(facts.incidentDate().value())) {
                    return Optional.empty();
                }
                long days = java.time.temporal.ChronoUnit.DAYS.between(
                        facts.documentDate().value(), facts.incidentDate().value());
                return Optional.of(new FraudSignalDetail(
                        id(), "Anteriorite du devis", weight(),
                        List.of(facts.documentDate().evidenceId(), facts.incidentDate().evidenceId()),
                        "Le devis est date du %s, soit %d jour(s) avant le sinistre declare du %s."
                                .formatted(facts.documentDate().value(), days,
                                        facts.incidentDate().value())));
            }
        };
    }

    /** The claimed amount materially exceeds the documented estimate. */
    @Bean
    public FraudRule amountMismatchRule(VeriClaimProperties properties) {
        return new FraudRule() {
            @Override
            public String id() {
                return "AMOUNT_MISMATCH";
            }

            @Override
            public double weight() {
                return 0.35;
            }

            @Override
            public String description() {
                return "Ecart materiel entre le montant declare et le devis documente.";
            }

            @Override
            public Optional<FraudSignalDetail> evaluate(ClaimFacts facts, ConsistencyReport consistency) {
                if (!exposureExists(facts)) {
                    return Optional.empty();
                }
                if (!facts.declaredAmountEur().isPresent() || !facts.documentedAmountEur().isPresent()) {
                    return Optional.empty();
                }
                int declared = facts.declaredAmountEur().value();
                int documented = facts.documentedAmountEur().value();
                if (documented <= 0) {
                    return Optional.empty();
                }
                double gap = (declared - documented) / (double) documented;
                if (gap <= properties.getFraud().getAmountMismatchTolerance()) {
                    return Optional.empty();
                }
                return Optional.of(new FraudSignalDetail(
                        id(), "Surestimation du prejudice", weight(),
                        List.of(facts.declaredAmountEur().evidenceId(),
                                facts.documentedAmountEur().evidenceId()),
                        "Montant declare %d EUR contre %d EUR au devis, soit +%.0f%%."
                                .formatted(declared, documented, gap * 100)));
            }
        };
    }

    /** The amount claimed is not explained by the damage visible on the images. */
    @Bean
    public FraudRule damageSeverityMismatchRule() {
        return new FraudRule() {
            @Override
            public String id() {
                return "DAMAGE_SEVERITY_MISMATCH";
            }

            @Override
            public double weight() {
                return 0.25;
            }

            @Override
            public String description() {
                return "Le montant reclame n'est pas explique par la severite observee sur les images.";
            }

            @Override
            public Optional<FraudSignalDetail> evaluate(ClaimFacts facts, ConsistencyReport consistency) {
                if (!exposureExists(facts) || !facts.hasRequiredEvidenceForPayout()) {
                    return Optional.empty();
                }
                if (!facts.maxSeverity().isPresent() || !facts.declaredAmountEur().isPresent()) {
                    return Optional.empty();
                }
                DamageSeverity severity = facts.maxSeverity().value();
                int declared = facts.declaredAmountEur().value();
                int ceiling = switch (severity) {
                    case NONE -> 0;
                    case MINOR -> 1500;
                    case MODERATE -> 4000;
                    case SEVERE, UNKNOWN -> Integer.MAX_VALUE;
                };
                if (declared <= ceiling) {
                    return Optional.empty();
                }
                return Optional.of(new FraudSignalDetail(
                        id(), "Dommage observe insuffisant", weight(),
                        List.of(facts.maxSeverity().evidenceId(),
                                facts.declaredAmountEur().evidenceId()),
                        "Severite observee '%s' alors que %d EUR sont reclames."
                                .formatted(severity.value(), declared)));
            }
        };
    }

    /** Incidents nobody witnessed are a recognised typology, and a weak signal on their own. */
    @Bean
    public FraudRule unwitnessedIncidentRule() {
        return new FraudRule() {
            @Override
            public String id() {
                return "UNWITNESSED_INCIDENT";
            }

            @Override
            public double weight() {
                return 0.20;
            }

            @Override
            public String description() {
                return "La declaration decrit un evenement non constate ou rapporte apres coup.";
            }

            @Override
            public Optional<FraudSignalDetail> evaluate(ClaimFacts facts, ConsistencyReport consistency) {
                if (facts.unwitnessedMarkers().isEmpty()) {
                    return Optional.empty();
                }
                return Optional.of(new FraudSignalDetail(
                        id(), "Evenement non constate", weight(),
                        List.of(facts.description().evidenceId()),
                        "La description contient les marqueurs : %s. Ce signal n'est pas une preuve."
                                .formatted(String.join(", ", facts.unwitnessedMarkers()))));
            }
        };
    }

    /** A claim very soon after the policy took effect. */
    @Bean
    public FraudRule recentPolicyRule(VeriClaimProperties properties) {
        return new FraudRule() {
            @Override
            public String id() {
                return "RECENT_POLICY";
            }

            @Override
            public double weight() {
                return 0.15;
            }

            @Override
            public String description() {
                return "Le sinistre survient peu apres la prise d'effet du contrat.";
            }

            @Override
            public Optional<FraudSignalDetail> evaluate(ClaimFacts facts, ConsistencyReport consistency) {
                if (!exposureExists(facts) || !facts.daysSinceEffective().isPresent()) {
                    return Optional.empty();
                }
                long days = facts.daysSinceEffective().value();
                if (days < 0 || days > properties.getFraud().getRecentPolicyDays()) {
                    return Optional.empty();
                }
                return Optional.of(new FraudSignalDetail(
                        id(), "Contrat recent", weight(),
                        List.of(facts.daysSinceEffective().evidenceId()),
                        "Sinistre survenu %d jour(s) apres la prise d'effet du contrat.".formatted(days)));
            }
        };
    }

    /** A collision claim with no analysable image at all leaves the damage unverifiable. */
    @Bean
    public FraudRule unverifiableDamageRule() {
        return new FraudRule() {
            @Override
            public String id() {
                return "UNVERIFIABLE_DAMAGE";
            }

            @Override
            public double weight() {
                return 0.10;
            }

            @Override
            public String description() {
                return "Dommage de collision non verifiable faute d'image exploitable.";
            }

            @Override
            public Optional<FraudSignalDetail> evaluate(ClaimFacts facts, ConsistencyReport consistency) {
                // Only meaningful where an image is expected: a mechanical failure needs none.
                if (!facts.isCollision() || !exposureExists(facts) || facts.hasImageEvidence()) {
                    return Optional.empty();
                }
                return Optional.of(new FraudSignalDetail(
                        id(), "Dommage non verifiable", weight(),
                        List.of("ev-form-attachment-inventory"),
                        "Aucune image exploitable pour corroborer un dommage de collision. "
                                + "Ce signal traduit une incertitude, pas une suspicion."));
            }
        };
    }

    /** Any material contradiction found by the auditor feeds the score once, with its own weight. */
    @Bean
    public FraudRule materialContradictionRule() {
        return new FraudRule() {
            @Override
            public String id() {
                return "MATERIAL_CONTRADICTION";
            }

            @Override
            public double weight() {
                return 0.30;
            }

            @Override
            public String description() {
                return "L'auditeur de coherence a releve au moins une contradiction materielle.";
            }

            @Override
            public Optional<FraudSignalDetail> evaluate(ClaimFacts facts, ConsistencyReport consistency) {
                if (!exposureExists(facts) || !consistency.isMaterialContradiction()) {
                    return Optional.empty();
                }
                return Optional.of(new FraudSignalDetail(
                        id(), "Contradiction materielle", weight(),
                        List.of(),
                        "Contradictions relevees : " + String.join(" ", consistency.issues())));
            }
        };
    }

    /**
     * Whether there is anything to defraud: a claim whose guarantee is absent from the contract
     * carries no payout risk, so exposure-driven signals stay silent and the file is simply refused.
     */
    private static boolean exposureExists(ClaimFacts facts) {
        return Boolean.TRUE.equals(facts.guaranteePresent().value());
    }
}
