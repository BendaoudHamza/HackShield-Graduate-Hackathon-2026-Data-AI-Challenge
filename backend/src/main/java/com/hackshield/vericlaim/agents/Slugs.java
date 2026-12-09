package com.hackshield.vericlaim.agents;

import java.text.Normalizer;
import java.util.Locale;

/** Builds evidence identifiers that satisfy the schema pattern {@code ^ev-[a-z0-9-]+$}. */
public final class Slugs {

    private Slugs() {
    }

    public static String slug(String raw) {
        if (raw == null || raw.isBlank()) {
            return "unknown";
        }
        String normalised = Normalizer.normalize(raw, Normalizer.Form.NFD)
                .replaceAll("\\p{M}", "")
                .toLowerCase(Locale.ROOT)
                .replaceAll("[^a-z0-9]+", "-")
                .replaceAll("(^-+)|(-+$)", "");
        return normalised.isBlank() ? "unknown" : normalised;
    }

    /** File name without its extension, slugged. */
    public static String baseName(String fileName) {
        if (fileName == null) {
            return "unknown";
        }
        int dot = fileName.lastIndexOf('.');
        return slug(dot > 0 ? fileName.substring(0, dot) : fileName);
    }

    public static String evidenceId(String... parts) {
        StringBuilder builder = new StringBuilder("ev");
        for (String part : parts) {
            String piece = slug(part);
            if (!piece.equals("unknown") || parts.length == 1) {
                builder.append('-').append(piece);
            }
        }
        return builder.toString();
    }
}
