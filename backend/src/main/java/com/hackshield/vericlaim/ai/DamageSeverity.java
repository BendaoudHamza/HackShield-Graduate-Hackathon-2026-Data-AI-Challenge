package com.hackshield.vericlaim.ai;

import com.fasterxml.jackson.annotation.JsonCreator;
import com.fasterxml.jackson.annotation.JsonValue;

public enum DamageSeverity {
    NONE("none"),
    MINOR("minor"),
    MODERATE("moderate"),
    SEVERE("severe"),
    UNKNOWN("unknown");

    private final String value;

    DamageSeverity(String value) {
        this.value = value;
    }

    @JsonValue
    public String value() {
        return value;
    }

    @JsonCreator
    public static DamageSeverity from(String raw) {
        if (raw == null) {
            return UNKNOWN;
        }
        for (DamageSeverity s : values()) {
            if (s.value.equalsIgnoreCase(raw)) {
                return s;
            }
        }
        return UNKNOWN;
    }

    /** Ordinal weight used when comparing a declared amount against observed damage. */
    public int magnitude() {
        return switch (this) {
            case NONE -> 0;
            case MINOR -> 1;
            case MODERATE -> 2;
            case SEVERE -> 3;
            case UNKNOWN -> -1;
        };
    }

    public boolean isKnown() {
        return this != UNKNOWN;
    }
}
