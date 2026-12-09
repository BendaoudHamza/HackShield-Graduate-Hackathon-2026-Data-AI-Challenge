package com.hackshield.vericlaim.ai;

/** Raised when an image cannot be analysed at all, which the orchestrator maps to {@code low_quality}. */
public class DamageAnalysisException extends Exception {

    private final boolean lowQuality;

    public DamageAnalysisException(String message, boolean lowQuality) {
        super(message);
        this.lowQuality = lowQuality;
    }

    public DamageAnalysisException(String message, Throwable cause) {
        super(message, cause);
        this.lowQuality = false;
    }

    public boolean isLowQuality() {
        return lowQuality;
    }
}
