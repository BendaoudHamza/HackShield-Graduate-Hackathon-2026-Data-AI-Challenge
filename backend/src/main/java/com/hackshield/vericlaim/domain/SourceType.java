package com.hackshield.vericlaim.domain;

import com.fasterxml.jackson.annotation.JsonCreator;
import com.fasterxml.jackson.annotation.JsonValue;

/** Modality of a piece of evidence, mirroring contracts/evidence-store.schema.json. */
public enum SourceType {
    FORM("form"),
    IMAGE("image"),
    PDF("pdf"),
    AUDIO("audio"),
    CONTRACT("contract");

    private final String value;

    SourceType(String value) {
        this.value = value;
    }

    @JsonValue
    public String value() {
        return value;
    }

    @JsonCreator
    public static SourceType from(String raw) {
        for (SourceType type : values()) {
            if (type.value.equalsIgnoreCase(raw)) {
                return type;
            }
        }
        throw new IllegalArgumentException("Unsupported source_type: " + raw);
    }
}
