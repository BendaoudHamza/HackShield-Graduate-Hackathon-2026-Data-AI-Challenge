package com.hackshield.vericlaim.facts;

import com.hackshield.vericlaim.ai.DamageSeverity;
import com.hackshield.vericlaim.domain.Evidence;
import com.hackshield.vericlaim.domain.EvidenceStore;
import com.hackshield.vericlaim.domain.SourceType;
import com.hackshield.vericlaim.facts.ClaimFacts.Fact;
import java.time.LocalDate;
import java.time.format.DateTimeParseException;
import java.util.ArrayList;
import java.util.List;
import java.util.Optional;
import org.springframework.stereotype.Component;

/**
 * Builds a {@link ClaimFacts} from an EvidenceStore and nothing else.
 *
 * <p>Deliberately total: any attribute that is absent or of an unexpected type becomes an absent
 * fact rather than an exception, because a malformed agent output must degrade the claim to review
 * instead of failing the request.
 */
@Component
public class FactProjector {

    public ClaimFacts project(EvidenceStore store) {
        List<Evidence> images = store.byModality(SourceType.IMAGE);
        List<Evidence> documents = store.byModality(SourceType.PDF);

        Fact<LocalDate> incidentDate = dateFact(store, "ev-form-incident-date", "incident_date");
        Fact<String> incidentType = stringFact(store, "ev-form-incident-type", "incident_type");
        Fact<String> requiredGuarantee = stringFact(store, "ev-form-incident-type", "required_guarantee");
        Fact<String> description = stringFact(store, "ev-form-incident-description", "description");
        Fact<Integer> declaredAmount = intFact(store, "ev-form-declared-amount", "amount_eur");

        List<String> markers = store.byId("ev-form-incident-description")
                .map(e -> e.attributes().get("unwitnessed_markers"))
                .filter(List.class::isInstance)
                .map(raw -> ((List<?>) raw).stream().map(String::valueOf).toList())
                .orElse(List.of());

        // The documented amount is whichever PDF evidence carries an amount.
        Optional<Evidence> amountDoc = documents.stream()
                .filter(e -> e.numericAttribute("amount_eur") != null)
                .findFirst();
        Fact<Integer> documentedAmount = amountDoc
                .map(e -> new Fact<>(Integer.valueOf(e.numericAttribute("amount_eur").intValue()),
                        e.evidenceId()))
                .orElseGet(Fact::absent);

        Optional<Evidence> dateDoc = documents.stream()
                .filter(e -> e.stringAttribute("document_date") != null)
                .findFirst();
        Fact<LocalDate> documentDate = dateDoc
                .map(e -> new Fact<>(parseDate(e.stringAttribute("document_date")), e.evidenceId()))
                .filter(Fact::isPresent)
                .orElseGet(Fact::absent);

        Optional<Evidence> zoneDoc = documents.stream()
                .filter(e -> e.stringAttribute("zone") != null)
                .findFirst();
        Fact<String> documentZone = zoneDoc
                .map(e -> new Fact<>(e.stringAttribute("zone"), e.evidenceId()))
                .orElseGet(Fact::absent);

        Fact<Boolean> guaranteePresent =
                boolFact(store, "ev-policy-coverage-status", "guarantee_present");
        Fact<Boolean> policyActive = boolFact(store, "ev-policy-period", "active_at_incident");
        Fact<Integer> deductible = intFact(store, "ev-policy-deductible", "deductible_eur");
        Fact<Long> daysSinceEffective = longFact(store, "ev-policy-period", "days_since_effective");
        boolean policyFound = store.byId("ev-policy-not-found").isEmpty()
                && store.byId("ev-policy-coverage-status").isPresent();

        // Worst severity across the images drives the damage/amount plausibility checks.
        DamageSeverity worst = DamageSeverity.UNKNOWN;
        String worstEvidenceId = null;
        List<String> damagedZones = new ArrayList<>();
        boolean anyShowsDamage = false;
        for (Evidence image : images) {
            DamageSeverity severity = DamageSeverity.from(image.stringAttribute("severity"));
            if (Boolean.TRUE.equals(image.attribute("shows_damage", Boolean.class))) {
                anyShowsDamage = true;
                String zone = image.stringAttribute("zone");
                if (zone != null) {
                    damagedZones.add(zone);
                }
            }
            if (severity.magnitude() > worst.magnitude()) {
                worst = severity;
                worstEvidenceId = image.evidenceId();
            }
        }
        Fact<DamageSeverity> maxSeverity = images.isEmpty()
                ? Fact.absent()
                : new Fact<>(worst, worstEvidenceId);

        Evidence inventory = store.byId("ev-form-attachment-inventory").orElse(null);
        int declaredCount = inventory == null ? 0 : intOf(inventory, "declared_count");
        int readableCount = inventory == null ? 0 : intOf(inventory, "readable_count");
        int missingCount = inventory == null ? 0 : intOf(inventory, "missing_count");
        List<String> missingNames = inventory == null ? List.of()
                : Optional.ofNullable(inventory.attributes().get("missing_files"))
                        .filter(List.class::isInstance)
                        .map(raw -> ((List<?>) raw).stream().map(String::valueOf).toList())
                        .orElse(List.of());

        return new ClaimFacts(
                store.claimId(),
                incidentDate,
                incidentType,
                requiredGuarantee,
                description,
                markers,
                declaredAmount,
                documentedAmount,
                documentDate,
                documentZone,
                guaranteePresent,
                policyActive,
                deductible,
                daysSinceEffective,
                policyFound,
                !images.isEmpty(),
                !documents.isEmpty(),
                maxSeverity,
                damagedZones,
                anyShowsDamage,
                declaredCount,
                readableCount,
                missingCount,
                missingNames);
    }

