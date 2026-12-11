"""VeriClaim test interface.

    streamlit run streamlit_app.py

Analyse an official synthetic claim, or build a new claim with your own
estimate and photos, and see the decision with its evidence, fraud rules,
image checks and draft letter. Everything runs locally.
"""

from datetime import date
import json
import re
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory

import streamlit as st

from vericlaim.letter import draft_letter, format_eur
from vericlaim.pipeline import analyze_claim


ROOT = Path(__file__).resolve().parent
DATASET = ROOT / "data" / "synthetic-dataset"
SAMPLES = ROOT / "data" / "sample-claim"
OFFICIAL = {
    "CLM-SYN-001": "Collision latérale, devis cohérent",
    "CLM-SYN-002": "Choc avant, devis manquant",
    "CLM-SYN-003": "Déclaration et devis contradictoires",
    "CLM-SYN-004": "Panne mécanique",
}
DECISIONS = {"covered": "Couvert", "not_covered": "Non couvert", "undetermined": "Non tranché"}
ROUTES = {"automatic": "Automatique", "human_review": "Revue humaine", "fraud_review": "Revue fraude"}
RISKS = {"low": "Faible", "high": "Élevé", "unknown": "Non évalué"}
INCIDENT_TYPES = {"collision": "Collision", "mechanical_failure": "Panne mécanique", "theft": "Vol"}
IMAGE_STATUS = {"consistent": "cohérentes avec la déclaration et le devis", "inconsistent": "contradiction détectée",
                "insufficient": "insuffisantes pour vérifier le dommage", "undetermined": "zone ou dommage indéterminé"}
ANOMALIES = {
    "required_photo_unusable": "Photo requise inexploitable",
    "optional_photo_unusable": "Photo facultative inexploitable",
    "no_damage_on_declared_zone": "Aucun dommage visible sur la zone déclarée",
    "damage_in_other_zone": "Dommage sur une autre zone",
    "estimate_unavailable": "Devis indisponible",
}
RULES = {
    "estimate_before_incident": "Devis antérieur au sinistre",
    "amount_gap": "Écart de montant",
    "zone_mismatch": "Zone du devis incohérente",
    "recent_policy": "Police récente",
}
IMAGE_KINDS = {"synthetic_annotation": "Illustration synthétique", "real_photo": "Photo réelle"}
QUALITY = {"ok": "Exploitable", "low_quality": "Qualité insuffisante", "unreadable": "Illisible",
           "missing": "Absente", "invalid": "Invalide ou refusée"}
SOURCE_TYPES = {"form": "Formulaire", "pdf": "Devis", "contract": "Contrat", "image": "Image"}
ESTIMATE_STATUS = {"missing": "absent", "invalid": "invalide", "unreadable": "illisible",
                   "no_text": "sans texte lisible", "ambiguous": "plusieurs devis"}
CLAUSES = {
    "C-01": ("Dommages collision", "Couverts pendant la période de la police, si le dommage correspond à l'événement déclaré."),
    "C-02": ("Panne mécanique", "Exclue de la garantie collision en l'absence de collision assurée."),
    "C-03": ("Exigence de preuve", "Une preuve manquante impose une revue humaine ; ce n'est pas un signal de fraude."),
    "C-04": ("Revue fraude", "Des contradictions imposent une revue ; un signal n'est jamais une preuve."),
    "C-05": ("Franchise", "Déduite du montant éligible quand le sinistre est accepté."),
}
# Status: label, Streamlit alert, Material icon, headline, one-line consequence.
STATUS = {
    "covered": ("Couvert", "success", ":material/check_circle:", None,
                "Décision automatique : la police est active et le devis est lu."),
    "not_covered": ("Non couvert", "info", ":material/block:", "Sinistre non couvert",
                    "Décision automatique, avec la clause du contrat qui s'applique."),
    "human_review": ("Revue humaine", "warning", ":material/person_search:", "Points à vérifier avant de statuer",
                     "Le système ne tranche pas : un gestionnaire reprend le dossier."),
    "fraud_review": ("Revue fraude", "error", ":material/policy:", "Vérifications avant toute décision",
                     "Le dossier n'est ni accepté ni refusé : un gestionnaire spécialisé vérifie."),
}

