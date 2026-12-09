package com.hackshield.vericlaim.api;

import com.hackshield.vericlaim.agents.EvidenceAgent;
import com.hackshield.vericlaim.contract.ClauseRepository;
import com.hackshield.vericlaim.domain.Clause;
import com.hackshield.vericlaim.evidence.EvidenceStoreSchemaValidator;
import com.hackshield.vericlaim.fraud.FraudAggregator;
import com.hackshield.vericlaim.fraud.FraudRule;
import com.hackshield.vericlaim.metrics.MetricsService;
import com.hackshield.vericlaim.metrics.MetricsSnapshot;
import io.swagger.v3.oas.annotations.Operation;
import io.swagger.v3.oas.annotations.tags.Tag;
import java.util.List;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RestController;

/** Operational metrics and self-description, so the demo can show what the system is made of. */
@RestController
@RequestMapping("/api")
@Tag(name = "Metrics", description = "Mesures operationnelles et description du systeme")
public class MetricsController {

    private final MetricsService metrics;
    private final FraudAggregator fraudAggregator;
    private final ClauseRepository clauseRepository;
    private final List<EvidenceAgent> agents;
    private final EvidenceStoreSchemaValidator schemaValidator;

    public MetricsController(MetricsService metrics, FraudAggregator fraudAggregator,
                             ClauseRepository clauseRepository, List<EvidenceAgent> agents,
                             EvidenceStoreSchemaValidator schemaValidator) {
        this.metrics = metrics;
        this.fraudAggregator = fraudAggregator;
        this.clauseRepository = clauseRepository;
        this.agents = agents;
        this.schemaValidator = schemaValidator;
    }

    @GetMapping("/metrics")
    @Operation(summary = "Latence, routage, echecs par agent, citations et cout estime")
    public MetricsSnapshot metrics() {
        return metrics.snapshot();
    }

    @PostMapping("/metrics/reset")
    @Operation(summary = "Remet les compteurs a zero avant une campagne de mesure")
    public MetricsSnapshot reset() {
        metrics.reset();
        return metrics.snapshot();
    }

    @GetMapping("/fraud/rules")
    @Operation(summary = "Livre de regles de fraude, avec les poids utilises")
    public List<RuleDescription> fraudRules() {
        return fraudAggregator.ruleBook().stream()
                .map(rule -> new RuleDescription(rule.id(), rule.weight(), rule.description()))
                .toList();
    }

    @GetMapping("/contract/clauses")
    @Operation(summary = "Clauses du contrat telles qu'analysees au demarrage")
    public List<Clause> clauses() {
        return clauseRepository.findAll();
    }

    @GetMapping("/system")
    @Operation(summary = "Agents actifs, analyseur d'images et schema utilise")
    public SystemDescription system() {
        MetricsSnapshot snapshot = metrics.snapshot();
        return new SystemDescription(
                agents.stream().map(agent -> agent.name() + " [" + agent.modality().value() + "]").toList(),
                snapshot.damageAnalyzer(),
                snapshot.llmEnabled(),
                schemaValidator.schemaSource(),
                clauseRepository.contractSource(),
                fraudAggregator.ruleBook().stream().map(FraudRule::id).toList());
    }

    public record RuleDescription(String id, double weight, String description) {
    }

    public record SystemDescription(
            List<String> agents,
            String damageAnalyzer,
            boolean llmEnabled,
            String evidenceStoreSchema,
            String contractSource,
            List<String> fraudRules) {
    }
}
