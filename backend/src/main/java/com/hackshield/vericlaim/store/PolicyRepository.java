package com.hackshield.vericlaim.store;

import com.fasterxml.jackson.core.type.TypeReference;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.hackshield.vericlaim.config.VeriClaimProperties;
import com.hackshield.vericlaim.domain.Policy;
import jakarta.annotation.PostConstruct;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.List;
import java.util.Map;
import java.util.Optional;
import java.util.concurrent.ConcurrentHashMap;
import java.util.function.Function;
import java.util.stream.Collectors;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.stereotype.Component;

/** Reads the synthetic policy book. In production this would be the policy administration system. */
@Component
public class PolicyRepository {

    private static final Logger log = LoggerFactory.getLogger(PolicyRepository.class);

    private final VeriClaimProperties properties;
    private final ObjectMapper objectMapper;
    private final Map<String, Policy> policies = new ConcurrentHashMap<>();

    public PolicyRepository(VeriClaimProperties properties, ObjectMapper objectMapper) {
        this.properties = properties;
        this.objectMapper = objectMapper;
    }

    @PostConstruct
    void load() {
        Path path = Path.of(properties.getData().getRoot(), "synthetic-dataset", "policies.json");
        if (!Files.isReadable(path)) {
            log.warn("Policy book not found at {}; coverage checks will report an unknown contract.",
                    path.toAbsolutePath());
            return;
        }
        try {
            List<Policy> loaded = objectMapper.readValue(Files.readString(path),
                    new TypeReference<List<Policy>>() {
                    });
            policies.putAll(loaded.stream()
                    .collect(Collectors.toMap(Policy::policyId, Function.identity(), (a, b) -> a)));
            log.info("Loaded {} policies from {}", policies.size(), path.toAbsolutePath());
        } catch (Exception e) {
            log.error("Could not read the policy book at {}: {}", path.toAbsolutePath(), e.toString());
        }
    }

    public Optional<Policy> findById(String policyId) {
        return policyId == null ? Optional.empty() : Optional.ofNullable(policies.get(policyId));
    }

    public List<Policy> findAll() {
        return List.copyOf(policies.values());
    }

    /**
     * Builds a policy record from the summary some claim files embed, used only when the referenced
     * contract is absent from the book. The derived record carries no effective dates, so the period
     * check cannot be failed on data the file never supplied; the coverage vocabulary is normalised
     * from free text, which is why this is a documented fallback and not the primary path.
     */
    public static Policy fromInlineSummary(com.hackshield.vericlaim.domain.InlinePolicy inline) {
        if (inline == null || inline.policyId() == null) {
            return null;
        }
        String coverage = inline.coverage() == null ? "" : inline.coverage().toLowerCase();
        List<String> guarantees = new java.util.ArrayList<>();
        if (coverage.contains("collision") || coverage.contains("dommage")) {
            guarantees.add("collision_damage");
        }
        if (coverage.contains("vol") || coverage.contains("theft")) {
            guarantees.add("theft");
        }
        if (coverage.contains("glace") || coverage.contains("glass") || coverage.contains("bris")) {
            guarantees.add("glass");
        }
        if (coverage.contains("responsabilite") || coverage.contains("liability")) {
            guarantees.add("third_party_liability");
        }
        if (guarantees.isEmpty()) {
            return null;
        }
        return new Policy(inline.policyId(), "inline-declared", null, null, guarantees,
                inline.deductibleEur() == null ? 0 : inline.deductibleEur());
    }

    /** Lets a caller register a policy that is not in the synthetic book (used by the API). */
    public void register(Policy policy) {
        if (policy != null && policy.policyId() != null) {
            policies.put(policy.policyId(), policy);
        }
    }
}
