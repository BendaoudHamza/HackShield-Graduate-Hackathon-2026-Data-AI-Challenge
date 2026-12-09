package com.hackshield.vericlaim.orchestration;

import com.hackshield.vericlaim.domain.ClaimSubmission;
import com.hackshield.vericlaim.domain.CoverageDecision;
import com.hackshield.vericlaim.store.ClaimRepository;
import com.hackshield.vericlaim.store.HumanReview;
import com.hackshield.vericlaim.store.SyntheticCaseRepository;
import java.nio.file.Path;
import java.time.OffsetDateTime;
import java.util.List;
import java.util.NoSuchElementException;
import java.util.Optional;
import org.springframework.stereotype.Service;

/** Application service: resolves where a claim's files live, runs the pipeline, stores the result. */
@Service
public class ClaimService {

    private final ClaimOrchestrator orchestrator;
    private final ClaimRepository claimRepository;
    private final SyntheticCaseRepository syntheticCases;

    public ClaimService(ClaimOrchestrator orchestrator, ClaimRepository claimRepository,
                        SyntheticCaseRepository syntheticCases) {
        this.orchestrator = orchestrator;
        this.claimRepository = claimRepository;
        this.syntheticCases = syntheticCases;
    }

    /** Processes a claim submitted over the API; attachment paths resolve against the synthetic data. */
    public ProcessedClaim submit(ClaimSubmission submission) {
        return submit(submission, syntheticCases.syntheticDir());
    }

    public ProcessedClaim submit(ClaimSubmission submission, Path claimRoot) {
        ProcessedClaim processed = orchestrator.process(submission, claimRoot);
        claimRepository.save(processed);
        return processed;
    }

    public ProcessedClaim runSyntheticCase(String claimId) {
        ClaimSubmission submission = syntheticCases.findClaim(claimId)
                .orElseThrow(() -> new NoSuchElementException("Cas synthetique inconnu : " + claimId));
        return submit(submission, syntheticCases.syntheticDir());
    }

    public List<ProcessedClaim> runAllSyntheticCases() {
        return syntheticCases.claims().stream()
                .map(claim -> submit(claim, syntheticCases.syntheticDir()))
                .toList();
    }

    public ProcessedClaim runSampleClaim() {
        ClaimSubmission submission = syntheticCases.sampleClaim()
                .orElseThrow(() -> new NoSuchElementException(
                        "Le dossier de demonstration data/sample-claim/claim.json est introuvable."));
        return submit(submission, syntheticCases.sampleClaimDir());
    }

    public Optional<ProcessedClaim> find(String claimId) {
        return claimRepository.find(claimId);
    }

    public List<ProcessedClaim> findAll() {
        return claimRepository.findAll();
    }

    /** Records a reviewer's verdict on a routed claim. */
    public HumanReview review(String claimId, CoverageDecision humanDecision, Integer approvedAmount,
                              String reviewer, String rationale) {
        ProcessedClaim processed = claimRepository.find(claimId)
                .orElseThrow(() -> new NoSuchElementException("Dossier inconnu : " + claimId));
        CoverageDecision machineDecision = processed.decision().decision();
        HumanReview review = new HumanReview(claimId, humanDecision, approvedAmount, reviewer,
                rationale, OffsetDateTime.now(), machineDecision,
                machineDecision == humanDecision);
        claimRepository.saveReview(review);
        return review;
    }

    public Optional<HumanReview> findReview(String claimId) {
        return claimRepository.findReview(claimId);
    }

    public List<HumanReview> findAllReviews() {
        return claimRepository.findAllReviews();
    }
}
