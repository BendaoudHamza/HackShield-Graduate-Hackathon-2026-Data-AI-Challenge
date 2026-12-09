package com.hackshield.vericlaim.metrics;

import com.hackshield.vericlaim.agents.AgentResult;
import com.hackshield.vericlaim.domain.ClaimDecision;
import com.hackshield.vericlaim.evidence.CitationCheck;
import java.util.ArrayList;
import java.util.Collections;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.concurrent.ConcurrentHashMap;
import java.util.concurrent.atomic.AtomicLong;
import java.util.concurrent.atomic.DoubleAdder;
import org.springframework.stereotype.Service;

/**
 * In-memory measurement of the running system.
 *
 * <p>Everything RESULTS_EXPECTATIONS.md asks to be measurable is counted here as claims are
 * processed, rather than reconstructed afterwards from logs. Latency percentiles are computed from
 * the retained samples; the sample list is capped so a long demo cannot exhaust memory.
 */
@Service
public class MetricsService {

    private static final int MAX_SAMPLES = 10_000;

    private final AtomicLong claimsProcessed = new AtomicLong();
    private final List<Long> latencies = Collections.synchronizedList(new ArrayList<>());
    private final Map<String, AtomicLong> decisions = new ConcurrentHashMap<>();
    private final Map<String, AtomicLong> routes = new ConcurrentHashMap<>();
    private final Map<String, AtomicLong> agentInvocations = new ConcurrentHashMap<>();
    private final Map<String, AtomicLong> agentFailures = new ConcurrentHashMap<>();
    private final AtomicLong schemaViolations = new AtomicLong();
    private final AtomicLong regenerations = new AtomicLong();
    private final AtomicLong citationsChecked = new AtomicLong();
    private final AtomicLong citationsUnresolved = new AtomicLong();
    private final AtomicLong citationsUnsupported = new AtomicLong();
    private final AtomicLong decisionsWithoutValidCitation = new AtomicLong();
    private final DoubleAdder estimatedCost = new DoubleAdder();

    private volatile String damageAnalyzer = "unknown";
    private volatile boolean llmEnabled;

    public void recordClaim(ClaimDecision decision, long durationMs, double costEur) {
        claimsProcessed.incrementAndGet();
        synchronized (latencies) {
            if (latencies.size() < MAX_SAMPLES) {
                latencies.add(durationMs);
            }
        }
        decisions.computeIfAbsent(decision.decision().value(), key -> new AtomicLong()).incrementAndGet();
        routes.computeIfAbsent(decision.route().value(), key -> new AtomicLong()).incrementAndGet();
        estimatedCost.add(costEur);
    }

    public void recordAgent(AgentResult result) {
        agentInvocations.computeIfAbsent(result.agentName(), key -> new AtomicLong()).incrementAndGet();
        if (result.status() == AgentResult.Status.FAILED
                || result.status() == AgentResult.Status.LOW_QUALITY) {
            agentFailures.computeIfAbsent(result.agentName(), key -> new AtomicLong()).incrementAndGet();
        }
    }

    public void recordSchemaViolations(int count) {
        if (count > 0) {
            schemaViolations.addAndGet(count);
        }
    }

    public void recordRegeneration() {
        regenerations.incrementAndGet();
    }

    public void recordCitations(CitationCheck check) {
        citationsChecked.addAndGet(check.checked());
        citationsUnresolved.addAndGet(check.unknown().size());
        citationsUnsupported.addAndGet(check.unsupported().size());
        if (!check.valid()) {
            decisionsWithoutValidCitation.incrementAndGet();
        }
    }

    public void describeRuntime(String analyzerName, boolean llm) {
        this.damageAnalyzer = analyzerName;
        this.llmEnabled = llm;
    }

    public void reset() {
        claimsProcessed.set(0);
        synchronized (latencies) {
            latencies.clear();
        }
        decisions.clear();
        routes.clear();
        agentInvocations.clear();
        agentFailures.clear();
        schemaViolations.set(0);
        regenerations.set(0);
        citationsChecked.set(0);
        citationsUnresolved.set(0);
        citationsUnsupported.set(0);
        decisionsWithoutValidCitation.set(0);
        estimatedCost.reset();
    }

    public MetricsSnapshot snapshot() {
        List<Long> samples;
        synchronized (latencies) {
            samples = new ArrayList<>(latencies);
        }
        Collections.sort(samples);
        long processed = claimsProcessed.get();

        long humanRouted = routes.entrySet().stream()
                .filter(entry -> !"automatic".equals(entry.getKey()))
                .mapToLong(entry -> entry.getValue().get())
                .sum();
        long automaticRouted = routes.getOrDefault("automatic", new AtomicLong()).get();

        Map<String, Double> failureRates = new LinkedHashMap<>();
        agentInvocations.forEach((agent, invocations) -> {
            long failures = agentFailures.getOrDefault(agent, new AtomicLong()).get();
            long total = invocations.get();
            failureRates.put(agent, total == 0 ? 0.0 : round((double) failures / total));
        });

        long checked = citationsChecked.get();
        long unresolved = citationsUnresolved.get();
        long unsupported = citationsUnsupported.get();

        return new MetricsSnapshot(
                processed,
                round(average(samples)),
                round(percentile(samples, 50)),
                round(percentile(samples, 95)),
                samples.isEmpty() ? 0L : samples.get(samples.size() - 1),
                flatten(decisions),
                flatten(routes),
                processed == 0 ? 0.0 : round((double) humanRouted / processed),
                processed == 0 ? 0.0 : round((double) automaticRouted / processed),
                flatten(agentInvocations),
                flatten(agentFailures),
                failureRates,
                schemaViolations.get(),
                regenerations.get(),
                checked,
                unresolved,
                unsupported,
                checked == 0 ? 1.0 : round((double) (checked - unresolved) / checked),
                checked == 0 ? 1.0 : round((double) (checked - unresolved - unsupported) / checked),
                decisionsWithoutValidCitation.get(),
                round4(estimatedCost.sum()),
                processed == 0 ? 0.0 : round4(estimatedCost.sum() / processed),
                damageAnalyzer,
                llmEnabled);
    }

    private static Map<String, Long> flatten(Map<String, AtomicLong> source) {
        Map<String, Long> flat = new LinkedHashMap<>();
        source.forEach((key, value) -> flat.put(key, value.get()));
        return flat;
    }

    private static double average(List<Long> sorted) {
        return sorted.isEmpty() ? 0.0
                : sorted.stream().mapToLong(Long::longValue).average().orElse(0.0);
    }

    /** Nearest-rank percentile; with four synthetic cases an interpolated one would mislead. */
    static double percentile(List<Long> sorted, int percentile) {
        if (sorted.isEmpty()) {
            return 0.0;
        }
        int rank = (int) Math.ceil(percentile / 100.0 * sorted.size());
        int index = Math.max(0, Math.min(sorted.size() - 1, rank - 1));
        return sorted.get(index);
    }

    private static double round(double value) {
        return Math.round(value * 1000.0) / 1000.0;
    }

    private static double round4(double value) {
        return Math.round(value * 100000.0) / 100000.0;
    }
}
