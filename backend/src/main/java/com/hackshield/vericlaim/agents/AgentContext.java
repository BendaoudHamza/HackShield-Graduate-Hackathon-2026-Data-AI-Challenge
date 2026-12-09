package com.hackshield.vericlaim.agents;

import com.hackshield.vericlaim.domain.ClaimSubmission;
import com.hackshield.vericlaim.domain.Policy;
import com.hackshield.vericlaim.intake.IntakeReport;
import java.nio.file.Path;

/**
 * Everything a specialist agent is allowed to see. Note that the arbiter never receives this type:
 * only agents hold file paths.
 *
 * @param incidentType the event type resolved once by {@link IncidentTypeResolver}, so the form and
 *                     policy agents cannot disagree about what the claim is
 */
public record AgentContext(
        ClaimSubmission claim,
        Path claimRoot,
        Policy policy,
        IntakeReport intake,
        IncidentTypeResolver.Resolution incidentType) {
}
