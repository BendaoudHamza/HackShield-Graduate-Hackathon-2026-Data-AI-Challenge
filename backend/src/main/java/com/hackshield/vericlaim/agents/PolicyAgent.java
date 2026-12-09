package com.hackshield.vericlaim.agents;

import com.hackshield.vericlaim.domain.Evidence;
import com.hackshield.vericlaim.domain.Incident;
import com.hackshield.vericlaim.domain.Policy;
import com.hackshield.vericlaim.domain.SourceType;
import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import org.springframework.stereotype.Component;

/**
 * Projects the subscribed policy into the EvidenceStore.
 *
 * <p>This agent exists so the arbiter can reason about coverage, policy period and deductible
 * without ever opening the policy record itself. Every number the arbiter needs to compute an
 * eligible amount reaches it as evidence with an identifier it can cite.
 */
@Component
public class PolicyAgent implements EvidenceAgent {

    @Override
    public String name() {
        return "policy-agent";
    }

    @Override
    public SourceType modality() {
        return SourceType.CONTRACT;
    }

    @Override
    public AgentResult run(AgentContext context) {
        long started = System.nanoTime();
        Policy policy = context.policy();

        if (policy == null) {
            long durationMs = (System.nanoTime() - started) / 1_000_000;
            String policyId = context.claim().effectivePolicyId();
            Evidence unknown = new Evidence(
                    "ev-policy-not-found",
                    SourceType.CONTRACT,
                    "policies.json",
                    "Le contrat " + policyId + " est introuvable dans le referentiel des polices.",
                    1.0,
                    Map.of("policy_id", String.valueOf(policyId), "found", false));
            return new AgentResult(name(), modality(), List.of(unknown),
                    AgentResult.Status.DEGRADED,
                    "Contrat introuvable : " + policyId, durationMs, 1);
        }

        List<Evidence> evidences = new ArrayList<>();
        Incident incident = context.claim().incident();
        // The resolved type, so a claim whose type was inferred is still matched to its guarantee.
        String guarantee = context.incidentType().requiredGuarantee();
        boolean covered = guarantee != null && policy.covers(guarantee);
        String guaranteeLabel = guarantee == null ? "indeterminee" : guarantee;

        Map<String, Object> coverageAttributes = new LinkedHashMap<>();
        coverageAttributes.put("policy_id", policy.policyId());
        coverageAttributes.put("product", policy.product());
        coverageAttributes.put("coverage", policy.coverage());
        coverageAttributes.put("required_guarantee", guaranteeLabel);
        coverageAttributes.put("guarantee_present", covered);
        evidences.add(new Evidence(
                "ev-policy-coverage-status",
                SourceType.CONTRACT,
                "policies.json#" + policy.policyId() + "/coverage",
                covered
                        ? "La garantie " + guaranteeLabel + " est presente au contrat "
                                + policy.policyId() + "."
                        : "La garantie " + guaranteeLabel + " est absente du contrat " + policy.policyId()
                                + " (garanties souscrites : " + String.join(", ", policy.coverage()) + ").",
                1.0,
                coverageAttributes));

        boolean active = incident != null && policy.isActiveOn(incident.date());
        Map<String, Object> periodAttributes = new LinkedHashMap<>();
        periodAttributes.put("effective_from", String.valueOf(policy.effectiveFrom()));
        periodAttributes.put("effective_to", String.valueOf(policy.effectiveTo()));
        periodAttributes.put("active_at_incident", active);
        if (incident != null && incident.date() != null && policy.effectiveFrom() != null) {
            periodAttributes.put("days_since_effective",
                    java.time.temporal.ChronoUnit.DAYS.between(policy.effectiveFrom(), incident.date()));
        }
        evidences.add(new Evidence(
                "ev-policy-period",
                SourceType.CONTRACT,
                "policies.json#" + policy.policyId() + "/effective",
                active
                        ? "Le contrat est actif a la date du sinistre (" + policy.effectiveFrom()
                                + " au " + policy.effectiveTo() + ")."
                        : "Le contrat n'est pas actif a la date du sinistre (" + policy.effectiveFrom()
                                + " au " + policy.effectiveTo() + ").",
                1.0,
                periodAttributes));

        evidences.add(new Evidence(
                "ev-policy-deductible",
                SourceType.CONTRACT,
                "policies.json#" + policy.policyId() + "/deductible_eur",
                "La franchise prevue au contrat est de " + policy.deductibleEur() + " EUR.",
                1.0,
                Map.of("deductible_eur", policy.deductibleEur())));

        long durationMs = (System.nanoTime() - started) / 1_000_000;
        return new AgentResult(name(), modality(), evidences, AgentResult.Status.OK,
                "Contrat " + policy.policyId() + " projete dans l'EvidenceStore.", durationMs, 1);
    }
}
