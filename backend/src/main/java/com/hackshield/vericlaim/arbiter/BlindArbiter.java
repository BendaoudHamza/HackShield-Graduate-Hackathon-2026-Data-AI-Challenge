package com.hackshield.vericlaim.arbiter;

import com.hackshield.vericlaim.config.VeriClaimProperties;
import com.hackshield.vericlaim.domain.ClaimDecision;
import com.hackshield.vericlaim.domain.ClauseFinding;
import com.hackshield.vericlaim.domain.ConsistencyReport;
import com.hackshield.vericlaim.domain.CoverageDecision;
import com.hackshield.vericlaim.domain.ErrorState;
import com.hackshield.vericlaim.domain.EvidenceStore;
import com.hackshield.vericlaim.domain.FraudRisk;
import com.hackshield.vericlaim.domain.Route;
import com.hackshield.vericlaim.facts.ClaimFacts;
import com.hackshield.vericlaim.facts.FactProjector;
import java.util.ArrayList;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Set;
import org.springframework.stereotype.Component;

/**
 * Decides coverage, routing and the eligible amount.
 *
 * <p>The arbiter is blind by construction, not by convention. Its only inputs are an
 * {@link EvidenceStore} and the clause findings; it holds no path, no file handle and no reference
 * to the submission, so there is nothing for it to read even if it wanted to. Deleting every
 * attachment and re-running this class produces the same decision, which is the test
 * ARCHITECTURE.md prescribes and which {@code BlindArbiterIsolationTest} performs.
 *
 * <p>The order of evaluation is itself a design decision and is fixed:
 * <ol>
 *   <li>structural blockers (no contract, no date) leave the file undetermined;</li>
 *   <li>a decisive exclusion refuses the claim, because a claim outside cover needs no fraud work;</li>
 *   <li>missing required evidence sends the file to ordinary human review under C-03;</li>
 *   <li>a high fraud risk or a material contradiction sends it to fraud review under C-04;</li>
 *   <li>only then is a covered claim paid, with the deductible applied under C-05.</li>
 * </ol>
 */
@Component
public class BlindArbiter {

    private final FactProjector factProjector;
    private final VeriClaimProperties properties;

    public BlindArbiter(FactProjector factProjector, VeriClaimProperties properties) {
        this.factProjector = factProjector;
        this.properties = properties;
    }

