package com.hackshield.vericlaim.agents;

import com.hackshield.vericlaim.domain.ClaimSubmission;
import com.hackshield.vericlaim.domain.Evidence;
import com.hackshield.vericlaim.domain.Incident;
import com.hackshield.vericlaim.domain.SourceType;
import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import org.springframework.stereotype.Component;

/**
 * Turns the declaration form into evidence. Values stated by the claimant are recorded at
 * confidence 1.0 for what they are: faithfully transcribed declarations, not verified facts. The
 * consistency auditor is what later confronts them with the documents.
 */
@Component
public class FormAgent implements EvidenceAgent {

    /** Words that mark an incident nobody witnessed, which is a recognised fraud typology. */
    private static final List<String> UNWITNESSED_MARKERS = List.of(
            "alleged", "allegedly", "overnight", "pretendu", "presume", "nuit", "sans temoin",
            "no witness", "unwitnessed", "aurait");

    @Override
    public String name() {
        return "form-agent";
    }

    @Override
    public SourceType modality() {
        return SourceType.FORM;
    }

    @Override
    public AgentResult run(AgentContext context) {
        long started = System.nanoTime();
        ClaimSubmission claim = context.claim();
        List<Evidence> evidences = new ArrayList<>();
        List<String> missing = new ArrayList<>();

        Incident incident = claim.incident();
        if (incident != null && incident.date() != null) {
            evidences.add(new Evidence(
                    "ev-form-incident-date",
                    SourceType.FORM,
                    "claim.json#/incident/date",
                    "La date du sinistre declaree est le " + incident.date() + ".",
                    1.0,
                    Map.of("incident_date", incident.date().toString())));
        } else {
            missing.add("incident.date");
        }

        IncidentTypeResolver.Resolution incidentType = context.incidentType();
        if (incidentType.isPresent()) {
            Map<String, Object> attributes = new LinkedHashMap<>();
            attributes.put("incident_type", incidentType.type());
            attributes.put("required_guarantee", incidentType.requiredGuarantee());
            attributes.put("inferred", incidentType.inferred());
            evidences.add(new Evidence(
                    "ev-form-incident-type",
                    SourceType.FORM,
                    incidentType.inferred()
                            ? "claim.json#/incident/description"
                            : "claim.json#/incident/type",
                    incidentType.inferred()
                            ? "Type de sinistre absent de la declaration ; deduit comme "
                                    + incidentType.type()
                                    + " a partir de la description et des garanties souscrites."
                            : "Le sinistre est declare comme " + incidentType.type() + ".",
                    incidentType.confidence(),
                    attributes));
        } else {
            missing.add("incident.type");
        }

        if (incident != null && incident.description() != null && !incident.description().isBlank()) {
            String description = incident.description();
            String lower = description.toLowerCase(Locale.ROOT);
            List<String> markers = UNWITNESSED_MARKERS.stream().filter(lower::contains).toList();
            Map<String, Object> attributes = new LinkedHashMap<>();
            attributes.put("description", description);
            attributes.put("unwitnessed_markers", markers);
            attributes.put("word_count", description.trim().split("\\s+").length);
            evidences.add(new Evidence(
                    "ev-form-incident-description",
                    SourceType.FORM,
                    "claim.json#/incident/description",
                    "Description declaree : " + description,
                    1.0,
                    attributes));
        } else {
            missing.add("incident.description");
        }

        Integer declaredAmount = claim.declaredAmountEur();
        if (declaredAmount != null) {
            evidences.add(new Evidence(
                    "ev-form-declared-amount",
                    SourceType.FORM,
                    "claim.json#/estimated_amount_eur",
                    "Le montant estime declare est de " + declaredAmount + " EUR.",
                    1.0,
                    Map.of("amount_eur", declaredAmount)));
        } else {
            missing.add("estimated_amount_eur");
        }

        if (incident != null && incident.location() != null && !incident.location().isBlank()) {
            evidences.add(new Evidence(
                    "ev-form-incident-location",
                    SourceType.FORM,
                    "claim.json#/incident/location",
                    "Lieu declare : " + incident.location(),
                    1.0,
                    Map.of("location", incident.location())));
        }

        if (claim.reportedBy() != null && !claim.reportedBy().isBlank()) {
            evidences.add(new Evidence(
                    "ev-form-reported-by",
                    SourceType.FORM,
                    "claim.json#/reported_by",
                    "Le dossier est declare par : " + claim.reportedBy() + ".",
                    1.0,
                    Map.of("reported_by", claim.reportedBy())));
        }

        // The declared number of attachments is itself evidence: it is how a silently dropped
        // document becomes visible to the arbiter.
        Map<String, Object> inventory = new LinkedHashMap<>();
        inventory.put("declared_count", claim.attachments().size());
        inventory.put("readable_count", context.intake().resolvedAttachments().size());
        inventory.put("missing_count", context.intake().missingAttachments().size());
        inventory.put("missing_files", context.intake().missingAttachments().stream()
                .map(a -> a.fileName()).toList());
        evidences.add(new Evidence(
                "ev-form-attachment-inventory",
                SourceType.FORM,
                "claim.json#/attachments",
                "Le dossier declare " + claim.attachments().size() + " piece(s) jointe(s), dont "
                        + context.intake().resolvedAttachments().size() + " exploitable(s).",
                1.0,
                inventory));

        long durationMs = (System.nanoTime() - started) / 1_000_000;
        AgentResult.Status status = missing.isEmpty()
                ? AgentResult.Status.OK
                : AgentResult.Status.DEGRADED;
        String detail = missing.isEmpty()
                ? evidences.size() + " champs de formulaire extraits."
                : "Champs absents du formulaire : " + String.join(", ", missing);
        return new AgentResult(name(), modality(), evidences, status, detail, durationMs, 1);
    }
}
