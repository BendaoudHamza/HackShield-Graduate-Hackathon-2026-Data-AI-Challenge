package com.hackshield.vericlaim.ai;

import java.nio.file.Path;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.context.annotation.Primary;
import org.springframework.stereotype.Component;

/**
 * Chooses the analyzer for each image and defines the degradation order.
 *
 * <p>Precedence: the configured vision service first (it is the better model when present), then
 * the built-in geometry analyzer for vector illustrations. If the service is configured but fails,
 * the router falls back to geometry when the file allows it, and records that the fallback happened.
 * If nothing can analyse the file, the exception propagates and the claim degrades to human review.
 */
@Component
@Primary
public class DamageAnalyzerRouter implements AiDamageAnalyzer {

    private static final Logger log = LoggerFactory.getLogger(DamageAnalyzerRouter.class);

    private final HttpDamageAnalyzer remote;
    private final SvgGeometryDamageAnalyzer local;

    public DamageAnalyzerRouter(HttpDamageAnalyzer remote, SvgGeometryDamageAnalyzer local) {
        this.remote = remote;
        this.local = local;
    }

    @Override
    public String name() {
        return remote.isAvailable() ? remote.name() + " -> " + local.name() : local.name();
    }

    @Override
    public boolean isAvailable() {
        return true;
    }

    @Override
    public boolean supports(Path image) {
        return remote.supports(image) || local.supports(image);
    }

    @Override
    public DamageAnalysis analyze(Path image) throws DamageAnalysisException {
        if (remote.supports(image)) {
            try {
                return remote.analyze(image);
            } catch (DamageAnalysisException e) {
                if (!local.supports(image)) {
                    throw e;
                }
                log.warn("Vision service unavailable for {}, falling back to geometry analyzer: {}",
                        image.getFileName(), e.getMessage());
            }
        }
        if (local.supports(image)) {
            return local.analyze(image);
        }
        throw new DamageAnalysisException(
                "Aucun analyseur disponible pour " + image.getFileName()
                        + " (configurer vericlaim.ai.damage-analyzer-url pour les images raster).",
                false);
    }
}
