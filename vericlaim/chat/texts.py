# ruff: noqa: E501  (a table of sentences: one sentence per line reads better than split strings)
"""Every sentence the chat assistant says, in French (default) and English.

Plain language only (tests/test_client_wording.py scans this file): no internal vocabulary, no
promise of payment or cover. Questions the client answers in free text (date, amount) carry an
example; where a list or buttons show the answers, there is none. Re-ask messages say what to do.
"""

CHAT_TEXTS: dict[str, dict[str, str]] = {
    "fr": {
        "welcome": (
            "Bonjour ! Je vais vous aider à déclarer votre sinistre, une question à la fois. "
            "Vous pourrez tout vérifier avant l'envoi."
        ),
        "resumed": "J'ai repris les informations déjà saisies dans le formulaire.",
        "noted_form": "C'est noté, vous l'avez rempli dans le formulaire.",
        "ask_policy_id": "Quel est votre numéro de contrat ?",
        "ask_incident_date": "Quand l'incident a-t-il eu lieu ? (exemple : « 14/10/2026 », « 14 octobre » ou « hier »)",
        "ask_description": "Racontez ce qui s'est passé, avec vos propres mots.",
        "ask_incident_type": "Quel type d'incident est-ce ? Choisissez une réponse ci-dessous.",
        "suggest_type": "D'après votre récit, s'agit-il de : « {type} » ?",
        "ask_damaged_parts": "Quelles parties du véhicule sont abîmées ?",
        "ask_declared_amount": "Quel montant demandez-vous, en euros ? (exemple : « 1 200 € »)",
        "ask_photos": (
            "Ajoutez des photos des dégâts si vous en avez (JPG ou PNG, 10 Mo au plus, {max} photos au plus). "
            "Vous pouvez aussi continuer sans photo."
        ),
        "photo_added": "Photo reçue ({n} sur {max}). Ajoutez-en une autre ou répondez « C'est tout ».",
        "ask_quote": (
            "Avez-vous un devis de réparation ? Ajoutez-le (PDF ou texte, 10 Mo au plus) ou continuez sans devis."
        ),
        "quote_added": "Devis reçu : {name}.",
        "ready": (
            "Merci, tout est prêt. Relisez le formulaire de la page (ou « Voir ma déclaration »), puis cliquez sur « Vérifier et envoyer ». "
            "Rien n'est envoyé sans votre clic. Un gestionnaire vérifie toujours votre dossier."
        ),
        "confirm_hint": (
            "Pour changer une information, corrigez-la dans le formulaire de la page ou écrivez-la ici. "
            "Pour envoyer, cliquez sur « Vérifier et envoyer »."
        ),
        "noted": "C'est noté.",
        "ai_found": (
            "J'ai relevé dans votre récit : {items}. Vérifiez ces informations dans le formulaire de la page "
            "et corrigez-les si besoin."
        ),
        "ai_label": "Réponse aidée par IA — vérifiez les informations",
        # re-ask messages (a parser failed: nothing was recorded)
        "date_unreadable": (
            "Je n'ai pas compris la date. Écrivez une seule date, par exemple « 14/10/2026 », « 14 octobre » "
            "ou « hier »."
        ),
        "date_impossible": "Cette date n'existe pas. Vérifiez le jour et le mois, par exemple « 14/10/2026 ».",
        "date_future": "Cette date est dans le futur. Indiquez le jour de l'incident, par exemple « hier ».",
        "date_too_old": "Cette date est trop ancienne. Vérifiez l'année, par exemple « 14/10/2026 ».",
        "amount_unreadable": "Je n'ai pas compris le montant. Écrivez un seul montant, par exemple « 1 200 € ».",
        "amount_not_positive": "Le montant doit être supérieur à zéro, par exemple « 1 200 € ».",
        "amount_too_high": "Le montant doit être inférieur à 1 000 000 €. Vérifiez le chiffre, par exemple « 1 200 € ».",
        "type_unknown": "Je n'ai pas reconnu le type d'incident. Choisissez une réponse ci-dessous.",
        "policy_unreadable": "Je n'ai pas trouvé de numéro de contrat. Choisissez-le dans la liste ci-dessous.",
        "policy_unknown": "J'ai trouvé plusieurs numéros de contrat. Choisissez le vôtre dans la liste ci-dessous.",
        # policy not in the list, or not known: the claim can still be sent
        "policy_not_listed": "Je ne trouve pas ce numéro dans nos contrats. Vous pouvez continuer : un gestionnaire vérifiera votre contrat.",
        "policy_dont_know": "D'accord. Vous pouvez continuer : un gestionnaire retrouvera votre contrat.",
        "description_short": (
            "Décrivez ce qui s'est passé en une phrase au moins, par exemple « On m'a heurté à l'arrière à un feu rouge. »"
        ),
        "description_long": "Votre récit est trop long. Gardez l'essentiel, en 2000 caractères au plus.",
        "parts_unknown": "Je n'ai pas reconnu les parties abîmées. Choisissez-les dans la liste ci-dessous.",
        "yes_no": "Répondez « Oui » ou « Non ».",
        "use_photo_button": "Pour ajouter une photo, utilisez le bouton ci-dessous, ou répondez « Pas de photo ».",
        "use_quote_button": "Pour ajouter un devis, utilisez le bouton ci-dessous, ou répondez « Pas de devis ».",
        "max_photos": "Vous avez déjà ajouté {max} photos, le maximum.",
        "empty": "Je n'ai rien reçu. {question}",
        # quick replies (each one is understood by the parsers in both languages)
        "qr_today": "Aujourd'hui",
        "qr_yesterday": "Hier",
        "qr_yes": "Oui",
        "qr_no": "Non",
        "qr_dont_know": "Je ne sais pas",
        "qr_policy_unknown": "Je ne connais pas mon numéro / autre contrat",
        "qr_no_photo": "Pas de photo",
        "qr_photos_done": "C'est tout",
        "qr_no_quote": "Pas de devis",
        # transcript events
        "edited": "Modifié : {field} → {value}",
        "uploaded": "Fichier ajouté : {name}",
        "removed": "Retiré : {field}",
        "none": "aucune",
    },
    "en": {
        "welcome": (
            "Hello! I will help you report your claim, one question at a time. "
            "You can check everything before sending."
        ),
        "resumed": "I have kept the information you already entered in the form.",
        "noted_form": "Noted, you filled it in on the form.",
        "ask_policy_id": "What is your policy number?",
        "ask_incident_date": "When did it happen? (for example: “14/10/2026”, “14 October” or “yesterday”)",
        "ask_description": "Tell us what happened, in your own words.",
        "ask_incident_type": "What kind of incident was it? Choose an answer below.",
        "suggest_type": "From what you wrote, is it: “{type}”?",
        "ask_damaged_parts": "Which parts of the vehicle are damaged?",
        "ask_declared_amount": "How much are you claiming, in euros? (for example: “1,200 EUR”)",
        "ask_photos": (
            "Add photos of the damage if you have any (JPG or PNG, up to 10 MB, up to {max} photos). "
            "You can also continue without a photo."
        ),
        "photo_added": "Photo received ({n} of {max}). Add another one or answer “That's all”.",
        "ask_quote": "Do you have a repair quote? Add it (PDF or text, up to 10 MB) or continue without one.",
        "quote_added": "Quote received: {name}.",
        "ready": (
            "Thank you, everything is ready. Read the form on the page again (or “See my claim”), then click “Check and send”. "
            "Nothing is sent until you click. A claims handler always checks your file."
        ),
        "confirm_hint": (
            "To change something, correct it in the form on the page or type it here. To send, click “Check and send”."
        ),
        "noted": "Noted.",
        "ai_found": (
            "I picked up from what you wrote: {items}. Check these in the form on the page and correct them "
            "if needed."
        ),
        "ai_label": "AI-assisted reply — check the information",
        "date_unreadable": (
            "I did not understand the date. Write one date, for example “14/10/2026”, "
            "“14 October” or “yesterday”."
        ),
        "date_impossible": "This date does not exist. Check the day and month, for example “14/10/2026”.",
        "date_future": "This date is in the future. Give the day it happened, for example “yesterday”.",
        "date_too_old": "This date is too far back. Check the year, for example “14/10/2026”.",
        "amount_unreadable": "I did not understand the amount. Write one amount, for example “1,200 EUR”.",
        "amount_not_positive": "The amount must be more than zero, for example “1,200 EUR”.",
        "amount_too_high": "The amount must be under 1,000,000 EUR. Check the figure, for example “1,200 EUR”.",
        "type_unknown": "I did not recognise the kind of incident. Choose an answer below.",
        "policy_unreadable": "I did not find a policy number. Choose it from the list below.",
        "policy_unknown": "I found several policy numbers. Choose yours from the list below.",
        "policy_not_listed": "I cannot find this number among our policies. You can carry on: a claims handler will check your policy.",
        "policy_dont_know": "All right. You can carry on: a claims handler will find your policy.",
        "description_short": (
            "Describe what happened in at least one sentence, for example “A car hit my rear bumper at a red light.”"
        ),
        "description_long": "Your description is too long. Keep the main points, in 2000 characters at most.",
        "parts_unknown": "I did not recognise the damaged parts. Choose them from the list below.",
        "yes_no": "Answer “Yes” or “No”.",
        "use_photo_button": "To add a photo, use the button below, or answer “No photo”.",
        "use_quote_button": "To add a quote, use the button below, or answer “No quote”.",
        "max_photos": "You have already added {max} photos, the maximum.",
        "empty": "I received nothing. {question}",
        "qr_today": "Today",
        "qr_yesterday": "Yesterday",
        "qr_yes": "Yes",
        "qr_no": "No",
        "qr_dont_know": "I don't know",
        "qr_policy_unknown": "I don't know my number / other policy",
        "qr_no_photo": "No photo",
        "qr_photos_done": "That's all",
        "qr_no_quote": "No quote",
        "edited": "Changed: {field} → {value}",
        "uploaded": "File added: {name}",
        "removed": "Removed: {field}",
        "none": "none",
    },
}

