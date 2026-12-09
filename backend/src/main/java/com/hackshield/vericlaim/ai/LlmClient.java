package com.hackshield.vericlaim.ai;

import java.util.Optional;

/**
 * Optional language-model seam, deliberately narrow.
 *
 * <p>It is used only to rewrite an already-decided outcome into a nicer letter. It never sees the
 * decision rules, never chooses a route, and never produces a citation, because ARCHITECTURE.md
 * requires that control flow stay in code. When it is unconfigured or fails, the deterministic
 * template letter is used and the claim is unaffected.
 */
public interface LlmClient {

    boolean isAvailable();

    String model();

    Optional<String> polish(String prompt, String deterministicDraft);
}