st.set_page_config(page_title="VeriClaim, analyse de sinistres", page_icon=":material/policy:", layout="wide")
st.session_state.setdefault("custom_result", None)


@st.cache_data(max_entries=8)
def analyse_official(claim_id: str) -> dict:
    return analyze_claim(DATASET, claim_id)


def analyse_custom(form: dict, uploads: list, samples: list[str]) -> dict:
    """Run the real pipeline on a temporary copy of the dataset holding one new claim."""
    with TemporaryDirectory() as temp:
        data = Path(temp) / "data"
        dataset = data / "synthetic-dataset"
        files = data / "uploads"
        shutil.copytree(DATASET, dataset)
        files.mkdir(parents=True)
        attachments = []

        def free_name(name: str) -> str:
            """Keep the original file name; add -2, -3… only when two files share it."""
            path, number = Path(Path(name).name or "fichier"), 1
            candidate = path.name
            while (files / candidate).exists():
                number += 1
                candidate = f"{path.stem}-{number}{path.suffix}"
            return candidate

        for upload in uploads:
            name = free_name(upload.name)
            (files / name).write_bytes(upload.getvalue())
            attachments.append(f"../uploads/{name}")
        for sample in samples:
            name = free_name(sample)
            shutil.copyfile(SAMPLES / sample, files / name)
            attachments.append(f"../uploads/{name}")
        claim = {
            "claim_id": "CLM-TEST-001",
            "policy_id": form["policy_id"],
            "incident": {"date": form["date"], "type": form["type"], "description": form["description"]},
            "estimated_amount_eur": form["amount"],
            "attachments": attachments,
            "reported_by": "policyholder",
        }
        (dataset / "claims.json").write_text(json.dumps([claim]), encoding="utf-8")
        return analyze_claim(dataset, "CLM-TEST-001")


def clean(text: str) -> str:
    """Show uploaded files by their own name, not by their temporary folder."""
    return text.replace("../uploads/", "")


COVERAGES = {"collision_damage": "dommages collision", "third_party_liability": "responsabilité civile",
             "theft": "vol", "glass": "bris de glace"}


def french(text: str) -> str:
    """Display-only French formatting: 2026-11-17 -> 17/11/2026, 1850 EUR -> 1 850 €, 136.9 -> 136,9.

    The evidence store keeps its original text; only what the screen shows changes.
    """
    text = clean(text)
    text = re.sub(r"\b(\d{4})-(\d{2})-(\d{2})\b", r"\3/\2/\1", text)
    text = re.sub(r"\b(\d+(?:\.\d+)?) EUR\b", lambda m: euros(float(m.group(1))), text)
    text = re.sub(r"(?<=\d)\.(?=\d)", ",", text)
    for code, label in COVERAGES.items():
        text = re.sub(rf"\b{code}\b", label, text)
    return text


def euros(amount) -> str:
    return format_eur(amount).replace(" EUR", " €")


def number(value, digits=2) -> str:
    return f"{value:.{digits}f}".replace(".", ",")


def french_date(iso: str) -> str:
    year, month, day = iso.split("-")
    return f"{day}/{month}/{year}"


def status_of(decision: dict) -> str:
    if decision["route"] in ("fraud_review", "human_review"):
        return decision["route"]
    return "covered" if decision["decision"] == "covered" else "not_covered"


def badges(evidence_ids: list[str]) -> str:
    """Evidence ids as code, contract clauses as blue badges."""
    parts = []
    for identifier in dict.fromkeys(evidence_ids):
        if identifier.startswith("ev-contract-c-"):
            parts.append(f":blue-badge[C-{identifier.rsplit('-', 1)[-1]}]")
        else:
            parts.append(f"`{identifier}`")
    return " ".join(parts)