    private static int intOf(Evidence evidence, String key) {
        Double value = evidence.numericAttribute(key);
        return value == null ? 0 : value.intValue();
    }

    private Fact<String> stringFact(EvidenceStore store, String evidenceId, String key) {
        return store.byId(evidenceId)
                .map(e -> new Fact<>(e.stringAttribute(key), e.evidenceId()))
                .filter(Fact::isPresent)
                .orElseGet(Fact::absent);
    }

    private Fact<Integer> intFact(EvidenceStore store, String evidenceId, String key) {
        return store.byId(evidenceId)
                .map(e -> {
                    Double value = e.numericAttribute(key);
                    return value == null
                            ? ClaimFacts.Fact.<Integer>absent()
                            : new Fact<>(Integer.valueOf(value.intValue()), e.evidenceId());
                })
                .orElseGet(Fact::absent);
    }

    private Fact<Long> longFact(EvidenceStore store, String evidenceId, String key) {
        return store.byId(evidenceId)
                .map(e -> {
                    Double value = e.numericAttribute(key);
                    return value == null
                            ? ClaimFacts.Fact.<Long>absent()
                            : new Fact<>(Long.valueOf(value.longValue()), e.evidenceId());
                })
                .orElseGet(Fact::absent);
    }

    private Fact<Boolean> boolFact(EvidenceStore store, String evidenceId, String key) {
        return store.byId(evidenceId)
                .map(e -> {
                    Boolean value = e.attribute(key, Boolean.class);
                    return value == null
                            ? ClaimFacts.Fact.<Boolean>absent()
                            : new Fact<>(value, e.evidenceId());
                })
                .orElseGet(Fact::absent);
    }

    private Fact<LocalDate> dateFact(EvidenceStore store, String evidenceId, String key) {
        return store.byId(evidenceId)
                .map(e -> {
                    LocalDate parsed = parseDate(e.stringAttribute(key));
                    return parsed == null
                            ? ClaimFacts.Fact.<LocalDate>absent()
                            : new Fact<>(parsed, e.evidenceId());
                })
                .orElseGet(Fact::absent);
    }

    private static LocalDate parseDate(String raw) {
        if (raw == null || raw.isBlank()) {
            return null;
        }
        try {
            return LocalDate.parse(raw.trim());
        } catch (DateTimeParseException e) {
            return null;
        }
    }
}
