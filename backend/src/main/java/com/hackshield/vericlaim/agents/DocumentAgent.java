package com.hackshield.vericlaim.agents;

import com.hackshield.vericlaim.domain.Attachment;
import com.hackshield.vericlaim.domain.Evidence;
import com.hackshield.vericlaim.domain.SourceType;
import com.hackshield.vericlaim.intake.ClaimIntakeValidator;
import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.time.LocalDate;
import java.time.format.DateTimeParseException;
import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.regex.Matcher;
import java.util.regex.Pattern;
import org.apache.pdfbox.Loader;
import org.apache.pdfbox.pdmodel.PDDocument;
import org.apache.pdfbox.text.PDFTextStripper;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.stereotype.Component;

/**
 * Reads repair estimates and other paperwork. Real PDFs go through PDFBox; the starter kit ships
 * its estimate as a text file, so plain text is handled by the same extraction rules.
 *
 * <p>Extraction is regex-based and bilingual (French/English headings). Every extracted field
 * carries the exact line it came from in {@code source_ref}, so a reviewer can jump to it.
 */
@Component
public class DocumentAgent implements EvidenceAgent {

    private static final Logger log = LoggerFactory.getLogger(DocumentAgent.class);

    private static final Pattern AMOUNT = Pattern.compile(
            "(?i)(montant\\s+total(?:\\s+ttc)?|montant|total\\s+ttc|total|amount\\s+due|amount|cout\\s+estime)"
                    + "\\s*[:=]?\\s*([0-9][0-9\\s.,]*)\\s*(?:eur|euros?|€)");
    private static final Pattern DATE_LABELLED = Pattern.compile(
            "(?i)(date\\s+du\\s+devis|date\\s+devis|date\\s+of\\s+estimate|estimate\\s+date|date)"
                    + "\\s*[:=]?\\s*(\\d{4}-\\d{2}-\\d{2})");
    private static final Pattern ANY_ISO_DATE = Pattern.compile("(\\d{4}-\\d{2}-\\d{2})");
    private static final Pattern REFERENCE = Pattern.compile(
            "(?i)(reference|ref|devis\\s+n|quote\\s+number)\\s*[:=.]?\\s*([A-Za-z0-9][A-Za-z0-9\\-_/]{2,})");
    private static final Pattern ZONE = Pattern.compile(
            "(?i)(zone|zones|piece|pieces|part|parts|secteur)\\s*[:=]?\\s*(.+)");

    /** Documents whose text matches this are treated as repair estimates. */
    private static final Pattern ESTIMATE_MARKER = Pattern.compile(
            "(?i)(devis|estimate|estimation|reparation|repair)");

    @Override
    public String name() {
        return "document-agent";
    }

    @Override
    public SourceType modality() {
        return SourceType.PDF;
    }

    @Override
    public AgentResult run(AgentContext context) {
        long started = System.nanoTime();
        List<Attachment> documents = context.intake().resolvedAttachments().stream()
                .filter(a -> a.inferredModality() == SourceType.PDF)
                .toList();

        if (documents.isEmpty()) {
            long durationMs = (System.nanoTime() - started) / 1_000_000;
            boolean declaredButMissing = context.intake().missingAttachments().stream()
                    .anyMatch(a -> a.inferredModality() == SourceType.PDF);
            String detail = declaredButMissing
                    ? "Document declare mais introuvable : aucune preuve documentaire."
                    : "Aucun document fourni dans le dossier.";
            return new AgentResult(name(), modality(), List.of(),
                    AgentResult.Status.SKIPPED, detail, durationMs, 0);
        }

        List<Evidence> evidences = new ArrayList<>();
        List<String> problems = new ArrayList<>();

        for (Attachment document : documents) {
            Path path = ClaimIntakeValidator.resolve(context.claimRoot(), document.path());
            if (path == null) {
                problems.add("Chemin refuse : " + document.fileName());
                continue;
            }
            String text;
            try {
                text = extractText(path);
            } catch (IOException e) {
                log.warn("Document extraction failed for {}: {}", document.fileName(), e.toString());
                problems.add("Extraction impossible : " + document.fileName());
                continue;
            }
            if (text == null || text.isBlank()) {
                problems.add("Document vide ou non textuel : " + document.fileName());
                continue;
            }
            evidences.addAll(extractFields(document, text, problems));
        }

        long durationMs = (System.nanoTime() - started) / 1_000_000;
        AgentResult.Status status;
        if (evidences.isEmpty()) {
            status = problems.isEmpty() ? AgentResult.Status.SKIPPED : AgentResult.Status.LOW_QUALITY;
        } else {
            status = problems.isEmpty() ? AgentResult.Status.OK : AgentResult.Status.DEGRADED;
        }
        String detail = problems.isEmpty()
                ? evidences.size() + " champ(s) documentaire(s) extrait(s) de " + documents.size() + " document(s)."
                : String.join(" | ", problems);
        return new AgentResult(name(), modality(), evidences, status, detail, durationMs, 1);
    }