def reasons(result: dict) -> list[tuple[str, list[str]]]:
    """Numbered statements for "Pourquoi cette décision", each with the evidence behind it."""
    decision, store = result["decision"], result["evidence_store"]
    facts = {fact["evidence_id"]: fact for fact in store["evidences"]}
    route = decision["route"]
    if route == "fraud_review":
        fired = [r for r in store["fraud"].get("rules", []) if r["fired"]]
        return [(r["reason"], r["evidence_ids"] + ["ev-contract-c-04"]) for r in fired] or [
            (decision["explanation"], decision["citations"])]
    if route == "human_review":
        items = []
        if "ev-estimate-status" in facts:
            items.append((facts["ev-estimate-status"]["claim"] + " La clause C-03 exige une preuve suffisante.",
                          ["ev-estimate-status", "ev-contract-c-03"]))
        for anomaly in (store.get("image_consistency") or {}).get("anomalies", []):
            if anomaly["severity"] == "review" and anomaly["code"] != "estimate_unavailable":
                items.append((anomaly["reason"], anomaly["evidence_ids"]))
        if "description" in decision["explanation"] and not items:
            items.append((decision["explanation"], decision["citations"]))
        return items or [(decision["explanation"], decision["citations"])]
    if decision["decision"] == "covered":
        policy = facts["ev-policy-terms"]["attributes"]
        incident = facts["ev-form-incident"]["attributes"]
        estimate = facts["ev-doc-repair-estimate"]["attributes"]
        return [
            (f"La police couvre les dommages collision du {french_date(policy['effective_from'])} au "
             f"{french_date(policy['effective_to'])} ; le sinistre du {french_date(incident['incident_date'])} est dans la période.",
             ["ev-policy-terms", "ev-form-incident", "ev-contract-c-01"]),
            (f"Le devis du {french_date(estimate['estimate_date'])} indique {euros(estimate['amount_eur'])} TTC.",
             ["ev-doc-repair-estimate"]),
            (f"La franchise de {euros(policy['deductible_eur'])} prévue par la police est déduite : "
             f"{euros(decision['eligible_amount_eur'])} sont pris en charge.",
             ["ev-policy-terms", "ev-contract-c-05"]),
        ]
    return [(decision["explanation"], decision["citations"])]


def case_summary(result: dict) -> str:
    facts = {fact["evidence_id"]: fact for fact in result["evidence_store"]["evidences"]}
    incident = facts.get("ev-form-incident", {}).get("attributes", {})
    amount = facts.get("ev-form-estimated-amount", {}).get("attributes", {}).get("amount_eur")
    policy = facts.get("ev-policy-terms", {}).get("source_ref", "").split("/")[-1]
    parts = []
    if incident.get("incident_date"):
        parts.append(f"Sinistre du {french_date(incident['incident_date'])}")
    if incident.get("incident_type"):
        parts.append(INCIDENT_TYPES.get(incident["incident_type"], incident["incident_type"]).lower())
    if policy:
        parts.append(f"police `{policy}`")
    if amount is not None:
        parts.append(f"{euros(amount)} déclarés")
    return " · ".join(parts)


def show_side(result: dict) -> None:
    decision, store = result["decision"], result["evidence_store"]
    facts = {fact["evidence_id"]: fact for fact in store["evidences"]}

    with st.container(border=True):
        st.markdown("**Pièces du dossier**")
        lines = []
        if "ev-form-incident" in facts:
            lines.append(":material/description: Déclaration — :green[validée]")
        elif "ev-input-invalid" in facts:
            lines.append(":material/description: Déclaration — :orange[invalide]")
        if "ev-doc-repair-estimate" in facts:
            estimate = facts["ev-doc-repair-estimate"]
            lines.append(f":material/receipt_long: `{Path(estimate['source_ref'].split('#')[0]).name}` — :green[lu], "
                         f"{euros(estimate['attributes']['amount_eur'])} du {french_date(estimate['attributes']['estimate_date'])}")
        elif "ev-estimate-status" in facts:
            state = facts["ev-estimate-status"]["attributes"]["status"]
            lines.append(f":material/receipt_long: Devis — :orange[{ESTIMATE_STATUS.get(state, state)}]")
        for observation in (store.get("image_consistency") or {}).get("observations", []):
            quality = QUALITY.get(observation["quality"], observation["quality"])
            colour = "green" if observation["quality"] == "ok" else "orange"
            lines.append(f":material/image: `{Path(observation['source_ref'] or '').name}` — :{colour}[{quality.lower()}]")
        st.markdown("  \n".join(lines) or "Aucune pièce.")

    cited = [c for c in decision["clause_ids"] if c in CLAUSES]
    if cited:
        with st.container(border=True):
            st.markdown("**Clauses citées**")
            for clause in cited:
                title, summary = CLAUSES[clause]
                st.markdown(f":blue-badge[{clause}] **{title}**  \n{summary}")

    with st.container(border=True):
        st.markdown("**Traçabilité**")
        st.markdown(
            f":material/check: {len(decision['citations'])} citations vérifiées dans le registre  \n"
            ":material/check: Arbitre aveugle : décision prise sur le registre seul  \n"
            ":material/check: Aucun appel à un service externe"
        )
    st.download_button(
        "Télécharger le registre JSON",
        json.dumps(result, ensure_ascii=False, indent=2),
        file_name=f"{decision['claim_id']}.json",
        mime="application/json",
        icon=":material/download:",
        width="stretch",
    )


