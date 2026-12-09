package com.hackshield.vericlaim.domain;

import com.fasterxml.jackson.annotation.JsonCreator;
import com.fasterxml.jackson.annotation.JsonValue;

public enum ConsistencyStatus {
    CONSISTENT("consistent"),
    AMBIGUOUS("ambiguous"),
    INCONSISTENT("inconsistent");

    private final String value;

    ConsistencyStatus(String value) {
        this.value = value;
    }

    @JsonValue
    public String value() {
        return value;
    }

    @JsonCreator
    public static ConsistencyStatus from(String raw) {
        for (ConsistencyStatus s : values()) {
            if (s.value.equalsIgnoreCase(raw)) {
                return s;
            }
        }
        throw new IllegalArgumentException("Unsupported consistency status: " + raw);
    }
}
