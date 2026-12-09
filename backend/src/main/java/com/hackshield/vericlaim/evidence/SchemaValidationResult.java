package com.hackshield.vericlaim.evidence;

import java.util.List;

public record SchemaValidationResult(boolean valid, List<String> violations) {

    public SchemaValidationResult {
        violations = violations == null ? List.of() : List.copyOf(violations);
    }

    public static SchemaValidationResult ok() {
        return new SchemaValidationResult(true, List.of());
    }

    public String summary() {
        return valid ? "conforme" : String.join(" | ", violations);
    }
}
