package com.hackshield.vericlaim.domain;

/** A contract clause parsed out of the policy document, citable by {@code clauseId} (e.g. C-01). */
public record Clause(String clauseId, String title, String text) {

    public String snippet(int maxChars) {
        String flat = text.replaceAll("\\s+", " ").trim();
        return flat.length() <= maxChars ? flat : flat.substring(0, maxChars) + "...";
    }
}
