package com.hackshield.vericlaim.ai;

import java.nio.file.Path;

/**
 * Port for vehicle damage analysis.
 *
 * <p>This is the single seam between the Java pipeline and the vision work. The default
 * implementation is deterministic and offline ({@link SvgGeometryDamageAnalyzer}); pointing
 * {@code vericlaim.ai.damage-analyzer-url} at a model service swaps in
 * {@link HttpDamageAnalyzer} without touching anything downstream. The EvidenceStore contract is
 * identical either way, so the arbiter cannot tell which analyzer ran.
 */
public interface AiDamageAnalyzer {

    /** Identifier recorded in the processing trace and in the evidence attributes. */
    String name();

    /** Whether this analyzer is configured and reachable. */
    boolean isAvailable();

    /** Whether this analyzer can handle the given file. */
    boolean supports(Path image);

    DamageAnalysis analyze(Path image) throws DamageAnalysisException;
}
