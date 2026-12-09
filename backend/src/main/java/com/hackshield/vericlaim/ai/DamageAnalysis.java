package com.hackshield.vericlaim.ai;

/**
 * Result of analysing one damage image.
 *
 * @param zone               body part the analyzer localised the damage on
 * @param severity           qualitative severity band
 * @param damageAreaRatio    damaged area over vehicle body area, in [0,1]
 * @param confidence         analyzer confidence in [0,1]
 * @param model              identifier of whatever produced this, recorded in the trace
 */
public record DamageAnalysis(
        String zone,
        DamageSeverity severity,
        double damageAreaRatio,
        double confidence,
        String model) {

    public DamageAnalysis {
        if (confidence < 0.0 || confidence > 1.0) {
            throw new IllegalArgumentException("confidence must be within [0,1] but was: " + confidence);
        }
        damageAreaRatio = Math.max(0.0, Math.min(1.0, damageAreaRatio));
        severity = severity == null ? DamageSeverity.UNKNOWN : severity;
    }

    public boolean showsDamage() {
        return severity.magnitude() > 0;
    }
}
