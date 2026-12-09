package com.hackshield.vericlaim.domain;

import com.fasterxml.jackson.annotation.JsonCreator;
import com.fasterxml.jackson.annotation.JsonValue;

/** Final coverage verdict. {@code UNDETERMINED} is a first-class answer, never a fallback guess. */
public enum CoverageDecision {
    COVERED("covered"),
    NOT_COVERED("not_covered"),
    UNDETERMINED("undetermined");

    private final String value;

    CoverageDecision(String value) {
        this.value = value;
    }

    @JsonValue
    public String value() {
        return value;
    }

    @JsonCreator
    public static CoverageDecision from(String raw) {
        for (CoverageDecision d : values()) {
            if (d.value.equalsIgnoreCase(raw)) {
                return d;
            }
        }
        throw new IllegalArgumentException("Unsupported coverage decision: " + raw);
    }
}
