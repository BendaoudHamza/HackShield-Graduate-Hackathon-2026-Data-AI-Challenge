package com.hackshield.vericlaim.intake;

import com.hackshield.vericlaim.domain.Attachment;
import java.util.List;

/**
 * Outcome of intake validation. A claim may be accepted while still carrying warnings: a missing
 * repair estimate is a warning that drives human review, not a rejection.
 */
public record IntakeReport(
        boolean accepted,
        List<String> errors,
        List<String> warnings,
        List<Attachment> resolvedAttachments,
        List<Attachment> missingAttachments,
        List<Attachment> unsupportedAttachments) {

    public IntakeReport {
        errors = errors == null ? List.of() : List.copyOf(errors);
        warnings = warnings == null ? List.of() : List.copyOf(warnings);
        resolvedAttachments = resolvedAttachments == null ? List.of() : List.copyOf(resolvedAttachments);
        missingAttachments = missingAttachments == null ? List.of() : List.copyOf(missingAttachments);
        unsupportedAttachments = unsupportedAttachments == null ? List.of() : List.copyOf(unsupportedAttachments);
    }

    public boolean hasMissingFiles() {
        return !missingAttachments.isEmpty();
    }
}
