package com.hackshield.vericlaim.ai;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.hackshield.vericlaim.config.VeriClaimProperties;
import java.net.URI;
import java.net.http.HttpClient;
import java.net.http.HttpRequest;
import java.net.http.HttpResponse;
import java.nio.file.Files;
import java.nio.file.Path;
import java.time.Duration;
import java.util.Base64;
import java.util.Locale;
import java.util.Map;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.stereotype.Component;

/**
 * Adapter for an external vision service, which is where the VehiDE damage model is served from.
 *
 * <p>Wire protocol, so the model service can be written in any language:
 * <pre>
 * POST {vericlaim.ai.damage-analyzer-url}
 * {"file_name": "...", "content_type": "image/jpeg", "image_base64": "..."}
 *
 * 200 {"zone": "portiere avant gauche",
 *      "severity": "moderate",            // none | minor | moderate | severe
 *      "damage_area_ratio": 0.12,
 *      "confidence": 0.88,
 *      "model": "vehide-maskrcnn/0.3"}
 * </pre>
 *
 * <p>Any transport failure, timeout or malformed body is reported as a
 * {@link DamageAnalysisException} rather than silently guessed, so the orchestrator can degrade the
 * file to human review instead of inventing a damage assessment.
 */
@Component
public class HttpDamageAnalyzer implements AiDamageAnalyzer {

    private static final Logger log = LoggerFactory.getLogger(HttpDamageAnalyzer.class);

    private final VeriClaimProperties properties;
    private final ObjectMapper objectMapper;
    private final HttpClient httpClient;

    public HttpDamageAnalyzer(VeriClaimProperties properties, ObjectMapper objectMapper) {
        this.properties = properties;
        this.objectMapper = objectMapper;
        this.httpClient = HttpClient.newBuilder()
                .connectTimeout(Duration.ofMillis(properties.getAi().getDamageAnalyzerTimeoutMs()))
                .build();
    }

    @Override
    public String name() {
        String url = properties.getAi().getDamageAnalyzerUrl();
        return "http-damage-analyzer(" + (url == null || url.isBlank() ? "unconfigured" : url) + ")";
    }

    @Override
    public boolean isAvailable() {
        String url = properties.getAi().getDamageAnalyzerUrl();
        return url != null && !url.isBlank();
    }

    @Override
    public boolean supports(Path image) {
        if (!isAvailable() || image == null) {
            return false;
        }
        String name = image.getFileName().toString().toLowerCase(Locale.ROOT);
        return name.endsWith(".jpg") || name.endsWith(".jpeg") || name.endsWith(".png")
                || name.endsWith(".webp") || name.endsWith(".bmp") || name.endsWith(".svg");
    }

    @Override
    public DamageAnalysis analyze(Path image) throws DamageAnalysisException {
        if (!isAvailable()) {
            throw new DamageAnalysisException("Service de vision non configure.", false);
        }
        try {
            byte[] bytes = Files.readAllBytes(image);
            String payload = objectMapper.writeValueAsString(Map.of(
                    "file_name", image.getFileName().toString(),
                    "content_type", contentTypeOf(image),
                    "image_base64", Base64.getEncoder().encodeToString(bytes)));

            HttpRequest request = HttpRequest.newBuilder(URI.create(properties.getAi().getDamageAnalyzerUrl()))
                    .timeout(Duration.ofMillis(properties.getAi().getDamageAnalyzerTimeoutMs()))
                    .header("Content-Type", "application/json")
                    .POST(HttpRequest.BodyPublishers.ofString(payload))
                    .build();

            HttpResponse<String> response = httpClient.send(request, HttpResponse.BodyHandlers.ofString());
            if (response.statusCode() / 100 != 2) {
                throw new DamageAnalysisException(
                        "Service de vision en erreur HTTP " + response.statusCode(), false);
            }
            JsonNode body = objectMapper.readTree(response.body());
            DamageSeverity severity = DamageSeverity.from(body.path("severity").asText(null));
            if (!severity.isKnown()) {
                throw new DamageAnalysisException(
                        "Severite absente ou invalide dans la reponse du service de vision.", false);
            }
            return new DamageAnalysis(
                    body.path("zone").asText("zone indeterminee"),
                    severity,
                    body.path("damage_area_ratio").asDouble(0.0),
                    clamp(body.path("confidence").asDouble(0.5)),
                    body.path("model").asText(name()));
        } catch (DamageAnalysisException e) {
            throw e;
        } catch (InterruptedException e) {
            Thread.currentThread().interrupt();
            throw new DamageAnalysisException("Appel au service de vision interrompu.", e);
        } catch (Exception e) {
            log.warn("Vision service call failed for {}: {}", image.getFileName(), e.toString());
            throw new DamageAnalysisException("Service de vision injoignable : " + e.getMessage(), e);
        }
    }

    private static double clamp(double value) {
        return Math.max(0.0, Math.min(1.0, value));
    }

    private static String contentTypeOf(Path image) {
        String name = image.getFileName().toString().toLowerCase(Locale.ROOT);
        if (name.endsWith(".png")) {
            return "image/png";
        }
        if (name.endsWith(".svg")) {
            return "image/svg+xml";
        }
        if (name.endsWith(".webp")) {
            return "image/webp";
        }
        if (name.endsWith(".bmp")) {
            return "image/bmp";
        }
        return "image/jpeg";
    }
}
