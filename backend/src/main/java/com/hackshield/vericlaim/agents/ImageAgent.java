package com.hackshield.vericlaim.agents;

import com.hackshield.vericlaim.ai.AiDamageAnalyzer;
import com.hackshield.vericlaim.ai.DamageAnalysis;
import com.hackshield.vericlaim.ai.DamageAnalysisException;
import com.hackshield.vericlaim.domain.Attachment;
import com.hackshield.vericlaim.domain.Evidence;
import com.hackshield.vericlaim.domain.SourceType;
import com.hackshield.vericlaim.intake.ClaimIntakeValidator;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.stereotype.Component;

/**
 * Analyses the damage photographs through the {@link AiDamageAnalyzer} port.
 *
 * <p>An image that cannot be analysed yields {@code low_quality} for that image only; the other
 * images still produce evidence. A claim where no image could be analysed is reported as
 * low quality so the orchestrator can route it to a human rather than assume there is no damage.
 * "No analyzable image" and "no damage visible" are deliberately different outcomes.
 */
@Component
public class ImageAgent implements EvidenceAgent {

    private static final Logger log = LoggerFactory.getLogger(ImageAgent.class);

    private final AiDamageAnalyzer analyzer;

    public ImageAgent(AiDamageAnalyzer analyzer) {
        this.analyzer = analyzer;
    }

    @Override
    public String name() {
        return "image-agent";
    }

    @Override
    public SourceType modality() {
        return SourceType.IMAGE;
    }

    public String analyzerName() {
        return analyzer.name();
    }

    @Override
    public AgentResult run(AgentContext context) {
        long started = System.nanoTime();
        List<Attachment> images = context.intake().resolvedAttachments().stream()
                .filter(a -> a.inferredModality() == SourceType.IMAGE)
                .toList();

        if (images.isEmpty()) {
            long durationMs = (System.nanoTime() - started) / 1_000_000;
            boolean declaredButMissing = context.intake().missingAttachments().stream()
                    .anyMatch(a -> a.inferredModality() == SourceType.IMAGE);
            String detail = declaredButMissing
                    ? "Image declaree mais introuvable : aucune preuve visuelle."
                    : "Aucune image fournie dans le dossier.";
            return new AgentResult(name(), modality(), List.of(),
                    AgentResult.Status.SKIPPED, detail, durationMs, 0);
        }

        List<Evidence> evidences = new ArrayList<>();
        List<String> problems = new ArrayList<>();

        for (Attachment image : images) {
            Path path = ClaimIntakeValidator.resolve(context.claimRoot(), image.path());
            if (path == null) {
                problems.add("Chemin refuse : " + image.fileName());
                continue;
            }
            try {
                DamageAnalysis analysis = analyzer.analyze(path);
                evidences.add(toEvidence(image, analysis));
            } catch (DamageAnalysisException e) {
                log.warn("Image analysis failed for {}: {}", image.fileName(), e.getMessage());
                problems.add(image.fileName() + " : " + e.getMessage());
            }
        }

        long durationMs = (System.nanoTime() - started) / 1_000_000;
        AgentResult.Status status;
        if (evidences.isEmpty()) {
            status = AgentResult.Status.LOW_QUALITY;
        } else if (problems.isEmpty()) {
            status = AgentResult.Status.OK;
        } else {
            status = AgentResult.Status.DEGRADED;
        }
        String detail = problems.isEmpty()
                ? images.size() + " image(s) analysee(s) par " + analyzer.name() + "."
                : String.join(" | ", problems);
        return new AgentResult(name(), modality(), evidences, status, detail, durationMs, 1);
    }

    private Evidence toEvidence(Attachment image, DamageAnalysis analysis) {
        String base = Slugs.baseName(image.fileName());
        // "damage-left-side.svg" reads better as "left-side-damage" than "damage-left-side-damage".
        if (base.startsWith("damage-")) {
            base = base.substring("damage-".length());
        }
        String suffix = analysis.showsDamage() ? "damage" : "clear";
        String evidenceId = Slugs.evidenceId("image", base, suffix);

        Map<String, Object> attributes = new LinkedHashMap<>();
        attributes.put("zone", analysis.zone());
        attributes.put("severity", analysis.severity().value());
        attributes.put("damage_area_ratio", round(analysis.damageAreaRatio()));
        attributes.put("shows_damage", analysis.showsDamage());
        attributes.put("analyzer", analysis.model());

        String claim = analysis.showsDamage()
                ? "L'image montre un dommage de severite " + analysis.severity().value()
                        + " sur la zone : " + analysis.zone() + "."
                : "L'image ne montre pas de dommage notable sur la zone : " + analysis.zone() + ".";

        return new Evidence(
                evidenceId,
                SourceType.IMAGE,
                image.fileName() + "#" + Slugs.slug(analysis.zone()),
                claim,
                analysis.confidence(),
                attributes);
    }

    private static double round(double value) {
        return Math.round(value * 10000.0) / 10000.0;
    }
}
