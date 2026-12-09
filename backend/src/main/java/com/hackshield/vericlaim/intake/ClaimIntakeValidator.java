package com.hackshield.vericlaim.intake;

import com.hackshield.vericlaim.domain.Attachment;
import com.hackshield.vericlaim.domain.ClaimSubmission;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.List;
import org.springframework.stereotype.Component;

/**
 * Gate in front of the pipeline. It answers one question: can this file be processed at all?
 *
 * <p>Anything structurally unusable produces {@code invalid_input}. Anything merely incomplete
 * produces a warning, because clause C-03 states that missing evidence requires human review and
 * is not proof of fraud.
 */
@Component
public class ClaimIntakeValidator {

    public IntakeReport validate(ClaimSubmission claim, Path claimRoot) {
        List<String> errors = new ArrayList<>();
        List<String> warnings = new ArrayList<>();
        List<Attachment> resolved = new ArrayList<>();
        List<Attachment> missing = new ArrayList<>();
        List<Attachment> unsupported = new ArrayList<>();

        if (claim == null) {
            return new IntakeReport(false, List.of("Le dossier est absent ou illisible."),
                    List.of(), List.of(), List.of(), List.of());
        }
        if (isBlank(claim.claimId())) {
            errors.add("claim_id manquant : le dossier ne peut pas etre trace.");
        }
        if (claim.incident() == null) {
            errors.add("Bloc incident manquant : aucune declaration a analyser.");
        } else {
            if (claim.incident().date() == null) {
                errors.add("Date du sinistre manquante : la periode de garantie ne peut pas etre verifiee.");
            }
            if (isBlank(claim.incident().type())) {
                // Not fatal: the form agent attempts to infer the nature of the event from the
                // description and the subscribed cover, and flags the value as inferred. A file that
                // simply omits the field is still processable, which the demo claim relies on.
                warnings.add("Type de sinistre absent de la declaration : il sera deduit si possible.");
            }
            if (isBlank(claim.incident().description())) {
                warnings.add("Description du sinistre absente (clause C-03).");
            }
        }
        if (isBlank(claim.effectivePolicyId())) {
            errors.add("policy_id manquant : le contrat applicable est inconnu.");
        }
        if (!"auto".equalsIgnoreCase(claim.effectiveDomain())) {
            errors.add("Domaine non supporte par ce prototype : " + claim.effectiveDomain());
        }
        if (claim.declaredAmountEur() == null) {
            warnings.add("Montant estime absent de la declaration.");
        } else if (claim.declaredAmountEur() < 0) {
            errors.add("Montant estime negatif : " + claim.declaredAmountEur());
        }

        for (Attachment attachment : claim.attachments()) {
            if (attachment.path() == null || attachment.path().isBlank()) {
                unsupported.add(attachment);
                warnings.add("Piece jointe sans chemin exploitable.");
                continue;
            }
            if (!attachment.isSupported()) {
                unsupported.add(attachment);
                warnings.add("Type de fichier non supporte : " + attachment.fileName());
                continue;
            }
            Path candidate = resolve(claimRoot, attachment.path());
            if (candidate == null || !Files.isReadable(candidate)) {
                missing.add(attachment);
                warnings.add("Piece jointe declaree mais introuvable : " + attachment.fileName());
                continue;
            }
            resolved.add(attachment);
        }

        if (claim.attachments().isEmpty()) {
            warnings.add("Aucune piece jointe : la declaration est la seule source disponible (clause C-03).");
        }
        if (resolved.isEmpty() && !claim.attachments().isEmpty()) {
            warnings.add("Aucune piece jointe exploitable sur les " + claim.attachments().size() + " declarees.");
        }

        return new IntakeReport(errors.isEmpty(), errors, warnings, resolved, missing, unsupported);
    }

    /**
     * Resolves an attachment path against the claim directory, refusing anything that escapes it.
     * The synthetic cases legitimately use {@code ../sample-claim/...}, so the permitted root is the
     * data directory rather than the single claim folder.
     */
    public static Path resolve(Path claimRoot, String rawPath) {
        if (claimRoot == null || rawPath == null) {
            return null;
        }
        Path resolved = claimRoot.resolve(rawPath).normalize().toAbsolutePath();
        Path permittedRoot = claimRoot.normalize().toAbsolutePath().getParent();
        if (permittedRoot != null && !resolved.startsWith(permittedRoot)) {
            return null;
        }
        return resolved;
    }

    private static boolean isBlank(String value) {
        return value == null || value.isBlank();
    }
}
