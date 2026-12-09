package com.hackshield.vericlaim.domain;

import com.fasterxml.jackson.annotation.JsonCreator;
import com.fasterxml.jackson.databind.JsonNode;
import java.util.Locale;

/**
 * An attached piece. The starter kit ships two shapes for this field: a bare path string in
 * data/synthetic-dataset/claims.json and an object in data/sample-claim/claim.json. Both are
 * accepted so neither sample needs editing.
 */
public record Attachment(String type, String path) {

    @JsonCreator(mode = JsonCreator.Mode.DELEGATING)
    public static Attachment from(JsonNode node) {
        if (node == null || node.isNull()) {
            return new Attachment(null, null);
        }
        if (node.isTextual()) {
            return new Attachment(null, node.asText());
        }
        String declaredType = node.hasNonNull("type") ? node.get("type").asText() : null;
        String path = node.hasNonNull("path") ? node.get("path").asText() : null;
        return new Attachment(declaredType, path);
    }

    /** File name without directories, used for evidence identifiers and source references. */
    public String fileName() {
        if (path == null) {
            return "unknown";
        }
        int slash = Math.max(path.lastIndexOf('/'), path.lastIndexOf('\\'));
        return slash >= 0 ? path.substring(slash + 1) : path;
    }

    public String extension() {
        String name = fileName();
        int dot = name.lastIndexOf('.');
        return dot >= 0 ? name.substring(dot + 1).toLowerCase(Locale.ROOT) : "";
    }

    /**
     * Modality inferred from the extension, which is what the orchestrator dispatches on. The
     * declared {@code type} is deliberately not trusted: a claimant can mislabel a file.
     */
    public SourceType inferredModality() {
        return switch (extension()) {
            case "svg", "png", "jpg", "jpeg", "webp", "bmp", "gif", "tiff" -> SourceType.IMAGE;
            case "pdf", "txt", "md", "doc", "docx" -> SourceType.PDF;
            case "wav", "mp3", "m4a", "ogg", "flac" -> SourceType.AUDIO;
            default -> null;
        };
    }

    public boolean isSupported() {
        return inferredModality() != null;
    }
}
