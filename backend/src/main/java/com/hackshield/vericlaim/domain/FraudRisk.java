package com.hackshield.vericlaim.domain;

import com.fasterxml.jackson.annotation.JsonCreator;
import com.fasterxml.jackson.annotation.JsonValue;

/**
 * Qualitative fraud band. {@code UNKNOWN} means the file does not carry enough evidence to assess
 * fraud at all, which is different from {@code LOW}: per clause C-03, a missing document is not a
 * fraud indicator.
 */
public enum FraudRisk {
    LOW("low"),
    MEDIUM("medium"),
    HIGH("high"),
    UNKNOWN("unknown");

    private final String value;

    FraudRisk(String value) {
        this.value = value;
    }

    @JsonValue
    public String value() {
        return value;
    }

    @JsonCreator
    public static FraudRisk from(String raw) {
        for (FraudRisk r : values()) {
            if (r.value.equalsIgnoreCase(raw)) {
                return r;
            }
        }
        throw new IllegalArgumentException("Unsupported fraud risk: " + raw);
    }
}
