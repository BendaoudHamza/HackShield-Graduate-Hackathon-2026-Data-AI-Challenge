package com.hackshield.vericlaim.agents;

import static org.assertj.core.api.Assertions.assertThat;

import com.hackshield.vericlaim.domain.ClaimDecision;
import com.hackshield.vericlaim.domain.ConsistencyReport;
import com.hackshield.vericlaim.domain.CoverageDecision;
import com.hackshield.vericlaim.domain.Evidence;
import com.hackshield.vericlaim.domain.EvidenceStore;
import com.hackshield.vericlaim.domain.FraudAssessment;
import com.hackshield.vericlaim.domain.FraudRisk;
import com.hackshield.vericlaim.domain.Route;
import com.hackshield.vericlaim.domain.SourceType;
import com.hackshield.vericlaim.evidence.CitationCheck;
import com.hackshield.vericlaim.evidence.CitationValidator;
import com.hackshield.vericlaim.domain.Clause;
import java.util.List;
import java.util.Map;
import org.junit.jupiter.api.DisplayName;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.params.ParameterizedTest;
import org.junit.jupiter.params.provider.CsvSource;

/** Extraction and the citation guard, tested without a Spring context. */
class ExtractionAndCitationTest {

    @ParameterizedTest
    @DisplayName("Amounts parse across European and Anglo-Saxon number formats")
    @CsvSource({
            "1850, 1850",
            "'1 850', 1850",
            "'1.850,00', 1850",
            "'1,850.00', 1850",
            "'12 345', 12345",
            "'0', 0"
    })
    void parsesAmountFormats(String raw, int expected) {
        assertThat(DocumentAgent.parseAmount(raw)).isEqualTo(expected);
    }

    @Test
    @DisplayName("Unparseable amounts return null rather than a wrong number")
    void refusesUnparseableAmounts() {
        assertThat(DocumentAgent.parseAmount("")).isNull();
        assertThat(DocumentAgent.parseAmount("   ")).isNull();
        assertThat(DocumentAgent.parseAmount(null)).isNull();
    }

    @Test
    @DisplayName("Evidence identifiers always satisfy the schema pattern")
    void buildsSchemaCompliantIdentifiers() {
        assertThat(Slugs.evidenceId("pdf", "estimate", "amount")).isEqualTo("ev-pdf-estimate-amount");
        assertThat(Slugs.baseName("damage-left-side.svg")).isEqualTo("damage-left-side");
        // Accents and punctuation from free-text zones must not break the pattern.
        assertThat(Slugs.evidenceId("image", "portiere avant gauche", "damage"))
                .matches(Evidence.ID_PATTERN.pattern());
        assertThat(Slugs.evidenceId("image", "Aile AVANT (gauche)!", "damage"))
                .matches(Evidence.ID_PATTERN.pattern());
    }

    @Test
    @DisplayName("A citation pointing at nothing invalidates the decision")
    void rejectsUnknownCitations() {
        CitationValidator validator = new CitationValidator();
        EvidenceStore store = storeWith(new Evidence("ev-form-declared-amount", SourceType.FORM,
                "claim.json", "Montant declare 1000 EUR.", 1.0, Map.of("amount_eur", 1000)));
        List<Clause> clauses = List.of(new Clause("C-01", "Collision damage", "Collision is covered."));

        ClaimDecision decision = decisionCiting(List.of("ev-form-declared-amount", "C-01", "ev-invented"));
        CitationCheck check = validator.validate(decision, store, clauses);

        assertThat(check.valid()).isFalse();
        assertThat(check.unknown()).containsExactly("ev-invented");
        assertThat(check.checked()).isEqualTo(3);
        assertThat(check.validityRate()).isCloseTo(2.0 / 3.0, org.assertj.core.data.Offset.offset(0.001));
    }

    @Test
    @DisplayName("A decision citing only existing evidence and clauses is valid")
    void acceptsResolvableCitations() {
        CitationValidator validator = new CitationValidator();
        EvidenceStore store = storeWith(new Evidence("ev-pdf-estimate-amount", SourceType.PDF,
                "repair-estimate.txt", "Devis de 1850 EUR.", 0.99, Map.of("amount_eur", 1850)));
        List<Clause> clauses = List.of(new Clause("C-05", "Deductible", "The deductible is subtracted."));

        CitationCheck check = validator.validate(
                decisionCiting(List.of("ev-pdf-estimate-amount", "C-05")), store, clauses);

        assertThat(check.valid()).isTrue();
        assertThat(check.unknown()).isEmpty();
        assertThat(check.validityRate()).isEqualTo(1.0);
    }

