package com.hackshield.vericlaim.facts;

import com.hackshield.vericlaim.ai.DamageSeverity;
import java.time.LocalDate;
import java.util.List;
import java.util.Optional;

/**
 * Flat projection of the EvidenceStore, with the identifier of the evidence each value came from.
 *
 * <p>This type is the reason the downstream components cannot cheat: they receive facts that each
 * carry their own {@code evidence_id}, so a conclusion can always name its source, and no component
 * after the agents ever holds a file path.
 */
public record ClaimFacts(
        String claimId,
        Fact<LocalDate> incidentDate,
        Fact<String> incidentType,
        Fact<String> requiredGuarantee,
        Fact<String> description,
        List<String> unwitnessedMarkers,
        Fact<Integer> declaredAmountEur,
        Fact<Integer> documentedAmountEur,
        Fact<LocalDate> documentDate,
        Fact<String> documentZone,
        Fact<Boolean> guaranteePresent,
        Fact<Boolean> policyActive,
        Fact<Integer> deductibleEur,
        Fact<Long> daysSinceEffective,
        boolean policyFound,
        boolean hasImageEvidence,
        boolean hasDocumentEvidence,
        Fact<DamageSeverity> maxSeverity,
        List<String> damagedZones,
        boolean anyImageShowsDamage,
        int declaredAttachmentCount,
        int readableAttachmentCount,
        int missingAttachmentCount,
        List<String> missingAttachmentNames) {

    /** A value plus the evidence it is sourced from. */
    public record Fact<T>(T value, String evidenceId) {

        public static <T> Fact<T> absent() {
            return new Fact<>(null, null);
        }

        public boolean isPresent() {
            return value != null;
        }

        public Optional<T> optional() {
            return Optional.ofNullable(value);
        }

        public T orElse(T fallback) {
            return value == null ? fallback : value;
        }
    }

    public ClaimFacts {
        unwitnessedMarkers = unwitnessedMarkers == null ? List.of() : List.copyOf(unwitnessedMarkers);
        damagedZones = damagedZones == null ? List.of() : List.copyOf(damagedZones);
        missingAttachmentNames = missingAttachmentNames == null
                ? List.of() : List.copyOf(missingAttachmentNames);
    }

    public boolean isCollision() {
        return "collision_damage".equals(requiredGuarantee.value());
    }

    public boolean isMechanicalFailure() {
        return "mechanical_failure".equals(requiredGuarantee.value());
    }

    /**
     * Whether the file carries the evidence a payable collision claim needs: a documented amount and
     * at least one analysable image. Clause C-03 turns an answer of {@code false} into human review.
     */
    public boolean hasRequiredEvidenceForPayout() {
        return hasDocumentEvidence && documentedAmountEur.isPresent() && hasImageEvidence;
    }

    public List<String> missingRequiredEvidence() {
        List<String> missing = new java.util.ArrayList<>();
        if (!hasDocumentEvidence || !documentedAmountEur.isPresent()) {
            missing.add("devis de reparation chiffre");
        }
        if (!hasImageEvidence) {
            missing.add("preuve visuelle du dommage");
        }
        return List.copyOf(missing);
    }
}
