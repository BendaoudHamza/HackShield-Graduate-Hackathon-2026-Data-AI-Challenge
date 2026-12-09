package com.hackshield.vericlaim.agents;

import com.hackshield.vericlaim.domain.Evidence;
import com.hackshield.vericlaim.domain.SourceType;
import java.util.List;

/**
 * What one agent produced, including partial success. An agent that extracted two of three fields
 * reports {@code DEGRADED} with the evidence it did get, because discarding usable evidence would
 * push more files to human review than necessary.
 */
public record AgentResult(
        String agentName,
        SourceType modality,
        List<Evidence> evidences,
        Status status,
        String detail,
        long durationMs,
        int attempts) {

    public enum Status {
        OK,
        DEGRADED,
        LOW_QUALITY,
        FAILED,
        SKIPPED
    }

    public AgentResult {
        evidences = evidences == null ? List.of() : List.copyOf(evidences);
    }

    public boolean producedNothing() {
        return evidences.isEmpty();
    }

    public String traceStatus() {
        return switch (status) {
            case OK -> com.hackshield.vericlaim.domain.TraceStep.OK;
            case DEGRADED, LOW_QUALITY -> com.hackshield.vericlaim.domain.TraceStep.DEGRADED;
            case FAILED -> com.hackshield.vericlaim.domain.TraceStep.FAILED;
            case SKIPPED -> com.hackshield.vericlaim.domain.TraceStep.SKIPPED;
        };
    }
}