    @Test
    @DisplayName("A decision with no citation at all is invalid")
    void rejectsUncitedDecisions() {
        CitationValidator validator = new CitationValidator();
        CitationCheck check = validator.validate(decisionCiting(List.of()),
                storeWith(), List.of());

        assertThat(check.valid()).isFalse();
    }

    @Test
    @DisplayName("Unresolvable citations are dropped when a decision is withdrawn")
    void keepsOnlyResolvableCitations() {
        CitationValidator validator = new CitationValidator();
        EvidenceStore store = storeWith(new Evidence("ev-form-incident-date", SourceType.FORM,
                "claim.json", "Date 2026-11-17.", 1.0, Map.of("incident_date", "2026-11-17")));
        List<Clause> clauses = List.of(new Clause("C-03", "Evidence requirement", "Evidence is required."));

        List<String> kept = validator.keepResolvable(
                List.of("ev-form-incident-date", "ev-ghost", "C-03", "C-99"), store, clauses);

        assertThat(kept).containsExactly("ev-form-incident-date", "C-03");
    }

    @Test
    @DisplayName("The evidence record itself refuses a malformed identifier or confidence")
    void evidenceEnforcesItsOwnContract() {
        org.assertj.core.api.Assertions.assertThatThrownBy(() -> new Evidence(
                        "bad-id", SourceType.FORM, "claim.json", "x", 1.0, Map.of()))
                .isInstanceOf(IllegalArgumentException.class)
                .hasMessageContaining("evidence_id");

        org.assertj.core.api.Assertions.assertThatThrownBy(() -> new Evidence(
                        "ev-ok", SourceType.FORM, "claim.json", "x", 1.4, Map.of()))
                .isInstanceOf(IllegalArgumentException.class)
                .hasMessageContaining("confidence");

        org.assertj.core.api.Assertions.assertThatThrownBy(() -> new Evidence(
                        "ev-ok", SourceType.FORM, "claim.json", "  ", 1.0, Map.of()))
                .isInstanceOf(IllegalArgumentException.class)
                .hasMessageContaining("claim");
    }

    private static EvidenceStore storeWith(Evidence... evidences) {
        return new EvidenceStore("CLM-TEST", "auto", List.of(evidences),
                new FraudAssessment(0.1, List.of(), List.of(), FraudRisk.LOW, true, null),
                ConsistencyReport.consistent());
    }

    private static ClaimDecision decisionCiting(List<String> citations) {
        return new ClaimDecision("CLM-TEST", CoverageDecision.COVERED, Route.AUTOMATIC, 0.1,
                FraudRisk.LOW, List.of(), 1550, 300, citations, 0.9, false, "x",
                List.of(), List.of(), null, null);
    }

    @Test
    @DisplayName("Incident type inference reads the description and refuses to guess without one")
    void infersIncidentTypeOnlyWhenSupported() {
        assertThat(IncidentTypeResolver.infer(claimDescribing("   "))).isNull();
        assertThat(IncidentTypeResolver.infer(claimDescribing("Le vehicule a subi un choc lateral.")))
                .isEqualTo("collision");
        assertThat(IncidentTypeResolver.infer(claimDescribing("Panne moteur sans collision.")))
                .isEqualTo("mechanical_failure");
        assertThat(IncidentTypeResolver.infer(claimDescribing("Bris de glace sur le pare-brise.")))
                .isEqualTo("glass");
        // A description that says nothing about the nature of the event must not be forced into a class.
        assertThat(IncidentTypeResolver.infer(claimDescribing("Dossier transmis par courrier."))).isNull();
    }

    private static com.hackshield.vericlaim.domain.ClaimSubmission claimDescribing(String description) {
        return new com.hackshield.vericlaim.domain.ClaimSubmission(
                "CLM-TEST", "auto", "POL", null,
                new com.hackshield.vericlaim.domain.Incident(null, null, description, null, null),
                null, List.of(), null, null);
    }
}
