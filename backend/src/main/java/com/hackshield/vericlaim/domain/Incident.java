package com.hackshield.vericlaim.domain;

import java.time.LocalDate;

public record Incident(
        LocalDate date,
        String type,
        String description,
        String location,
        Integer estimatedAmountEur) {

    public boolean isCollision() {
        return type != null && type.toLowerCase().contains("collision");
    }

    public boolean isMechanicalFailure() {
        return type != null && type.toLowerCase().replace('-', '_').contains("mechanical");
    }

    /**
     * Guarantee name this incident type maps to, in the vocabulary used by
     * data/synthetic-dataset/policies.json.
     */
    public String requiredGuarantee() {
        return guaranteeFor(type);
    }

    /** Same mapping, usable on a type that was inferred rather than declared. */
    public static String guaranteeFor(String type) {
        if (type == null) {
            return null;
        }
        String normalised = type.toLowerCase().replace('-', '_');
        if (normalised.contains("collision")) {
            return "collision_damage";
        }
        if (normalised.contains("theft") || normalised.contains("vol")) {
            return "theft";
        }
        if (normalised.contains("glass") || normalised.contains("bris")) {
            return "glass";
        }
        if (normalised.contains("mechanical")) {
            return "mechanical_failure";
        }
        return normalised;
    }
}
