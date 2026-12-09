package com.hackshield.vericlaim.evidence;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.hackshield.vericlaim.config.VeriClaimProperties;
import com.hackshield.vericlaim.domain.EvidenceStore;
import com.networknt.schema.JsonSchema;
import com.networknt.schema.JsonSchemaFactory;
import com.networknt.schema.SpecVersion;
import com.networknt.schema.ValidationMessage;
import jakarta.annotation.PostConstruct;
import java.io.InputStream;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.List;
import java.util.Set;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.core.io.ClassPathResource;
import org.springframework.stereotype.Component;

/**
 * Validates a serialised EvidenceStore against the starter kit's own contract,
 * {@code contracts/evidence-store.schema.json}.
 *
 * <p>This runs on every claim, not only in tests: an invalid store is rejected explicitly and the
 * rejection is recorded in the trace, which is what ARCHITECTURE.md asks for. The schema is loaded
 * from the repository so the contract on disk stays the single source of truth; a packaged copy is
 * the fallback when the backend runs outside the repository.
 */
@Component
public class EvidenceStoreSchemaValidator {

    private static final Logger log = LoggerFactory.getLogger(EvidenceStoreSchemaValidator.class);

    private final VeriClaimProperties properties;
    private final ObjectMapper objectMapper;
    private JsonSchema schema;
    private String schemaSource;

    public EvidenceStoreSchemaValidator(VeriClaimProperties properties, ObjectMapper objectMapper) {
        this.properties = properties;
        this.objectMapper = objectMapper;
    }

    @PostConstruct
    void loadSchema() {
        JsonSchemaFactory factory = JsonSchemaFactory.getInstance(SpecVersion.VersionFlag.V202012);
        Path onDisk = Path.of(properties.getData().getContracts(), "evidence-store.schema.json");
        if (Files.isReadable(onDisk)) {
            try (InputStream in = Files.newInputStream(onDisk)) {
                this.schema = factory.getSchema(in);
                this.schemaSource = onDisk.toAbsolutePath().toString();
                log.info("EvidenceStore schema loaded from {}", schemaSource);
                return;
            } catch (Exception e) {
                log.warn("Could not read {}, falling back to the packaged schema: {}", onDisk, e.toString());
            }
        }
        try (InputStream in = new ClassPathResource("evidence-store.schema.json").getInputStream()) {
            this.schema = factory.getSchema(in);
            this.schemaSource = "classpath:evidence-store.schema.json";
            log.info("EvidenceStore schema loaded from {}", schemaSource);
        } catch (Exception e) {
            throw new IllegalStateException("EvidenceStore schema is unavailable", e);
        }
    }

    public String schemaSource() {
        return schemaSource;
    }

    public SchemaValidationResult validate(EvidenceStore store) {
        try {
            JsonNode node = objectMapper.valueToTree(store);
            Set<ValidationMessage> messages = schema.validate(node);
            if (messages.isEmpty()) {
                return SchemaValidationResult.ok();
            }
            List<String> violations = messages.stream()
                    .map(m -> m.getInstanceLocation() + " " + m.getMessage())
                    .sorted()
                    .toList();
            return new SchemaValidationResult(false, violations);
        } catch (Exception e) {
            return new SchemaValidationResult(false,
                    List.of("Serialisation de l'EvidenceStore impossible : " + e.getMessage()));
        }
    }
}
