package com.hackshield.vericlaim.domain;

import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.Optional;

/**
 * The only thing the arbiter is allowed to read. It holds no file handle, no path and no raw
 * attachment bytes, which is what makes the blind-arbiter test in ARCHITECTURE.md meaningful.
 */
public record EvidenceStore(
        String claimId,
        String domain,
        List<Evidence> evidences,
        FraudAssessment fraud,
        ConsistencyReport consistency) {

    public EvidenceStore {
        evidences = evidences == null ? List.of() : List.copyOf(evidences);
    }

    public Optional<Evidence> byId(String evidenceId) {
        return evidences.stream().filter(e -> e.evidenceId().equals(evidenceId)).findFirst();
    }

    public List<Evidence> byModality(SourceType type) {
        return evidences.stream().filter(e -> e.sourceType() == type).toList();
    }

    public boolean hasModality(SourceType type) {
        return evidences.stream().anyMatch(e -> e.sourceType() == type);
    }

    /** Index used by the citation validator. */
    public Map<String, Evidence> index() {
        Map<String, Evidence> index = new LinkedHashMap<>();
        evidences.forEach(e -> index.put(e.evidenceId(), e));
        return index;
    }

    public EvidenceStore withFraud(FraudAssessment newFraud) {
        return new EvidenceStore(claimId, domain, evidences, newFraud, consistency);
    }

    public EvidenceStore withConsistency(ConsistencyReport newConsistency) {
        return new EvidenceStore(claimId, domain, evidences, fraud, newConsistency);
    }
}
