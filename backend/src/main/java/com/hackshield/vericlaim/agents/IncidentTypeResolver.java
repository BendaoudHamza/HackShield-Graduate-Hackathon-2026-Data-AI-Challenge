package com.hackshield.vericlaim.agents;

import com.hackshield.vericlaim.domain.ClaimSubmission;
import com.hackshield.vericlaim.domain.Incident;
import java.text.Normalizer;
import java.util.Locale;

/**
 * Establishes the nature of the event once, for every component that needs it.
 *
 * <p>The field is optional in practice: data/sample-claim/claim.json omits it. Inferring it in one
 * place keeps the form agent and the policy agent from disagreeing about what the claim is, which
 * would otherwise show up as a claim refused for lack of a guarantee it actually has.
 */
public final class IncidentTypeResolver {

    private IncidentTypeResolver() {
    }

    /**
     * @param type     the event type, declared or inferred, or {@code null} if neither is possible
     * @param inferred whether the value was inferred rather than stated by the claimant
     */
    public record Resolution(String type, boolean inferred) {

        public boolean isPresent() {
            return type != null;
        }

        public String requiredGuarantee() {
            return Incident.guaranteeFor(type);
        }

        /** Declared values are taken at face value; an inference is explicitly less certain. */
        public double confidence() {
            return inferred ? 0.70 : 1.0;
        }
    }

    public static Resolution resolve(ClaimSubmission claim) {
        if (claim != null && claim.incident() != null
                && claim.incident().type() != null && !claim.incident().type().isBlank()) {
            return new Resolution(claim.incident().type(), false);
        }
        String inferred = infer(claim);
        return new Resolution(inferred, inferred != null);
    }

    /**
     * Infers the nature of the event from the free-text description and the subscribed cover.
     * Returns {@code null} when nothing in the file supports an inference, which leaves the claim
     * undetermined rather than inventing a guarantee.
     */
    static String infer(ClaimSubmission claim) {
        if (claim == null) {
            return null;
        }
        StringBuilder haystack = new StringBuilder();
        if (claim.incident() != null && claim.incident().description() != null) {
            haystack.append(' ').append(claim.incident().description());
        }
        if (claim.policy() != null && claim.policy().coverage() != null) {
            haystack.append(' ').append(claim.policy().coverage());
        }
        String text = Normalizer.normalize(haystack.toString(), Normalizer.Form.NFD)
                .replaceAll("\\p{M}", "")
                .toLowerCase(Locale.ROOT);
        if (text.isBlank()) {
            return null;
        }
        // A specific cause is tested before the generic impact vocabulary, because a description
        // such as "panne moteur sans collision" mentions a collision only to deny it.
        if (containsAny(text, "panne", "mecanique", "mechanical", "moteur", "engine failure")) {
            return "mechanical_failure";
        }
        if (containsAny(text, "vol ", "vole", "theft", "stolen", "effraction")) {
            return "theft";
        }
        if (containsAny(text, "bris de glace", "pare-brise", "glass", "vitre")) {
            return "glass";
        }
        boolean collisionDenied = containsAny(text,
                "sans collision", "without a collision", "without collision", "aucune collision",
                "pas de collision", "no collision");
        if (!collisionDenied
                && containsAny(text, "collision", "choc", "impact", "heurt", "accrochage",
                        "tamponn", "percut")) {
            return "collision";
        }
        return null;
    }

    private static boolean containsAny(String text, String... needles) {
        for (String needle : needles) {
            if (text.contains(needle)) {
                return true;
            }
        }
        return false;
    }
}
