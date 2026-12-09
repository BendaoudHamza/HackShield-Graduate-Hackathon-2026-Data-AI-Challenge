package com.hackshield.vericlaim.domain;

import com.fasterxml.jackson.annotation.JsonInclude;
import java.util.Map;
import java.util.regex.Pattern;

/**
 * One structured, attributable conclusion drawn from exactly one raw piece.
 * The {@code evidenceId} pattern is enforced here as well as by the JSON schema, because every
 * citation in a decision must resolve to one of these identifiers.
 */
@JsonInclude(JsonInclude.Include.NON_NULL)
public record Evidence(
        String evidenceId,
        SourceType sourceType,
        String sourceRef,
        String claim,
        double confidence,
        Map<String, Object> attributes) {

    public static final Pattern ID_PATTERN = Pattern.compile("^ev-[a-z0-9-]+$");

    public Evidence {
        if (evidenceId == null || !ID_PATTERN.matcher(evidenceId).matches()) {
            throw new IllegalArgumentException(
                    "evidence_id must match " + ID_PATTERN.pattern() + " but was: " + evidenceId);
        }
        if (confidence < 0.0 || confidence > 1.0) {
            throw new IllegalArgumentException("confidence must be within [0,1] but was: " + confidence);
        }
        if (claim == null || claim.isBlank()) {
            throw new IllegalArgumentException("evidence claim must not be blank: " + evidenceId);
        }
        // Attributes are a sparse map: an unknown value is represented by the key being absent.
        // Null-valued entries are therefore dropped rather than copied, which also stops a single
        // careless agent from aborting a whole run (Map.copyOf rejects null values outright).
        if (attributes == null || attributes.isEmpty()) {
            attributes = Map.of();
        } else {
            java.util.Map<String, Object> copy = new java.util.LinkedHashMap<>();
            attributes.forEach((key, value) -> {
                if (key != null && value != null) {
                    copy.put(key, value);
                }
            });
            attributes = java.util.Collections.unmodifiableMap(copy);
        }
    }

    /** Reads a typed attribute, returning {@code null} when absent or of another type. */
    public <T> T attribute(String key, Class<T> type) {
        Object raw = attributes.get(key);
        return type.isInstance(raw) ? type.cast(raw) : null;
    }

    public Double numericAttribute(String key) {
        Object raw = attributes.get(key);
        return raw instanceof Number n ? n.doubleValue() : null;
    }

    public String stringAttribute(String key) {
        Object raw = attributes.get(key);
        return raw == null ? null : String.valueOf(raw);
    }
}
