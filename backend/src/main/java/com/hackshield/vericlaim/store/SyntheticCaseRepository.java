package com.hackshield.vericlaim.store;

import com.fasterxml.jackson.core.type.TypeReference;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.hackshield.vericlaim.config.VeriClaimProperties;
import com.hackshield.vericlaim.domain.ClaimSubmission;
import jakarta.annotation.PostConstruct;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.List;
import java.util.Map;
import java.util.Optional;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.stereotype.Component;

/**
 * Loads the four supplied synthetic cases and their expected outcomes.
 *
 * <p>The expected outcomes are read from the starter kit and never from a copy inside the test
 * sources, so the suite is measuring the solution against the organisers' file rather than against
 * our own restatement of it.
 */
@Component
public class SyntheticCaseRepository {

    private static final Logger log = LoggerFactory.getLogger(SyntheticCaseRepository.class);

    private final VeriClaimProperties properties;
    private final ObjectMapper objectMapper;
    private final List<ClaimSubmission> claims = new ArrayList<>();
    private final List<ExpectedResult> expected = new ArrayList<>();

    public SyntheticCaseRepository(VeriClaimProperties properties, ObjectMapper objectMapper) {
        this.properties = properties;
        this.objectMapper = objectMapper;
    }

    /** The organisers' expected outcome for one case. */
    public record ExpectedResult(
            String claimId,
            String coverageDecision,
            String route,
            String fraudRisk,
            List<String> requiredCitations) {

        public ExpectedResult {
            requiredCitations = requiredCitations == null ? List.of() : List.copyOf(requiredCitations);
        }
    }

    @PostConstruct
    void load() {
        Path claimsPath = syntheticDir().resolve("claims.json");
        Path expectedPath = syntheticDir().resolve("expected-results.json");
        try {
            if (Files.isReadable(claimsPath)) {
                claims.addAll(objectMapper.readValue(Files.readString(claimsPath),
                        new TypeReference<List<ClaimSubmission>>() {
                        }));
                log.info("Loaded {} synthetic claims from {}", claims.size(), claimsPath.toAbsolutePath());
            } else {
                log.warn("Synthetic claims not readable at {}", claimsPath.toAbsolutePath());
            }
            if (Files.isReadable(expectedPath)) {
                List<Map<String, Object>> raw = objectMapper.readValue(Files.readString(expectedPath),
                        new TypeReference<List<Map<String, Object>>>() {
                        });
                for (Map<String, Object> entry : raw) {
                    expected.add(new ExpectedResult(
                            str(entry.get("claim_id")),
                            str(entry.get("coverage_decision")),
                            str(entry.get("route")),
                            str(entry.get("fraud_risk")),
                            entry.get("required_citations") instanceof List<?> list
                                    ? list.stream().map(String::valueOf).toList()
                                    : List.of()));
                }
                log.info("Loaded {} expected results from {}", expected.size(), expectedPath.toAbsolutePath());
            } else {
                log.warn("Expected results not readable at {}", expectedPath.toAbsolutePath());
            }
        } catch (Exception e) {
            log.error("Could not load the synthetic dataset: {}", e.toString());
        }
    }

    private static String str(Object value) {
        return value == null ? null : String.valueOf(value);
    }

    public Path syntheticDir() {
        return Path.of(properties.getData().getRoot(), "synthetic-dataset").toAbsolutePath();
    }

    public Path sampleClaimDir() {
        return Path.of(properties.getData().getRoot(), "sample-claim").toAbsolutePath();
    }

    public List<ClaimSubmission> claims() {
        return List.copyOf(claims);
    }

    public List<ExpectedResult> expectedResults() {
        return List.copyOf(expected);
    }

    public Optional<ClaimSubmission> findClaim(String claimId) {
        return claims.stream().filter(c -> claimId.equals(c.claimId())).findFirst();
    }

    public Optional<ExpectedResult> findExpected(String claimId) {
        return expected.stream().filter(e -> claimId.equals(e.claimId())).findFirst();
    }

    /** The demonstration claim in data/sample-claim. */
    public Optional<ClaimSubmission> sampleClaim() {
        Path path = sampleClaimDir().resolve("claim.json");
        if (!Files.isReadable(path)) {
            return Optional.empty();
        }
        try {
            return Optional.of(objectMapper.readValue(Files.readString(path), ClaimSubmission.class));
        } catch (Exception e) {
            log.error("Could not read the sample claim at {}: {}", path, e.toString());
            return Optional.empty();
        }
    }
}
