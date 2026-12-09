package com.hackshield.vericlaim.domain;

import com.fasterxml.jackson.annotation.JsonInclude;
import java.util.List;

/** One orchestration step, recorded whether it succeeded or not. */
@JsonInclude(JsonInclude.Include.NON_NULL)
public record TraceStep(
        String step,
        String status,
        long durationMs,
        int attempts,
        String detail,
        List<String> producedEvidence) {

    public TraceStep {
        producedEvidence = producedEvidence == null ? List.of() : List.copyOf(producedEvidence);
    }

    public static final String OK = "ok";
    public static final String FAILED = "failed";
    public static final String DEGRADED = "degraded";
    public static final String SKIPPED = "skipped";
}
