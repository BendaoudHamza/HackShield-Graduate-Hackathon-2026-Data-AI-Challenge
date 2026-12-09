package com.hackshield.vericlaim.orchestration;

import com.hackshield.vericlaim.domain.ClaimDecision;
import com.hackshield.vericlaim.domain.ClaimSubmission;
import com.hackshield.vericlaim.domain.EvidenceStore;
import com.hackshield.vericlaim.evidence.CitationCheck;
import com.hackshield.vericlaim.evidence.SchemaValidationResult;
import com.hackshield.vericlaim.intake.IntakeReport;

/** Everything one run produced, kept together so the API and the portal can show the whole chain. */
public record ProcessedClaim(
        String claimId,
        ClaimSubmission submission,
        IntakeReport intake,
        EvidenceStore evidenceStore,
        ClaimDecision decision,
        SchemaValidationResult schemaValidation,
        CitationCheck citationCheck) {
}
