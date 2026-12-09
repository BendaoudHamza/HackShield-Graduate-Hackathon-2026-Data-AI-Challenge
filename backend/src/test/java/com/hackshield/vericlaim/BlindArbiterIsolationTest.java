package com.hackshield.vericlaim;

import static org.assertj.core.api.Assertions.assertThat;

import com.fasterxml.jackson.databind.ObjectMapper;
import com.hackshield.vericlaim.arbiter.BlindArbiter;
import com.hackshield.vericlaim.consistency.ConsistencyAuditor;
import com.hackshield.vericlaim.contract.ContractReasoner;
import com.hackshield.vericlaim.domain.ClaimDecision;
import com.hackshield.vericlaim.domain.ClaimSubmission;
import com.hackshield.vericlaim.domain.ClauseFinding;
import com.hackshield.vericlaim.domain.ConsistencyReport;
import com.hackshield.vericlaim.domain.EvidenceStore;
import com.hackshield.vericlaim.domain.FraudAssessment;
import com.hackshield.vericlaim.facts.ClaimFacts;
import com.hackshield.vericlaim.facts.FactProjector;
import com.hackshield.vericlaim.fraud.FraudAggregator;
import com.hackshield.vericlaim.orchestration.ClaimService;
import com.hackshield.vericlaim.orchestration.ProcessedClaim;
import com.hackshield.vericlaim.store.SyntheticCaseRepository;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.Comparator;
import java.util.List;
import java.util.stream.Stream;
import org.junit.jupiter.api.DisplayName;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.io.TempDir;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.context.SpringBootTest;

/**
 * The test ARCHITECTURE.md prescribes: run the arbiter with the raw pieces unavailable.
 *
 * <p>The claim is first processed from a throwaway copy of the data, so the files can be destroyed
 * afterwards without touching the repository. Every attachment is then deleted and the decision is
 * recomputed from the retained EvidenceStore alone. An arbiter that secretly reopened a file would
 * now fail or change its answer; this one returns the identical verdict, amount and citations.
 */
@SpringBootTest
class BlindArbiterIsolationTest {

    @Autowired
    private ClaimService claimService;

    @Autowired
    private SyntheticCaseRepository syntheticCases;

    @Autowired
    private FactProjector factProjector;

    @Autowired
    private ConsistencyAuditor consistencyAuditor;

    @Autowired
    private FraudAggregator fraudAggregator;

    @Autowired
    private ContractReasoner contractReasoner;

    @Autowired
    private BlindArbiter arbiter;

    @Autowired
    private ObjectMapper objectMapper;

    @Test
    @DisplayName("The decision is unchanged after every attachment is deleted")
    void arbiterDecidesWithoutTheRawPieces(@TempDir Path sandbox) throws Exception {
        // 1. Copy the data into a sandbox so the originals are never at risk.
        Path dataRoot = Path.of("../data").toAbsolutePath().normalize();
        copyTree(dataRoot, sandbox);
        Path sandboxSynthetic = sandbox.resolve("synthetic-dataset");

        ClaimSubmission submission = syntheticCases.findClaim("CLM-SYN-001").orElseThrow();
        ProcessedClaim processed = claimService.submit(submission, sandboxSynthetic);
        ClaimDecision original = processed.decision();
        EvidenceStore store = processed.evidenceStore();

        assertThat(original.decision().value()).isEqualTo("covered");
        assertThat(original.eligibleAmountEur()).isEqualTo(1550);

        // 2. Destroy every raw piece the agents read.
        Path sandboxSample = sandbox.resolve("sample-claim");
        deleteTree(sandboxSample);
        assertThat(Files.exists(sandboxSample)).isFalse();

        // 3. Re-derive the whole downstream chain from the EvidenceStore alone.
        ClaimFacts facts = factProjector.project(store);
        ConsistencyReport consistency = consistencyAuditor.audit(facts);
        FraudAssessment fraud = fraudAggregator.assess(facts, consistency);
        EvidenceStore rebuilt = store.withConsistency(consistency).withFraud(fraud);
        List<ClauseFinding> findings = contractReasoner.reason(facts, fraud, consistency);
        ClaimDecision blind = arbiter.decide(rebuilt, findings);

        assertThat(blind.decision()).isEqualTo(original.decision());
        assertThat(blind.route()).isEqualTo(original.route());
        assertThat(blind.eligibleAmountEur()).isEqualTo(original.eligibleAmountEur());
        assertThat(blind.deductibleAppliedEur()).isEqualTo(original.deductibleAppliedEur());
        assertThat(blind.fraudScore()).isEqualTo(original.fraudScore());
        assertThat(blind.confidence()).isEqualTo(original.confidence());
        assertThat(blind.citations()).containsExactlyElementsOf(original.citations());
    }

    @Test
    @DisplayName("The EvidenceStore carries no resolvable filesystem location")
    void evidenceStoreLeaksNoPaths() throws Exception {
        ProcessedClaim processed = claimService.runSyntheticCase("CLM-SYN-001");
        String serialised = objectMapper.writeValueAsString(processed.evidenceStore());

        // source_ref names the piece it came from, which a reviewer needs, but the store must not
        // hand the arbiter anything it could open.
        String absoluteDataRoot = Path.of("../data").toAbsolutePath().normalize().toString();
        assertThat(serialised).doesNotContain(absoluteDataRoot);
        assertThat(serialised).doesNotContain("/home/");
        assertThat(serialised).doesNotContain("../");

        // The store survives a round trip, which is what lets the arbiter run in another process.
        EvidenceStore roundTripped = objectMapper.readValue(serialised, EvidenceStore.class);
        assertThat(roundTripped.evidences()).hasSameSizeAs(processed.evidenceStore().evidences());
        assertThat(roundTripped.claimId()).isEqualTo("CLM-SYN-001");

        ClaimFacts facts = factProjector.project(roundTripped);
        ConsistencyReport consistency = consistencyAuditor.audit(facts);
        FraudAssessment fraud = fraudAggregator.assess(facts, consistency);
        ClaimDecision fromJson = arbiter.decide(
                roundTripped.withConsistency(consistency).withFraud(fraud),
                contractReasoner.reason(facts, fraud, consistency));

        assertThat(fromJson.decision()).isEqualTo(processed.decision().decision());
        assertThat(fromJson.eligibleAmountEur()).isEqualTo(processed.decision().eligibleAmountEur());
    }

    private static void copyTree(Path source, Path target) throws Exception {
        try (Stream<Path> paths = Files.walk(source)) {
            for (Path path : paths.toList()) {
                Path destination = target.resolve(source.relativize(path).toString());
                if (Files.isDirectory(path)) {
                    Files.createDirectories(destination);
                } else {
                    Files.createDirectories(destination.getParent());
                    Files.copy(path, destination);
                }
            }
        }
    }

    private static void deleteTree(Path root) throws Exception {
        if (!Files.exists(root)) {
            return;
        }
        try (Stream<Path> paths = Files.walk(root)) {
            paths.sorted(Comparator.reverseOrder()).forEach(path -> {
                try {
                    Files.delete(path);
                } catch (Exception e) {
                    throw new IllegalStateException(e);
                }
            });
        }
    }
}
