package com.hackshield.vericlaim.contract;

import com.hackshield.vericlaim.domain.Clause;
import com.hackshield.vericlaim.domain.ClauseFinding;
import com.hackshield.vericlaim.domain.ConsistencyReport;
import com.hackshield.vericlaim.domain.FraudAssessment;
import com.hackshield.vericlaim.domain.FraudRisk;
import com.hackshield.vericlaim.facts.ClaimFacts;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.HashMap;
import java.util.HashSet;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.Set;
import org.springframework.stereotype.Component;

/**
 * Finds the clauses that bear on the file.
 *
 * <p>Retrieval is hybrid and deliberately not an embedding search. A lexical score (an IDF-weighted
 * overlap between the clause wording and a query built from the facts) gives every clause a
 * relevance number, which is what makes the retrieval inspectable. Applicability, however, is
 * decided by explicit predicates, because whether clause C-02 excludes a claim is a matter of
 * contract logic and must not depend on how a sentence happens to be worded. The lexical score
 * ranks and explains; the predicates decide.
 *
 * <p>Working against the EvidenceStore projection only, this component never sees a raw document.
 */
@Component
public class ContractReasoner {

    private static final Set<String> STOP_WORDS = Set.of(
            "the", "is", "and", "or", "a", "an", "of", "to", "in", "on", "for", "from", "by", "with",
            "that", "this", "it", "as", "at", "be", "are", "was", "were", "when", "which", "not",
            "le", "la", "les", "un", "une", "des", "de", "du", "et", "ou", "en", "au", "aux", "pour",
            "par", "avec", "que", "qui", "est", "sont", "sur", "dans", "ne", "pas", "se", "son");

    private final ClauseRepository clauseRepository;

    public ContractReasoner(ClauseRepository clauseRepository) {
        this.clauseRepository = clauseRepository;
    }

    public List<Clause> contract() {
        return clauseRepository.findAll();
    }

    public List<ClauseFinding> reason(ClaimFacts facts, FraudAssessment fraud, ConsistencyReport consistency) {
        List<Clause> clauses = clauseRepository.findAll();
        Map<String, Double> idf = inverseDocumentFrequency(clauses);
        Set<String> query = tokenise(buildQuery(facts));

        List<ClauseFinding> findings = new ArrayList<>();
        for (Clause clause : clauses) {
            double score = lexicalScore(query, clause, idf);
            Applicability applicability = applicabilityOf(clause, facts, fraud, consistency);
            findings.add(new ClauseFinding(
                    clause.clauseId(),
                    clause.title(),
                    round(score),
                    applicability.applicable(),
                    applicability.reason(),
                    applicability.evidence(),
                    clause.snippet(240)));
        }
        // Applicable clauses first, then by retrieval score, so the demo shows the decisive ones on top.
        findings.sort((left, right) -> {
            if (left.applicable() != right.applicable()) {
                return left.applicable() ? -1 : 1;
            }
            return Double.compare(right.retrievalScore(), left.retrievalScore());
        });
        return findings;
    }

    /** The natural-language query is built from the facts, so retrieval is reproducible. */
    private String buildQuery(ClaimFacts facts) {
        StringBuilder builder = new StringBuilder();
        append(builder, facts.incidentType().value());
        append(builder, facts.requiredGuarantee().value());
        append(builder, facts.description().value());
        if (facts.declaredAmountEur().isPresent()) {
            builder.append(" montant amount eligible repair estimate devis ");
        }
        if (facts.deductibleEur().isPresent() && facts.deductibleEur().value() > 0) {
            builder.append(" franchise deductible subtracted ");
        }
        if (!facts.missingRequiredEvidence().isEmpty()) {
            builder.append(" missing evidence preuve manquante description damage ");
        }
        if (facts.isMechanicalFailure()) {
            builder.append(" mechanical failure panne excluded exclusion ");
        }
        if (!facts.unwitnessedMarkers().isEmpty()) {
            builder.append(" contradictions history fraud review ");
        }
        return builder.toString();
    }

    private static void append(StringBuilder builder, String value) {
        if (value != null && !value.isBlank()) {
            builder.append(' ').append(value).append(' ');
        }
    }

    private record Applicability(boolean applicable, String reason, List<String> evidence) {

        static Applicability no(String reason) {
            return new Applicability(false, reason, List.of());
        }

        static Applicability yes(String reason, List<String> evidence) {
            return new Applicability(true, reason, evidence);
        }
    }

