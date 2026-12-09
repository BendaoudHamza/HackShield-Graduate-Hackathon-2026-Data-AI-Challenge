package com.hackshield.vericlaim.letter;

import com.hackshield.vericlaim.ai.LlmClient;
import com.hackshield.vericlaim.domain.ClaimDecision;
import com.hackshield.vericlaim.domain.Route;
import java.time.LocalDate;
import org.springframework.stereotype.Component;

/**
 * Drafts the outbound letter.
 *
 * <p>The template is deterministic and is the source of truth. When an LLM is configured it may
 * only rewrite that draft; if it is absent or fails, the template is sent as-is. No figure, clause
 * or outcome in the letter can originate from the model.
 */
@Component
public class LetterGenerator {

    private final LlmClient llmClient;

    public LetterGenerator(LlmClient llmClient) {
        this.llmClient = llmClient;
    }

    public boolean llmEnabled() {
        return llmClient.isAvailable();
    }

    public String draft(ClaimDecision decision) {
        String template = template(decision);
        if (!llmClient.isAvailable()) {
            return template;
        }
        String instruction = "Reformule cette lettre d'assurance en francais clair et courtois, "
                + "sans ajouter ni retirer aucun montant, clause ou conclusion.";
        return llmClient.polish(instruction, template).orElse(template);
    }

    private String template(ClaimDecision decision) {
        String header = """
                Objet : votre dossier de sinistre %s
                Date : %s

                Madame, Monsieur,
                """.formatted(decision.claimId(), LocalDate.now());

        String body = switch (decision.decision()) {
            case COVERED -> decision.route() == Route.AUTOMATIC
                    ? """

                    Apres analyse des pieces de votre dossier, nous confirmons la prise en charge du
                    sinistre declare au titre de la garantie dommages collision.

                    Le montant eligible s'eleve a %s EUR, apres application de la franchise
                    contractuelle de %s EUR prevue par la clause C-05.

                    Le reglement sera effectue selon les modalites prevues a votre contrat.
                    """.formatted(String.valueOf(decision.eligibleAmountEur()),
                            String.valueOf(decision.deductibleAppliedEur()))
                    : """

                    Apres analyse des pieces de votre dossier, la prise en charge du sinistre parait
                    acquise au titre de la garantie dommages collision. Un gestionnaire valide
                    actuellement le montant avant reglement definitif.
                    """;
            case NOT_COVERED -> """

                    Apres analyse des pieces de votre dossier, nous ne sommes pas en mesure de prendre
                    en charge le sinistre declare.

                    Motif : %s

                    Vous pouvez nous transmettre tout element complementaire susceptible de modifier
                    cette analyse, ou demander un reexamen de votre dossier.
                    """.formatted(decision.explanation());
            case UNDETERMINED -> decision.route() == Route.FRAUD_REVIEW
                    ? """

                    Votre dossier fait l'objet d'un examen complementaire par l'un de nos gestionnaires.

                    Certains elements transmis demandent une verification avant toute decision : il
                    s'agit d'une etape d'instruction habituelle et non d'une conclusion sur votre
                    declaration. Nous reviendrons vers vous des que cet examen sera termine.
                    """
                    : """

                    Votre dossier ne peut pas etre instruit en l'etat et a ete transmis a un
                    gestionnaire.

                    %s

                    Des que les elements manquants nous seront parvenus, l'instruction reprendra son
                    cours normal.
                    """.formatted(decision.explanation());
        };

        String footer = """

                Nous restons a votre disposition pour tout complement d'information.

                Veuillez agreer, Madame, Monsieur, l'expression de nos salutations distinguees.

                Le service indemnisation
                ---
                Reference de traitement : %s
                Preuves citees : %s
                Document genere automatiquement par VeriClaim et soumis a validation humaine.
                """.formatted(decision.claimId(), String.join(", ", decision.citations()));

        return (header + body + footer).strip();
    }
}