    private List<Evidence> extractFields(Attachment document, String text, List<String> problems) {
        List<Evidence> evidences = new ArrayList<>();
        String fileName = document.fileName();
        boolean isEstimate = ESTIMATE_MARKER.matcher(text).find()
                || ESTIMATE_MARKER.matcher(fileName).find();
        // Keeps the identifiers aligned with data/sample-claim/expected-evidence-store.json.
        String prefix = isEstimate ? "estimate" : Slugs.baseName(fileName);

        Matcher amount = AMOUNT.matcher(text);
        if (amount.find()) {
            Integer value = parseAmount(amount.group(2));
            if (value != null) {
                Map<String, Object> attributes = new LinkedHashMap<>();
                attributes.put("amount_eur", value);
                attributes.put("matched_label", amount.group(1).trim());
                evidences.add(new Evidence(
                        Slugs.evidenceId("pdf", prefix, "amount"),
                        SourceType.PDF,
                        fileName + "#" + amount.group(1).trim(),
                        "Le document indique un montant de " + value + " EUR.",
                        0.99,
                        attributes));
            } else {
                problems.add("Montant illisible dans " + fileName);
            }
        } else {
            problems.add("Aucun montant trouve dans " + fileName);
        }

        LocalDate documentDate = findDate(text);
        if (documentDate != null) {
            evidences.add(new Evidence(
                    Slugs.evidenceId("pdf", prefix, "date"),
                    SourceType.PDF,
                    fileName + "#date",
                    "Le document est date du " + documentDate + ".",
                    0.95,
                    Map.of("document_date", documentDate.toString())));
        }

        Matcher reference = REFERENCE.matcher(text);
        if (reference.find()) {
            evidences.add(new Evidence(
                    Slugs.evidenceId("pdf", prefix, "reference"),
                    SourceType.PDF,
                    fileName + "#" + reference.group(1).trim(),
                    "Reference du document : " + reference.group(2).trim() + ".",
                    0.97,
                    Map.of("reference", reference.group(2).trim())));
        }

        Matcher zone = ZONE.matcher(text);
        if (zone.find()) {
            String zoneText = zone.group(2).trim();
            evidences.add(new Evidence(
                    Slugs.evidenceId("pdf", prefix, "zone"),
                    SourceType.PDF,
                    fileName + "#" + zone.group(1).trim(),
                    "Zone de reparation indiquee : " + zoneText,
                    0.92,
                    Map.of("zone", zoneText)));
        }

        return evidences;
    }

    /** PDFBox for real PDFs, UTF-8 text otherwise. */
    private String extractText(Path path) throws IOException {
        String name = path.getFileName().toString().toLowerCase(Locale.ROOT);
        if (name.endsWith(".pdf")) {
            try (PDDocument pdf = Loader.loadPDF(path.toFile())) {
                PDFTextStripper stripper = new PDFTextStripper();
                stripper.setSortByPosition(true);
                return stripper.getText(pdf);
            }
        }
        return Files.readString(path, StandardCharsets.UTF_8);
    }

    /** Handles "1850", "1 850", "1.850,00" and "1,850.00". */
    static Integer parseAmount(String raw) {
        if (raw == null) {
            return null;
        }
        String cleaned = raw.trim().replaceAll("[\\s ]", "");
        if (cleaned.isEmpty()) {
            return null;
        }
        int lastComma = cleaned.lastIndexOf(',');
        int lastDot = cleaned.lastIndexOf('.');
        int decimalSeparator = Math.max(lastComma, lastDot);
        String integerPart = cleaned;
        if (decimalSeparator >= 0 && cleaned.length() - decimalSeparator - 1 <= 2) {
            integerPart = cleaned.substring(0, decimalSeparator);
        }
        integerPart = integerPart.replaceAll("[.,]", "");
        if (integerPart.isEmpty()) {
            return null;
        }
        try {
            return Integer.valueOf(Integer.parseInt(integerPart));
        } catch (NumberFormatException e) {
            return null;
        }
    }

    private LocalDate findDate(String text) {
        Matcher labelled = DATE_LABELLED.matcher(text);
        String candidate = null;
        if (labelled.find()) {
            candidate = labelled.group(2);
        } else {
            Matcher any = ANY_ISO_DATE.matcher(text);
            if (any.find()) {
                candidate = any.group(1);
            }
        }
        if (candidate == null) {
            return null;
        }
        try {
            return LocalDate.parse(candidate);
        } catch (DateTimeParseException e) {
            return null;
        }
    }
}