    /**
     * Contract logic, one predicate per clause of the synthetic policy. Unknown clause ids fall back
     * to the lexical score alone, so adding a clause to the Markdown never breaks the pipeline; it
     * is retrieved and ranked, simply not treated as decisive until a predicate is written for it.
     */
    private Applicability applicabilityOf(Clause clause, ClaimFacts facts,
                                          FraudAssessment fraud, ConsistencyReport consistency) {
        List<String> evidence = new ArrayList<>();
        switch (clause.clauseId().toUpperCase(Locale.ROOT)) {
            case "C-01" -> {
                if (!facts.isCollision()) {
                    return Applicability.no("Le sinistre declare n'est pas une collision.");
                }
                addIfPresent(evidence, facts.incidentType().evidenceId());
                addIfPresent(evidence, facts.guaranteePresent().evidenceId());
                addIfPresent(evidence, facts.policyActive().evidenceId());
                boolean guarantee = Boolean.TRUE.equals(facts.guaranteePresent().value());
                boolean active = Boolean.TRUE.equals(facts.policyActive().value());
                if (guarantee && active) {
                    return Applicability.yes(
                            "Collision declaree, garantie dommages collision presente et contrat en vigueur "
                                    + "a la date du sinistre.", evidence);
                }
                return Applicability.yes(
                        "Clause des dommages collision examinee : garantie presente=" + guarantee
                                + ", contrat en vigueur=" + active + ".", evidence);
            }
            case "C-02" -> {
                boolean mechanical = facts.isMechanicalFailure();
                boolean guaranteeAbsent = Boolean.FALSE.equals(facts.guaranteePresent().value());
                if (!mechanical && !guaranteeAbsent) {
                    return Applicability.no("Aucune exclusion de ce type n'est en cause.");
                }
                addIfPresent(evidence, facts.incidentType().evidenceId());
                addIfPresent(evidence, facts.guaranteePresent().evidenceId());
                if (mechanical) {
                    return Applicability.yes(
                            "Panne mecanique declaree sans collision assuree : exclusion applicable.", evidence);
                }
                return Applicability.yes(
                        "La garantie requise (" + facts.requiredGuarantee().orElse("inconnue")
                                + ") est absente des garanties souscrites.", evidence);
            }
            case "C-03" -> {
                List<String> missing = facts.missingRequiredEvidence();
                boolean noDescription = !facts.description().isPresent();
                if (missing.isEmpty() && !noDescription && facts.missingAttachmentCount() == 0) {
                    return Applicability.no("Le dossier comporte les preuves attendues.");
                }
                addIfPresent(evidence, "ev-form-attachment-inventory");
                addIfPresent(evidence, facts.description().evidenceId());
                String detail = missing.isEmpty()
                        ? "Description ou pieces jointes incompletes."
                        : "Preuves requises absentes : " + String.join(", ", missing) + ".";
                return Applicability.yes(detail
                        + " Une preuve manquante impose une revue humaine et ne prouve pas la fraude.", evidence);
            }
            case "C-04" -> {
                boolean highRisk = fraud.risk() == FraudRisk.HIGH;
                boolean contradiction = consistency.isMaterialContradiction();
                if (!highRisk && !contradiction) {
                    return Applicability.no("Aucune contradiction materielle ni risque eleve.");
                }
                fraud.signalDetails().forEach(signal -> signal.evidenceRefs().forEach(
                        ref -> addIfPresent(evidence, ref)));
                return Applicability.yes(
                        "Contradictions materielles ou risque de fraude eleve (score " + fraud.score()
                                + ") : revue fraude requise. Un signal n'est pas une preuve de fraude.", evidence);
            }
            case "C-05" -> {
                boolean payable = Boolean.TRUE.equals(facts.guaranteePresent().value())
                        && Boolean.TRUE.equals(facts.policyActive().value());
                if (!payable || !facts.deductibleEur().isPresent()) {
                    return Applicability.no("Aucune indemnisation a calculer a ce stade.");
                }
                addIfPresent(evidence, facts.deductibleEur().evidenceId());
                addIfPresent(evidence, facts.documentedAmountEur().evidenceId());
                return Applicability.yes(
                        "Une franchise de " + facts.deductibleEur().value()
                                + " EUR est deductible du montant eligible en cas d'acceptation.", evidence);
            }
            default -> {
                return Applicability.no("Aucun predicat defini pour cette clause ; "
                        + "retrouvee par similarite lexicale uniquement.");
            }
        }
    }

    private static void addIfPresent(List<String> target, String evidenceId) {
        if (evidenceId != null && !evidenceId.isBlank() && !target.contains(evidenceId)) {
            target.add(evidenceId);
        }
    }

    /** IDF over the clause set, so words common to every clause carry little weight. */
    private Map<String, Double> inverseDocumentFrequency(List<Clause> clauses) {
        Map<String, Integer> documentFrequency = new HashMap<>();
        for (Clause clause : clauses) {
            for (String token : tokenise(clause.title() + " " + clause.text())) {
                documentFrequency.merge(token, 1, Integer::sum);
            }
        }
        int total = Math.max(1, clauses.size());
        Map<String, Double> idf = new HashMap<>();
        documentFrequency.forEach((token, frequency) ->
                idf.put(token, Math.log(1.0 + (double) total / frequency)));
        return idf;
    }

    private double lexicalScore(Set<String> query, Clause clause, Map<String, Double> idf) {
        Set<String> clauseTokens = tokenise(clause.title() + " " + clause.text());
        if (clauseTokens.isEmpty() || query.isEmpty()) {
            return 0.0;
        }
        double matched = 0.0;
        double queryMass = 0.0;
        for (String token : query) {
            double weight = idf.getOrDefault(token, Math.log(2.0));
            queryMass += weight;
            if (clauseTokens.contains(token)) {
                matched += weight;
            }
        }
        return queryMass == 0.0 ? 0.0 : matched / queryMass;
    }

    private Set<String> tokenise(String text) {
        if (text == null) {
            return Set.of();
        }
        String normalised = java.text.Normalizer.normalize(text, java.text.Normalizer.Form.NFD)
                .replaceAll("\\p{M}", "")
                .toLowerCase(Locale.ROOT);
        return new HashSet<>(Arrays.stream(normalised.split("[^a-z0-9]+"))
                .filter(token -> token.length() > 2)
                .filter(token -> !STOP_WORDS.contains(token))
                .toList());
    }

    private static double round(double value) {
        return Math.round(value * 1000.0) / 1000.0;
    }
}