    public ClaimDecision decide(EvidenceStore store, List<ClauseFinding> clauseFindings) {
        ClaimFacts facts = factProjector.project(store);
        ConsistencyReport consistency = store.consistency();
        Set<String> citations = new LinkedHashSet<>();
        List<String> errorStates = new ArrayList<>();

        Set<String> applicableClauses = new LinkedHashSet<>();
        clauseFindings.stream().filter(ClauseFinding::applicable)
                .forEach(finding -> applicableClauses.add(finding.clauseId()));

        // 1. Can anything be decided at all?
        if (!facts.policyFound() || !facts.incidentDate().isPresent()
                || !facts.requiredGuarantee().isPresent()) {
            cite(citations, facts.incidentDate().evidenceId(), facts.incidentType().evidenceId(),
                    facts.guaranteePresent().evidenceId(), "ev-form-attachment-inventory");
            citeClause(citations, applicableClauses, "C-03");
            errorStates.add(ErrorState.NEEDS_HUMAN_REVIEW.value());
            return new ClaimDecision(store.claimId(), CoverageDecision.UNDETERMINED,
                    Route.HUMAN_REVIEW, store.fraud().score(), FraudRisk.UNKNOWN,
                    store.fraud().signals(), null, null, List.copyOf(citations), 0.35, true,
                    "Elements structurants absents du dossier (contrat, date ou type de sinistre) : "
                            + "aucune decision automatique n'est possible.",
                    errorStates, clauseFindings, null, null);
        }

        boolean guaranteePresent = Boolean.TRUE.equals(facts.guaranteePresent().value());
        boolean policyActive = Boolean.TRUE.equals(facts.policyActive().value());

        // 2. Decisive exclusion. A refused claim carries no payout risk, so it is settled here.
        if (!guaranteePresent) {
            cite(citations, facts.incidentType().evidenceId(), facts.guaranteePresent().evidenceId());
            citeClause(citations, applicableClauses, "C-02");
            String explanation = facts.isMechanicalFailure()
                    ? "Panne mecanique declaree sans collision assuree. La clause C-02 exclut ce "
                            + "dommage de la garantie dommages collision : le sinistre n'est pas couvert."
                    : "La garantie requise (" + facts.requiredGuarantee().orElse("inconnue")
                            + ") ne figure pas parmi les garanties souscrites au contrat. "
                            + "Le sinistre n'est pas couvert (clause C-02).";
            return new ClaimDecision(store.claimId(), CoverageDecision.NOT_COVERED, Route.AUTOMATIC,
                    store.fraud().score(), store.fraud().risk(), store.fraud().signals(),
                    0, facts.deductibleEur().value(), List.copyOf(citations), 0.95, false,
                    explanation, errorStates, clauseFindings, null, null);
        }

        if (!policyActive) {
            cite(citations, facts.incidentDate().evidenceId(), facts.policyActive().evidenceId());
            citeClause(citations, applicableClauses, "C-01");
            return new ClaimDecision(store.claimId(), CoverageDecision.NOT_COVERED, Route.AUTOMATIC,
                    store.fraud().score(), store.fraud().risk(), store.fraud().signals(),
                    0, facts.deductibleEur().value(), List.copyOf(citations), 0.90, false,
                    "Le contrat n'etait pas en vigueur a la date du sinistre declaree : la clause C-01 "
                            + "subordonne la garantie a la survenance du sinistre pendant la periode de validite.",
                    errorStates, clauseFindings, null, null);
        }

        // 3. Incomplete file: ordinary human review, explicitly not a fraud accusation.
        List<String> missingEvidence = facts.missingRequiredEvidence();
        if (facts.isCollision() && !missingEvidence.isEmpty()) {
            cite(citations, facts.incidentType().evidenceId(), "ev-form-attachment-inventory",
                    facts.declaredAmountEur().evidenceId());
            citeClause(citations, applicableClauses, "C-03");
            errorStates.add(ErrorState.NEEDS_HUMAN_REVIEW.value());
            return new ClaimDecision(store.claimId(), CoverageDecision.UNDETERMINED,
                    Route.HUMAN_REVIEW, store.fraud().score(), FraudRisk.UNKNOWN,
                    store.fraud().signals(), null, facts.deductibleEur().value(),
                    List.copyOf(citations), 0.45, true,
                    "Le dossier releve a priori de la garantie dommages collision, mais il manque : "
                            + String.join(", ", missingEvidence)
                            + ". La clause C-03 impose une revue humaine ; l'absence de piece "
                            + "n'est pas un indice de fraude et le risque reste non evaluable.",
                    errorStates, clauseFindings, null, null);
        }

        // 4. Fraud review on a complete but contradictory file.
        boolean highRisk = store.fraud().risk() == FraudRisk.HIGH;
        boolean contradiction = consistency.isMaterialContradiction();
        if (highRisk || contradiction) {
            cite(citations, facts.incidentType().evidenceId(), facts.guaranteePresent().evidenceId());
            store.fraud().signalDetails().forEach(signal -> signal.evidenceRefs()
                    .forEach(ref -> cite(citations, ref)));
            citeClause(citations, applicableClauses, "C-01");
            citeClause(citations, applicableClauses, "C-04");
            errorStates.add(ErrorState.NEEDS_HUMAN_REVIEW.value());
            return new ClaimDecision(store.claimId(), CoverageDecision.UNDETERMINED,
                    Route.FRAUD_REVIEW, store.fraud().score(), store.fraud().risk(),
                    store.fraud().signals(), null, facts.deductibleEur().value(),
                    List.copyOf(citations), 0.55, true,
                    "Le sinistre releve de la garantie dommages collision (clause C-01), mais des "
                            + "contradictions materielles ont ete relevees : "
                            + String.join(" ", consistency.issues())
                            + " La clause C-04 impose une revue fraude. Les signaux listes sont des "
                            + "indices a verifier, pas une preuve de fraude.",
                    errorStates, clauseFindings, null, null);
        }

        // 5. Payable claim.
        Integer documented = facts.documentedAmountEur().value();
        int deductible = facts.deductibleEur().orElse(0);
        Integer eligible = documented == null ? null : Math.max(0, documented - deductible);

        cite(citations, facts.incidentDate().evidenceId(), facts.incidentType().evidenceId(),
                facts.guaranteePresent().evidenceId(), facts.documentedAmountEur().evidenceId(),
                facts.maxSeverity().evidenceId(), facts.deductibleEur().evidenceId());
        citeClause(citations, applicableClauses, "C-01");
        citeClause(citations, applicableClauses, "C-05");

        double confidence = confidenceOf(facts, store);
        boolean lowConfidence = confidence < properties.getDecision().getMinAutomaticConfidence();
        if (lowConfidence) {
            errorStates.add(ErrorState.NEEDS_HUMAN_REVIEW.value());
        }

        String explanation = "Collision couverte par la clause C-01 : garantie presente et contrat en "
                + "vigueur a la date du sinistre. "
                + (eligible == null
                        ? "Le montant eligible reste a chiffrer faute de devis exploitable."
                        : "Le montant eligible est le devis de " + documented
                                + " EUR moins la franchise de " + deductible + " EUR, soit "
                                + eligible + " EUR (clause C-05).")
                + (store.fraud().signalDetails().isEmpty()
                        ? " Aucun signal de fraude declenche."
                        : " Signaux de fraude mineurs retenus sans incidence sur la decision.");

        return new ClaimDecision(store.claimId(), CoverageDecision.COVERED,
                lowConfidence ? Route.HUMAN_REVIEW : Route.AUTOMATIC,
                store.fraud().score(), store.fraud().risk(), store.fraud().signals(),
                eligible, deductible, List.copyOf(citations), confidence, lowConfidence,
                explanation, errorStates, clauseFindings, null, null);
    }

