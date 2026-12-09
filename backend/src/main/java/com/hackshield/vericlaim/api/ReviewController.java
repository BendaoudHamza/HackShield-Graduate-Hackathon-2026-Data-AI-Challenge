package com.hackshield.vericlaim.api;

import com.hackshield.vericlaim.domain.CoverageDecision;
import com.hackshield.vericlaim.orchestration.ClaimService;
import com.hackshield.vericlaim.orchestration.ProcessedClaim;
import com.hackshield.vericlaim.store.HumanReview;
import io.swagger.v3.oas.annotations.Operation;
import io.swagger.v3.oas.annotations.tags.Tag;
import jakarta.validation.constraints.NotNull;
import java.util.List;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RestController;

/** The human-review side of the loop: the queue, and the reviewer's verdict. */
@RestController
@RequestMapping("/api/review")
@Tag(name = "Review", description = "File d'attente de revue humaine et arbitrage final")
public class ReviewController {

    private final ClaimService claimService;

    public ReviewController(ClaimService claimService) {
        this.claimService = claimService;
    }

    public record ReviewRequest(
            @NotNull CoverageDecision decision,
            Integer approvedAmountEur,
            String reviewer,
            String rationale) {
    }

    @GetMapping("/queue")
    @Operation(summary = "Dossiers en attente d'un gestionnaire, les revues fraude d'abord")
    public List<ClaimController.ClaimSummary> queue() {
        return claimService.findAll().stream()
                .filter(claim -> claim.decision().route().isHuman())
                .filter(claim -> claimService.findReview(claim.claimId()).isEmpty())
                .sorted((left, right) -> Double.compare(
                        right.decision().fraudScore(), left.decision().fraudScore()))
                .map(ClaimController.ClaimSummary::of)
                .toList();
    }

    @PostMapping("/{claimId}")
    @Operation(summary = "Enregistre la decision d'un gestionnaire sur un dossier route")
    public HumanReview review(@PathVariable String claimId, @RequestBody ReviewRequest request) {
        return claimService.review(claimId, request.decision(), request.approvedAmountEur(),
                request.reviewer() == null ? "unknown" : request.reviewer(),
                request.rationale());
    }

    @GetMapping
    @Operation(summary = "Liste les revues humaines enregistrees")
    public List<HumanReview> all() {
        return claimService.findAllReviews();
    }

    @GetMapping("/{claimId}")
    @Operation(summary = "Renvoie la revue humaine d'un dossier si elle existe")
    public HumanReview byClaim(@PathVariable String claimId) {
        return claimService.findReview(claimId)
                .orElseThrow(() -> new java.util.NoSuchElementException(
                        "Aucune revue enregistree pour " + claimId));
    }

    /** Agreement rate between the machine and the reviewers, for the report. */
    @GetMapping("/agreement")
    @Operation(summary = "Taux d'accord entre la decision automatique et la revue humaine")
    public AgreementReport agreement() {
        List<HumanReview> reviews = claimService.findAllReviews();
        long agreed = reviews.stream().filter(HumanReview::agreesWithMachine).count();
        List<ProcessedClaim> all = claimService.findAll();
        return new AgreementReport(reviews.size(), agreed,
                reviews.isEmpty() ? 0.0
                        : Math.round((double) agreed / reviews.size() * 1000.0) / 1000.0,
                all.size());
    }

    public record AgreementReport(int reviewed, long agreements, double agreementRate, int totalClaims) {
    }
}
