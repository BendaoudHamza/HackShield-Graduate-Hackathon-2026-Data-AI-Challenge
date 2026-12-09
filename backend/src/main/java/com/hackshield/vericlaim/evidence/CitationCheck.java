package com.hackshield.vericlaim.evidence;

import java.util.List;

/**
 * Result of validating a decision's citations.
 *
 * @param valid           true when every citation resolves
 * @param unknown         citations resolving to neither evidence nor clause
 * @param unsupported     citations that resolve but do not actually bear on the conclusion
 * @param checked         total citations inspected
 */
public record CitationCheck(
        boolean valid,
        List<String> unknown,
        List<String> unsupported,
        int checked) {

    public CitationCheck {
        unknown = unknown == null ? List.of() : List.copyOf(unknown);
        unsupported = unsupported == null ? List.of() : List.copyOf(unsupported);
    }

    public double validityRate() {
        return checked == 0 ? 1.0 : (double) (checked - unknown.size()) / checked;
    }

    public double supportRate() {
        return checked == 0 ? 1.0 : (double) (checked - unknown.size() - unsupported.size()) / checked;
    }
}
