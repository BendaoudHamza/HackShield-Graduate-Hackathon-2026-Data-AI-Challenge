package com.hackshield.vericlaim.domain;

import com.fasterxml.jackson.annotation.JsonCreator;
import com.fasterxml.jackson.annotation.JsonValue;

/** Where the file goes once the pipeline has run. */
public enum Route {
    AUTOMATIC("automatic"),
    HUMAN_REVIEW("human_review"),
    FRAUD_REVIEW("fraud_review");

    private final String value;

    Route(String value) {
        this.value = value;
    }

    @JsonValue
    public String value() {
        return value;
    }

    @JsonCreator
    public static Route from(String raw) {
        for (Route r : values()) {
            if (r.value.equalsIgnoreCase(raw)) {
                return r;
            }
        }
        throw new IllegalArgumentException("Unsupported route: " + raw);
    }

    public boolean isHuman() {
        return this != AUTOMATIC;
    }
}