FIELD_LABELS: dict[str, dict[str, str]] = {
    "fr": {
        "policy_id": "Contrat",
        "incident_date": "Date",
        "description": "Ce qui s'est passé",
        "incident_type": "Type d'incident",
        "damaged_parts": "Parties abîmées",
        "declared_amount": "Montant demandé",
        "photos": "Photos",
        "quote": "Devis de réparation",
    },
    "en": {
        "policy_id": "Policy",
        "incident_date": "Date",
        "description": "What happened",
        "incident_type": "Kind of incident",
        "damaged_parts": "Damaged parts",
        "declared_amount": "Amount claimed",
        "photos": "Photos",
        "quote": "Repair quote",
    },
}

TYPE_LABELS: dict[str, dict[str, str]] = {
    "fr": {
        "collision": "Collision",
        "glass": "Bris de glace",
        "theft": "Vol",
        "mechanical_failure": "Panne mécanique",
    },
    "en": {
        "collision": "Collision",
        "glass": "Broken glass",
        "theft": "Theft",
        "mechanical_failure": "Mechanical failure",
    },
}

PART_LABELS: dict[str, dict[str, str]] = {
    "fr": {
        "front": "avant",
        "rear": "arrière",
        "left": "gauche",
        "right": "droite",
        "side": "côté",
        "door": "portière",
        "bumper": "pare-chocs",
        "wing": "aile",
        "engine": "moteur",
        "glass": "vitre ou pare-brise",
        "headlight": "phare",
        "mirror": "rétroviseur",
        "bonnet": "capot",
        "boot": "coffre",
        "wheel": "roue",
    },
    "en": {
        "front": "front",
        "rear": "rear",
        "left": "left",
        "right": "right",
        "side": "side",
        "door": "door",
        "bumper": "bumper",
        "wing": "wing",
        "engine": "engine",
        "glass": "window or windscreen",
        "headlight": "headlight",
        "mirror": "mirror",
        "bonnet": "bonnet",
        "boot": "boot",
        "wheel": "wheel",
    },
}
