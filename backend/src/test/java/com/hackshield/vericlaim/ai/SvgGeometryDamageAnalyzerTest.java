package com.hackshield.vericlaim.ai;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;

import java.nio.file.Files;
import java.nio.file.Path;
import java.util.List;
import org.junit.jupiter.api.DisplayName;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.io.TempDir;

/**
 * Unit tests for the geometric image analysis.
 *
 * <p>These exist to show the analyzer measures the illustration rather than recognising its file
 * name: the damaged-area ratio is asserted numerically, and a file renamed to look undamaged still
 * reports damage.
 */
class SvgGeometryDamageAnalyzerTest {

    private final SvgGeometryDamageAnalyzer analyzer = new SvgGeometryDamageAnalyzer();

    private static final Path SAMPLES = Path.of("../data/sample-claim");

    @Test
    @DisplayName("The lateral damage illustration reports a moderate, localised dent")
    void detectsLateralDamage() throws Exception {
        DamageAnalysis analysis = analyzer.analyze(SAMPLES.resolve("damage-left-side.svg"));

        assertThat(analysis.severity()).isEqualTo(DamageSeverity.MODERATE);
        assertThat(analysis.showsDamage()).isTrue();
        assertThat(analysis.zone()).isEqualTo("portiere avant gauche");
        // The red overlay covers roughly a tenth of the body polygon.
        assertThat(analysis.damageAreaRatio()).isBetween(0.05, 0.20);
        assertThat(analysis.confidence()).isEqualTo(0.90);
        assertThat(analysis.model()).contains("svg-geometry");
    }

    @Test
    @DisplayName("The intact front and rear views report no damage")
    void detectsAbsenceOfDamage() throws Exception {
        DamageAnalysis front = analyzer.analyze(SAMPLES.resolve("damage-front-bumper.svg"));
        assertThat(front.severity()).isEqualTo(DamageSeverity.NONE);
        assertThat(front.showsDamage()).isFalse();
        assertThat(front.damageAreaRatio()).isZero();
        assertThat(front.zone()).isEqualTo("pare-chocs avant");

        DamageAnalysis rear = analyzer.analyze(SAMPLES.resolve("damage-rear-view.svg"));
        assertThat(rear.severity()).isEqualTo(DamageSeverity.NONE);
        assertThat(rear.zone()).isEqualTo("carrosserie arriere");
        // Warm body colours such as #c8a878 must not be mistaken for a red damage overlay.
        assertThat(rear.damageAreaRatio()).isZero();
    }

    @Test
    @DisplayName("Analysis follows the geometry, not the file name")
    void doesNotRelyOnFileName(@TempDir Path temp) throws Exception {
        Path renamed = temp.resolve("totally-intact-vehicle.svg");
        Files.copy(SAMPLES.resolve("damage-left-side.svg"), renamed);

        DamageAnalysis analysis = analyzer.analyze(renamed);

        assertThat(analysis.showsDamage()).isTrue();
        assertThat(analysis.severity()).isEqualTo(DamageSeverity.MODERATE);
    }

    @Test
    @DisplayName("An image with no measurable vehicle is rejected as low quality")
    void rejectsUnusableImage(@TempDir Path temp) throws Exception {
        Path empty = temp.resolve("empty.svg");
        Files.writeString(empty, "<svg xmlns=\"http://www.w3.org/2000/svg\"></svg>");

        assertThatThrownBy(() -> analyzer.analyze(empty))
                .isInstanceOf(DamageAnalysisException.class)
                .satisfies(thrown ->
                        assertThat(((DamageAnalysisException) thrown).isLowQuality()).isTrue());
    }

    @Test
    @DisplayName("Red-dominant fills are damage overlays; warm body colours are not")
    void distinguishesDamageOverlayColours() {
        assertThat(SvgGeometryDamageAnalyzer.isRedDominant("#dc4b4b")).isTrue();
        assertThat(SvgGeometryDamageAnalyzer.isRedDominant("#f00")).isTrue();
        assertThat(SvgGeometryDamageAnalyzer.isRedDominant("#c8a878")).isFalse();
        assertThat(SvgGeometryDamageAnalyzer.isRedDominant("#a9c5d6")).isFalse();
        assertThat(SvgGeometryDamageAnalyzer.isRedDominant("none")).isFalse();
        assertThat(SvgGeometryDamageAnalyzer.isRedDominant(null)).isFalse();
    }

    @Test
    @DisplayName("Path parsing and the shoelace area agree with a hand-computed rectangle")
    void computesPolygonArea() {
        // A 155 x 115 rectangle, which is the damage overlay of the lateral illustration.
        List<double[]> points = SvgGeometryDamageAnalyzer.pointsOf("M465 280 L620 280 L620 395 L465 395 Z");
        assertThat(points).hasSize(4);
        assertThat(SvgGeometryDamageAnalyzer.polygonArea(points)).isEqualTo(155.0 * 115.0);

        // Relative commands and a quadratic reduced to its endpoint.
        List<double[]> relative = SvgGeometryDamageAnalyzer.pointsOf("M0 0 l100 0 l0 100 l-100 0 z");
        assertThat(SvgGeometryDamageAnalyzer.polygonArea(relative)).isEqualTo(10000.0);

        assertThat(SvgGeometryDamageAnalyzer.polygonArea(List.of())).isZero();
    }
}
