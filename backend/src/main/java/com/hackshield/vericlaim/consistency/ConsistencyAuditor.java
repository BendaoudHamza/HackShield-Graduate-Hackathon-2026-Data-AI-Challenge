package com.hackshield.vericlaim.consistency;

import com.hackshield.vericlaim.ai.DamageSeverity;
import com.hackshield.vericlaim.config.VeriClaimProperties;
import com.hackshield.vericlaim.domain.ConsistencyReport;
import com.hackshield.vericlaim.domain.ConsistencyStatus;
import com.hackshield.vericlaim.facts.ClaimFacts;
import java.util.ArrayList;
import java.util.List;
import org.springframework.stereotype.Component;

/**
 * Confronts the declaration with the documents and the images.
 *
 * <p>The distinction it draws matters for the decision: an <em>inconsistent</em> file contains
 * statements that cannot all be true at once, while an <em>ambiguous</em> file is merely incomplete.
 * The first justifies a fraud review under clause C-04; the second justifies ordinary human review
 * under clause C-03, and explicitly not a fraud accusation.
 */
@Component
public class ConsistencyAuditor {

    private final VeriClaimProperties properties;

    public ConsistencyAuditor(VeriClaimProperties properties) {
        this.properties = properties;
    }

    public ConsistencyReport audit(ClaimFacts facts) {
        List<String> contradictions = new ArrayList<>();
        List<String> ambiguities = new ArrayList<>();

        // 1. Declared amount against the documented estimate.
        if (facts.declaredAmountEur().isPresent() && facts.documentedAmountEur().isPresent()) {
            int declared = facts.declaredAmountEur().value();
            int documented = facts.documentedAmountEur().value();
            if (documented > 0) {
                double gap = Math.abs(declared - documented) / (double) documented;
                if (gap > properties.getFraud().getAmountMismatchTolerance()) {
                    contradictions.add(
                            "Le montant declare (%d EUR) s'ecarte de %.0f%% du devis documente (%d EUR) [%s vs %s]."
                                    .formatted(declared, gap * 100, documented,
                                            facts.declaredAmountEur().evidenceId(),
                                            facts.documentedAmountEur().evidenceId()));
                }
            }
        }

        // 2. A repair estimate cannot predate the incident it repairs.
        if (facts.incidentDate().isPresent() && facts.documentDate().isPresent()) {
            if (facts.documentDate().value().isBefore(facts.incidentDate().value())) {
                contradictions.add(
                        "Le devis est date du %s, soit avant le sinistre declare du %s [%s vs %s]."
                                .formatted(facts.documentDate().value(), facts.incidentDate().value(),
                                        facts.documentDate().evidenceId(),
                                        facts.incidentDate().evidenceId()));
            }
        }

        // 3. The policy must be in force on the day of the incident.
        if (facts.policyActive().isPresent() && Boolean.FALSE.equals(facts.policyActive().value())) {
            contradictions.add("Le contrat n'etait pas en vigueur a la date du sinistre [%s]."
                    .formatted(facts.policyActive().evidenceId()));
        }

        // 4. Observed damage against the amount being claimed.
        //
        // A contradiction is only asserted on a file complete enough to support the assertion. When
        // a required piece is missing, the same observation is recorded as an ambiguity: the single
        // photograph on file may simply not show the damage the estimate would have described, and
        // treating that as a contradiction would manufacture a fraud signal out of an absence,
        // which clause C-03 forbids.
        if (facts.hasImageEvidence() && facts.maxSeverity().isPresent()
                && facts.declaredAmountEur().isPresent()) {
            DamageSeverity severity = facts.maxSeverity().value();
            int declared = facts.declaredAmountEur().value();
            boolean fileIsComplete = facts.hasRequiredEvidenceForPayout();
            String finding = null;
            if (severity == DamageSeverity.NONE && declared > 0) {
                finding = "Aucun dommage visible sur les images alors que %d EUR sont reclames [%s vs %s]."
                        .formatted(declared, facts.maxSeverity().evidenceId(),
                                facts.declaredAmountEur().evidenceId());
            } else if (declared > plausibleCeiling(severity)) {
                finding = "Le montant reclame (%d EUR) depasse ce qu'un dommage de severite '%s' explique [%s vs %s]."
                        .formatted(declared, severity.value(),
                                facts.maxSeverity().evidenceId(),
                                facts.declaredAmountEur().evidenceId());
            }
            if (finding != null) {
                if (fileIsComplete) {
                    contradictions.add(finding);
                } else {
                    ambiguities.add(finding
                            + " Observation non concluante : le dossier est incomplet (clause C-03).");
                }
            }
        }

        // 5. Repaired zone against the zone seen on the images.
        if (facts.documentZone().isPresent() && !facts.damagedZones().isEmpty()) {
            String documentZone = facts.documentZone().value().toLowerCase();
            boolean overlap = facts.damagedZones().stream()
                    .anyMatch(zone -> sharesZoneToken(documentZone, zone.toLowerCase()));
            if (!overlap) {
                ambiguities.add(
                        "La zone du devis ('%s') ne recoupe pas la zone endommagee sur les images (%s) [%s]."
                                .formatted(facts.documentZone().value(),
                                        String.join(", ", facts.damagedZones()),
                                        facts.documentZone().evidenceId()));
            }
        }

        // 6. Incompleteness: ambiguous, never a contradiction.
        if (facts.missingAttachmentCount() > 0) {
            ambiguities.add("%d piece(s) jointe(s) declaree(s) mais introuvable(s) : %s (clause C-03)."
                    .formatted(facts.missingAttachmentCount(),
                            String.join(", ", facts.missingAttachmentNames())));
        }
        List<String> missingRequired = facts.missingRequiredEvidence();
        if (facts.isCollision() && !missingRequired.isEmpty()) {
            ambiguities.add("Preuves requises absentes pour instruire une indemnisation : %s (clause C-03)."
                    .formatted(String.join(", ", missingRequired)));
        }
        if (!facts.policyFound()) {
            ambiguities.add("Le contrat rattache au dossier est introuvable au referentiel.");
        }
        if (!facts.incidentDate().isPresent()) {
            ambiguities.add("Date du sinistre indisponible : la periode de garantie reste non verifiee.");
        }

        List<String> issues = new ArrayList<>(contradictions);
        issues.addAll(ambiguities);

        ConsistencyStatus status;
        if (!contradictions.isEmpty()) {
            status = ConsistencyStatus.INCONSISTENT;
        } else if (!ambiguities.isEmpty()) {
            status = ConsistencyStatus.AMBIGUOUS;
        } else {
            status = ConsistencyStatus.CONSISTENT;
        }
        return new ConsistencyReport(status, issues);
    }

    /**
     * Upper bound, in EUR, that a damage of the given severity plausibly explains on this synthetic
     * book. These are coarse and tunable on purpose; they are stated in the report as an assumption
     * rather than presented as an actuarial model.
     */
    private int plausibleCeiling(DamageSeverity severity) {
        return switch (severity) {
            case NONE -> 0;
            case MINOR -> 1500;
            case MODERATE -> 4000;
            case SEVERE, UNKNOWN -> Integer.MAX_VALUE;
        };
    }

    /** Zone strings are free text, so overlap is judged on shared significant tokens. */
    private boolean sharesZoneToken(String left, String right) {
        for (String token : left.split("[^a-zA-Zà-ÿ]+")) {
            if (token.length() >= 5 && right.contains(token)) {
                return true;
            }
        }
        return false;
    }
}
