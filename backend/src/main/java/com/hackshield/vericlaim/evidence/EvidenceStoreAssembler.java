package com.hackshield.vericlaim.evidence;

import com.hackshield.vericlaim.agents.AgentResult;
import com.hackshield.vericlaim.domain.ConsistencyReport;
import com.hackshield.vericlaim.domain.ConsistencyStatus;
import com.hackshield.vericlaim.domain.Evidence;
import com.hackshield.vericlaim.domain.EvidenceStore;
import com.hackshield.vericlaim.domain.FraudAssessment;
import com.hackshield.vericlaim.domain.FraudRisk;
import com.hackshield.vericlaim.domain.SourceType;
import java.util.ArrayList;
import java.util.Comparator;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.stereotype.Component;

/**
 * Merges the agents' output into one store.
 *
 * <p>Identifier collisions are resolved rather than allowed to silently overwrite evidence: two
 * images of the same zone both survive, suffixed, because losing one would change the fraud
 * assessment. Evidence is ordered by modality so the store reads the same way every run, which
 * makes diffing two runs meaningful.
 */
@Component
public class EvidenceStoreAssembler {

    private static final Logger log = LoggerFactory.getLogger(EvidenceStoreAssembler.class);

    private static final Comparator<Evidence> STABLE_ORDER = Comparator
            .comparingInt((Evidence e) -> switch (e.sourceType()) {
                case FORM -> 0;
                case PDF -> 1;
                case IMAGE -> 2;
                case AUDIO -> 3;
                case CONTRACT -> 4;
            })
            .thenComparing(Evidence::evidenceId);

    public EvidenceStore assemble(String claimId, String domain, List<AgentResult> results) {
        Map<String, Evidence> byId = new LinkedHashMap<>();
        for (AgentResult result : results) {
            for (Evidence evidence : result.evidences()) {
                String id = evidence.evidenceId();
                if (!byId.containsKey(id)) {
                    byId.put(id, evidence);
                    continue;
                }
                String unique = nextFreeId(byId, id);
                log.debug("Duplicate evidence id {} from {}, stored as {}", id, result.agentName(), unique);
                byId.put(unique, new Evidence(unique, evidence.sourceType(), evidence.sourceRef(),
                        evidence.claim(), evidence.confidence(), evidence.attributes()));
            }
        }

        List<Evidence> ordered = new ArrayList<>(byId.values());
        ordered.sort(STABLE_ORDER);

        // Fraud and consistency are filled in by their own components; the store is never left
        // without these blocks because the schema requires them.
        FraudAssessment provisionalFraud = new FraudAssessment(
                0.0, List.of(), List.of(), FraudRisk.UNKNOWN, false, "Evaluation non encore executee.");
        ConsistencyReport provisionalConsistency =
                new ConsistencyReport(ConsistencyStatus.AMBIGUOUS, List.of("Audit non encore execute."));

        return new EvidenceStore(claimId, domain == null ? "auto" : domain,
                ordered, provisionalFraud, provisionalConsistency);
    }

    private String nextFreeId(Map<String, Evidence> taken, String base) {
        int suffix = 2;
        String candidate = base + "-" + suffix;
        while (taken.containsKey(candidate)) {
            suffix++;
            candidate = base + "-" + suffix;
        }
        return candidate;
    }

    /** Convenience view used by the consistency auditor and the fraud rules. */
    public static List<Evidence> ofModality(EvidenceStore store, SourceType type) {
        return store.byModality(type);
    }
}
