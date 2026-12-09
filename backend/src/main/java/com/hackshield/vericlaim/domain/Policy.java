package com.hackshield.vericlaim.domain;

import java.time.LocalDate;
import java.util.List;

public record Policy(
        String policyId,
        String product,
        LocalDate effectiveFrom,
        LocalDate effectiveTo,
        List<String> coverage,
        int deductibleEur) {

    public Policy {
        coverage = coverage == null ? List.of() : List.copyOf(coverage);
    }

    public boolean covers(String guarantee) {
        return coverage.stream().anyMatch(c -> c.equalsIgnoreCase(guarantee));
    }

    public boolean isActiveOn(LocalDate date) {
        if (date == null) {
            return false;
        }
        boolean afterStart = effectiveFrom == null || !date.isBefore(effectiveFrom);
        boolean beforeEnd = effectiveTo == null || !date.isAfter(effectiveTo);
        return afterStart && beforeEnd;
    }
}
