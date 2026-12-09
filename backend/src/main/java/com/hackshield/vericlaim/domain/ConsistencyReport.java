package com.hackshield.vericlaim.domain;

import java.util.List;

public record ConsistencyReport(ConsistencyStatus status, List<String> issues) {

    public ConsistencyReport {
        issues = issues == null ? List.of() : List.copyOf(issues);
    }

    public static ConsistencyReport consistent() {
        return new ConsistencyReport(ConsistencyStatus.CONSISTENT, List.of());
    }

    public boolean isMaterialContradiction() {
        return status == ConsistencyStatus.INCONSISTENT;
    }
}