RASTER_SUFFIXES = {".jpg", ".jpeg", ".png", ".webp"}


def show_thumbnails(observations: list[dict], image_files: dict) -> None:
    """Show the analysed pictures that the pipeline could decode.

    Only raster photos and the repository's own SVG illustrations are passed in
    image_files: an uploaded SVG is never rendered, whatever its status.
    """
    shown = [(o, image_files.get(Path(o["source_ref"] or "").name)) for o in observations
             if o["quality"] in ("ok", "low_quality")]
    shown = [(o, data) for o, data in shown if data is not None]
    if not shown:
        return
    st.markdown("**Pièces analysées**")
    with st.container(horizontal=True):
        for observation, data in shown:
            name = Path(observation["source_ref"]).name
            kind = IMAGE_KINDS.get(observation["kind"], observation["kind"]).lower()
            quality = QUALITY.get(observation["quality"], observation["quality"]).lower()
            st.image(data, caption=f"{name} · {kind} · {quality}", width=260,
                     alt=f"{name}, {kind} jugée {quality}")


def official_images(result: dict) -> dict:
    """Pictures of an official claim: the repository's own sample files."""
    files = {}
    for fact in result["evidence_store"]["evidences"]:
        if fact["source_type"] == "image":
            path = (DATASET / fact["source_ref"]).resolve()
            if path.is_file() and path.is_relative_to(ROOT / "data"):
                files[path.name] = path.read_text(encoding="utf-8") if path.suffix == ".svg" else path.read_bytes()
    return files


