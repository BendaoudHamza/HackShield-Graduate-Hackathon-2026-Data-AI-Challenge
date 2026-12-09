package com.hackshield.vericlaim.domain;

import com.fasterxml.jackson.annotation.JsonValue;

/** The five minimal error states required by ARCHITECTURE.md. */
public enum ErrorState {
    INVALID_INPUT("invalid_input"),
    LOW_QUALITY("low_quality"),
    EXTRACTION_FAILED("extraction_failed"),
    CITATION_INVALID("citation_invalid"),
    NEEDS_HUMAN_REVIEW("needs_human_review");

    private final String value;

    ErrorState(String value) {
        this.value = value;
    }

    @JsonValue
    public String value() {
        return value;
    }
}
