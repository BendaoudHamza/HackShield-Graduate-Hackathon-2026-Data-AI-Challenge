package com.hackshield.vericlaim.agents;

import com.hackshield.vericlaim.domain.SourceType;

/**
 * A specialist that reads the raw pieces matching its own modality and writes structured evidence.
 * Implementations must never throw: a failure is reported as an {@link AgentResult} so the
 * orchestrator stays in control of retries and error states.
 */
public interface EvidenceAgent {

    String name();

    SourceType modality();

    AgentResult run(AgentContext context);
}