def show_result(result: dict, image_files: dict | None = None) -> None:
    decision = result["decision"]
    store = result["evidence_store"]
    facts = {fact["evidence_id"]: fact for fact in store["evidences"]}
    key = status_of(decision)
    label, alert_kind, icon, headline, consequence = STATUS[key]
    amount = decision["eligible_amount_eur"]
    score = decision["fraud_score"]

    main, side = st.columns([2, 1], gap="large")
    with main:
        with st.container(border=True):
            getattr(st, alert_kind)(consequence, title=label, icon=icon)
            st.header(headline or f"Collision couverte, {euros(amount)} pris en charge", anchor=False)
            if key == "covered":
                estimate = facts["ev-doc-repair-estimate"]["attributes"]["amount_eur"]
                deductible = facts["ev-policy-terms"]["attributes"]["deductible_eur"]
                st.markdown(f"Devis **{euros(estimate)}** − franchise **{euros(deductible)}** :blue-badge[C-05] "
                            f"= **{euros(amount)} pris en charge**")
            # A 2 x 2 grid: four columns truncated "Revue humaine" in a narrow window;
            # columns still stack on a phone.
            decision_col, route_col = st.columns(2)
            risk_col, amount_col = st.columns(2)
            decision_col.metric("Décision", DECISIONS.get(decision["decision"], decision["decision"]), border=True)
            route_col.metric("Route", ROUTES.get(decision["route"], decision["route"]), border=True)
            risk_col.metric(
                "Risque de fraude",
                RISKS.get(decision["fraud_risk"], decision["fraud_risk"]),
                delta=None if score is None else f"score {number(score)}",
                delta_color="off",
                delta_arrow="off",
                border=True,
            )
            amount_col.metric("Montant pris en charge", "—" if amount is None else euros(amount), border=True)
            if score is not None:
                st.progress(min(1.0, score), text=f"Score de fraude {number(score)} · seuil de revue 0,50")

        with st.container(border=True):
            st.markdown("**Pourquoi cette décision**")
            for index, (text, evidence_ids) in enumerate(reasons(result), start=1):
                st.markdown(f"**{index}.** {french(text)}  \n{badges(evidence_ids)}")
            if key == "fraud_review":
                st.caption("Un score élevé n'accuse personne : selon la clause C-04, un signal de fraude n'est pas une "
                           "preuve. Il demande seulement une vérification humaine.")
    with side:
        show_side(result)

    rules = store["fraud"].get("rules", [])
    fired = [rule for rule in rules if rule["fired"]]
    observations = (store.get("image_consistency") or {}).get("observations", [])
    cited = sum(fact["evidence_id"] in decision["citations"] for fact in store["evidences"])
    evidence_tab, fraud_tab, image_tab, letter_tab, json_tab = st.tabs([
        f"Preuves {len(store['evidences'])} · {cited} citées",
        f"Fraude {len(fired)}/{len(rules)}" if rules else "Fraude · non évaluée",
        f"Images {len(observations)}",
        "Lettre",
        "JSON",
    ])
    with evidence_tab:
        st.dataframe(
            [
                {
                    "Citée": "● oui" if fact["evidence_id"] in decision["citations"] else "○",
                    "Identifiant": fact["evidence_id"],
                    "Type": SOURCE_TYPES.get(fact["source_type"], fact["source_type"]),
                    "Constat": french(fact["claim"]),
                    "Source": clean(fact.get("source_ref", "")),
                    "Confiance": number(fact["confidence"]),
                }
                for fact in store["evidences"]
            ],
            hide_index=True,
            column_config={
                "Citée": st.column_config.TextColumn(width="small"),
                "Constat": st.column_config.TextColumn(width="large"),
            },
            alt="Registre de preuves du dossier ; la colonne Citée marque les preuves utilisées par la décision",
        )
    with fraud_tab:
        if rules:
            composition = " + ".join([number(0.1)] + [number(rule["weight"]) for rule in fired])
            st.markdown(f"**Composition du score** · `{composition} = {number(store['fraud']['score'])}`")
            st.progress(min(1.0, store["fraud"]["score"]), text="Seuil de revue fraude : 0,50")
            st.dataframe(
                [
                    {
                        "Règle": RULES.get(rule["rule_id"], rule["rule_id"]),
                        "Poids": number(rule["weight"]),
                        "État": "● Déclenchée" if rule["fired"] else "○ Non déclenchée",
                        "Motif": french(rule["reason"] or ""),
                        "Preuves": ", ".join(rule["evidence_ids"]) if rule["fired"] else "",
                    }
                    for rule in rules
                ],
                hide_index=True,
                column_config={
                    "Règle": st.column_config.TextColumn(width="medium"),
                    "Poids": st.column_config.TextColumn(width="small"),
                    "État": st.column_config.TextColumn(width="small"),
                    "Motif": st.column_config.TextColumn(width="large"),
                    "Preuves": st.column_config.TextColumn(width="medium"),
                },
                alt="Règles de fraude, déclenchées ou non, avec leur poids et leur motif",
            )
            st.caption("Score = 0,10 + poids des règles déclenchées, plafonné à 0,95. À partir de 0,50 : revue fraude, jamais refus.")
        else:
            st.info("Le score de fraude n'est pas évalué : une pièce manque ou une donnée est invalide.")
    with image_tab:
        images = store.get("image_consistency") or {}
        if not images.get("observations"):
            st.info("Aucune image dans ce dossier.")
        else:
            st.markdown(f"**Images :** {IMAGE_STATUS.get(images['status'], images['status'])}")
            for anomaly in images.get("anomalies", []):
                show = st.warning if anomaly["severity"] == "review" else st.info
                show(clean(anomaly["reason"] + (f" {anomaly['action']}" if anomaly.get("action") else "")),
                     title=ANOMALIES.get(anomaly["code"], anomaly["code"]))
            st.dataframe(
                [
                    {"Preuve": o["evidence_id"], "Fichier": clean(o["source_ref"] or ""),
                     "Nature": IMAGE_KINDS.get(o["kind"], o["kind"]),
                     "Qualité": QUALITY.get(o["quality"], o["quality"]), "Zone": o["zone"], "Dommage": o["damage"]}
                    for o in images["observations"]
                ],
                hide_index=True,
                alt="Observations sur chaque image : nature, qualité, zone et dommage lus",
            )
            show_thumbnails(images["observations"], image_files or {})
    with letter_tab:
        try:
            st.code(clean(draft_letter(result)), language=None, wrap_lines=True)
        except ValueError as error:
            st.error(str(error), title="Lettre bloquée")
    with json_tab:
        st.json(result, expanded=1)


