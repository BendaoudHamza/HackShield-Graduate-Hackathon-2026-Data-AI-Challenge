package com.hackshield.vericlaim.domain;

import java.time.OffsetDateTime;
import java.util.List;
import java.util.Optional;

/** The incoming claim file, before any validation. Every field is nullable on purpose: rejecting
 *  a malformed file is the intake validator's job, not Jackson's. */
public record ClaimSubmission(
        String claimId,
        String domain,
        String policyId,
        OffsetDateTime declaredAt,
        Incident incident,
        Integer estimatedAmountEur,
        List<Attachment> attachments,
        String reportedBy,
        InlinePolicy policy) {

    public ClaimSubmission {
        attachments = attachments == null ? List.of() : List.copyOf(attachments);
    }

    /** The amount lives at the root in the synthetic cases and inside the incident in the demo file. */
    public Integer declaredAmountEur() {
        if (estimatedAmountEur != null) {
            return estimatedAmountEur;
        }
        return incident == null ? null : incident.estimatedAmountEur();
    }

    public String effectivePolicyId() {
        if (policyId != null && !policyId.isBlank()) {
            return policyId;
        }
        return policy == null ? null : policy.policyId();
    }

    public String effectiveDomain() {
        return domain == null || domain.isBlank() ? "auto" : domain;
    }

    public List<Attachment> attachmentsOf(SourceType modality) {
        return attachments.stream().filter(a -> a.inferredModality() == modality).toList();
    }

    public Optional<Attachment> firstAttachmentOf(SourceType modality) {
        return attachmentsOf(modality).stream().findFirst();
    }
}
