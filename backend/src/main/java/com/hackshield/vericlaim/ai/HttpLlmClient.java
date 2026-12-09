package com.hackshield.vericlaim.ai;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.hackshield.vericlaim.config.VeriClaimProperties;
import java.net.URI;
import java.net.http.HttpClient;
import java.net.http.HttpRequest;
import java.net.http.HttpResponse;
import java.time.Duration;
import java.util.List;
import java.util.Map;
import java.util.Optional;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.stereotype.Component;

/**
 * OpenAI-compatible chat-completions adapter (works with LiteLLM, vLLM, Ollama and the hosted
 * providers). Credentials are read from the environment and never logged or committed.
 */
@Component
public class HttpLlmClient implements LlmClient {

    private static final Logger log = LoggerFactory.getLogger(HttpLlmClient.class);

    private final VeriClaimProperties properties;
    private final ObjectMapper objectMapper;
    private final HttpClient httpClient;

    public HttpLlmClient(VeriClaimProperties properties, ObjectMapper objectMapper) {
        this.properties = properties;
        this.objectMapper = objectMapper;
        this.httpClient = HttpClient.newBuilder().connectTimeout(Duration.ofSeconds(5)).build();
    }

    @Override
    public boolean isAvailable() {
        String url = properties.getAi().getLlmUrl();
        return url != null && !url.isBlank();
    }

    @Override
    public String model() {
        String model = properties.getAi().getLlmModel();
        return model == null || model.isBlank() ? "unconfigured" : model;
    }

    @Override
    public Optional<String> polish(String prompt, String deterministicDraft) {
        if (!isAvailable()) {
            return Optional.empty();
        }
        try {
            String payload = objectMapper.writeValueAsString(Map.of(
                    "model", model(),
                    "temperature", 0.2,
                    "messages", List.of(
                            Map.of("role", "system", "content",
                                    "Tu reformules une lettre d'assurance deja decidee. "
                                            + "N'ajoute aucun fait, aucun montant et aucune clause "
                                            + "qui ne figure pas dans le brouillon."),
                            Map.of("role", "user", "content", prompt + "\n\n---\n" + deterministicDraft))));

            HttpRequest.Builder builder = HttpRequest
                    .newBuilder(URI.create(properties.getAi().getLlmUrl()))
                    .timeout(Duration.ofSeconds(20))
                    .header("Content-Type", "application/json")
                    .POST(HttpRequest.BodyPublishers.ofString(payload));

            String apiKey = System.getenv("LLM_API_KEY");
            if (apiKey != null && !apiKey.isBlank()) {
                builder.header("Authorization", "Bearer " + apiKey);
            }

            HttpResponse<String> response = httpClient.send(builder.build(),
                    HttpResponse.BodyHandlers.ofString());
            if (response.statusCode() / 100 != 2) {
                log.warn("LLM returned HTTP {}; keeping the deterministic letter.", response.statusCode());
                return Optional.empty();
            }
            JsonNode node = objectMapper.readTree(response.body())
                    .path("choices").path(0).path("message").path("content");
            String text = node.asText(null);
            return text == null || text.isBlank() ? Optional.empty() : Optional.of(text.trim());
        } catch (InterruptedException e) {
            Thread.currentThread().interrupt();
            return Optional.empty();
        } catch (Exception e) {
            log.warn("LLM call failed; keeping the deterministic letter: {}", e.toString());
            return Optional.empty();
        }
    }
}
