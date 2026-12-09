package com.hackshield.vericlaim.evidence;

import com.hackshield.vericlaim.domain.Clause;
import com.hackshield.vericlaim.domain.ClaimDecision;
import com.hackshield.vericlaim.domain.EvidenceStore;
import java.util.ArrayList;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.stream.Collectors;
import org.springframework.stereotype.Component;

/**
 * Enforces the non-negotiable rule from the README: every assertion in a decision must cite an
 * existing {@code evidence_id}.
 *
 * <p>Two distinct failures are reported. An <em>unknown</em> citation points at nothing in the
 * EvidenceStore or the contract and makes the decision invalid ({@code citation_invalid}). An
 * <em>unsupported</em> citation resolves, but the cited item does not bear on the conclusion it is
 * attached to; that is a weaker defect, surfaced as a metric rather than a rejection, because it
 * measures citation quality instead of citation existence.
 */
@Component
public class CitationValidator {

    public CitationCheck validate(ClaimDecision decision, EvidenceStore store, List<Clause> clauses) {
        Map<String, com.hackshield.vericlaim.domain.Evidence> evidenceIndex = store.index();
        Set<String> clauseIds = clauses.stream().map(Clause::clauseId).collect(Collectors.toSet());

        List<String> unknown = new ArrayList<>();
        List<String> unsupported = new ArrayList<>();

        for (String citation : decision.citations()) {
            if (citation == null || citation.isBlank()) {
                unknown.add(String.valueOf(citation));
                continue;
            }
            boolean isEvidence = evidenceIndex.containsKey(citation);
            boolean isClause = clauseIds.contains(citation);
            if (!isEvidence && !isClause) {
                unknown.add(citation);
                continue;
            }
            if (isEvidence && !supportsConclusion(citation, decision, store)) {
                unsupported.add(citation);
            }
        }

        boolean valid = unknown.isEmpty() && !decision.citations().isEmpty();
        return new CitationCheck(valid, unknown, unsupported, decision.citations().size());
    }

    /**
     * A cited piece of evidence should have a plausible bearing on the verdict. For a monetary
     * verdict we expect the citation to carry an amount or a deductible; for a coverage verdict we
     * expect coverage, incident or damage attributes. This is a heuristic quality check, so it is
     * reported separately and never used to reject a decision.
     */
    private boolean supportsConclusion(String citation, ClaimDecision decision, EvidenceStore store) {
        return store.byId(citation).map(evidence -> {
            boolean monetary = decision.eligibleAmountEur() != null;
            Set<String> keys = evidence.attributes().keySet();
            if (monetary && (keys.contains("amount_eur") || keys.contains("deductible_eur"))) {
                return true;
            }
            return keys.contains("incident_type") || keys.contains("incident_date")
                    || keys.contains("guarantee_present") || keys.contains("active_at_incident")
                    || keys.contains("severity") || keys.contains("shows_damage")
                    || keys.contains("missing_count") || keys.contains("description")
                    || keys.contains("document_date") || keys.contains("zone")
                    || keys.contains("deductible_eur") || keys.contains("amount_eur");
        }).orElse(false);
    }

    /** Filters a citation list down to the entries that actually resolve. Used when regenerating. */
    public List<String> keepResolvable(List<String> citations, EvidenceStore store, List<Clause> clauses) {
        Set<String> clauseIds = clauses.stream().map(Clause::clauseId).collect(Collectors.toSet());
        Map<String, com.hackshield.vericlaim.domain.Evidence> index = store.index();
        return citations.stream()
                .filter(c -> c != null && (index.containsKey(c) || clauseIds.contains(c)))
                .distinct()
                .toList();
    }
}