st.title("VeriClaim", anchor=False)
st.caption("Analyse de sinistres automobiles · décision explicable et traçable · traitement local, aucune pièce envoyée à l'extérieur")

mode = st.segmented_control(
    "Dossier à analyser",
    ["Dossier officiel", "Nouveau dossier"],
    default="Dossier officiel",
    key="mode",
)

if mode == "Nouveau dossier":
    policies = json.loads((DATASET / "policies.json").read_text(encoding="utf-8"))
    policy_ids = [p["policy_id"] for p in policies] + ["POL-INCONNUE"]
    sample_files = sorted(p.name for p in SAMPLES.iterdir() if p.suffix in {".txt", ".svg"})
    with st.form("new_claim"):
        left, right = st.columns(2)
        with left:
            incident_date = st.date_input("Date du sinistre", value=date(2026, 11, 17), format="DD/MM/YYYY", key="new_date")
            incident_type = st.selectbox("Type de sinistre", list(INCIDENT_TYPES), format_func=INCIDENT_TYPES.get, key="new_type")
            amount = st.number_input("Montant déclaré (EUR)", min_value=0, value=1850, step=50, key="new_amount")
            policy_id = st.selectbox("Police", policy_ids, key="new_policy")
        with right:
            description = st.text_area("Description du sinistre", value="Lateral impact while parking.", key="new_description",
                                       help="Mentionner la zone touchée : avant, arrière, gauche, droite, portière, pare-chocs…")
            uploads = st.file_uploader(
                "Devis (.txt, .pdf) et photos (.jpg, .png, .webp, .svg)",
                type=["txt", "pdf", "jpg", "jpeg", "png", "webp", "svg"],
                accept_multiple_files=True,
                key="new_uploads",
            )
            samples = st.multiselect("Ou pièces d'exemple du dépôt", sample_files, key="new_samples")
        submitted = st.form_submit_button("Analyser le dossier", icon=":material/play_arrow:", type="primary", key="analyse")
    if submitted:
        form = {"date": incident_date.isoformat(), "type": incident_type, "description": description,
                "amount": int(amount), "policy_id": policy_id}
        with st.spinner("Analyse en cours…"):
            st.session_state.custom_result = analyse_custom(form, uploads or [], samples)
        names = [upload.name for upload in uploads or []] + list(samples)
        # Raster uploads can be shown; uploaded SVGs never are. Sample SVGs come from the repository.
        st.session_state.custom_images = {
            Path(upload.name).name: upload.getvalue()
            for upload in uploads or [] if Path(upload.name).suffix.lower() in RASTER_SUFFIXES
        } | {sample: (SAMPLES / sample).read_text(encoding="utf-8") for sample in samples if sample.endswith(".svg")}
        st.session_state.custom_inputs = (
            f"Pièces analysées : {', '.join(names) if names else 'aucune'} · "
            f"sinistre du {incident_date.strftime('%d/%m/%Y')} · {INCIDENT_TYPES[incident_type].lower()} · "
            f"{euros(int(amount))} déclarés · police {policy_id}"
        )
    if st.session_state.custom_result:
        st.subheader("Nouveau dossier · résultat de ton analyse", anchor=False)
        st.info(
            st.session_state.get("custom_inputs", ""),
            title="Résultat de la dernière analyse",
            icon=":material/fact_check:",
        )
        st.caption("Si tu changes une pièce ou un champ, clique à nouveau sur « Analyser le dossier ».")
        show_result(st.session_state.custom_result, st.session_state.get("custom_images", {}))
    else:
        st.info("Remplis le formulaire puis clique sur « Analyser le dossier ».")
else:
    claim_id = st.selectbox("Dossier officiel", list(OFFICIAL), format_func=lambda c: f"{c} · {OFFICIAL[c]}", key="claim")
    official = analyse_official(claim_id)
    st.subheader(f"Dossier officiel {claim_id}", anchor=False)
    st.caption(case_summary(official))
    show_result(official, official_images(official))