    /**
     * Confidence is built down from 1.0 by subtracting what is actually uncertain, so the number can
     * be explained term by term rather than asserted.
     */
    private double confidenceOf(ClaimFacts facts, EvidenceStore store) {
        double confidence = 0.98;
        if (!facts.hasImageEvidence()) {
            confidence -= 0.15;
        }
        if (!facts.documentedAmountEur().isPresent()) {
            confidence -= 0.20;
        }
        if (store.consistency().status() == com.hackshield.vericlaim.domain.ConsistencyStatus.AMBIGUOUS) {
            confidence -= 0.10;
        }
        if (facts.missingAttachmentCount() > 0) {
            confidence -= 0.05;
        }
        // The weakest piece of evidence caps how sure the verdict can be.
        double weakest = store.evidences().stream()
                .mapToDouble(com.hackshield.vericlaim.domain.Evidence::confidence)
                .min()
                .orElse(1.0);
        confidence = Math.min(confidence, 0.6 + 0.4 * weakest);
        if (!store.fraud().signalDetails().isEmpty()) {
            confidence -= 0.05;
        }
        return Math.round(Math.max(0.0, Math.min(1.0, confidence)) * 100.0) / 100.0;
    }

    private static void cite(Set<String> citations, String... evidenceIds) {
        for (String id : evidenceIds) {
            if (id != null && !id.isBlank()) {
                citations.add(id);
            }
        }
    }

    /** A clause is only cited when the reasoner found it applicable, never because it reads well. */
    private static void citeClause(Set<String> citations, Set<String> applicable, String clauseId) {
        if (applicable.contains(clauseId)) {
            citations.add(clauseId);
        }
    }
}
