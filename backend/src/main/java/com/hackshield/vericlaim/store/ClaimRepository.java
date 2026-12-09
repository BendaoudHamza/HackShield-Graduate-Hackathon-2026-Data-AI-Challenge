package com.hackshield.vericlaim.store;

import com.hackshield.vericlaim.orchestration.ProcessedClaim;
import java.util.ArrayList;
import java.util.List;
import java.util.Map;
import java.util.Optional;
import java.util.concurrent.ConcurrentHashMap;
import org.springframework.stereotype.Component;

/**
 * Keeps the processed claims of the running instance so the review portal can list and reopen them.
 * In-memory on purpose: the prototype must run with no database, and nothing here is personal data.
 */
@Component
public class ClaimRepository {

    private final Map<String, ProcessedClaim> processed = new ConcurrentHashMap<>();
    private final List<String> order = new ArrayList<>();
    private final Map<String, HumanReview> reviews = new ConcurrentHashMap<>();

    public synchronized void save(ProcessedClaim claim) {
        if (!processed.containsKey(claim.claimId())) {
            order.add(claim.claimId());
        }
        processed.put(claim.claimId(), claim);
    }

    public Optional<ProcessedClaim> find(String claimId) {
        return Optional.ofNullable(processed.get(claimId));
    }

    public synchronized List<ProcessedClaim> findAll() {
        return order.stream().map(processed::get).filter(java.util.Objects::nonNull).toList();
    }

    public void saveReview(HumanReview review) {
        reviews.put(review.claimId(), review);
    }

    public Optional<HumanReview> findReview(String claimId) {
        return Optional.ofNullable(reviews.get(claimId));
    }

    public List<HumanReview> findAllReviews() {
        return List.copyOf(reviews.values());
    }

    public synchronized void clear() {
        processed.clear();
        order.clear();
        reviews.clear();
    }
}
