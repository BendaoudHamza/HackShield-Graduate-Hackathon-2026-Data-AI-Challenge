"""VeriClaim test interface.

    streamlit run streamlit_app.py

Analyse an official synthetic claim, or build a new claim with your own
estimate and photos, and see the decision with its evidence, fraud rules,
image checks and draft letter. Everything runs locally.
"""

from datetime import date
import json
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


def euros(amount) -> str:
    return format_eur(amount).replace(" EUR", " €")


def show_result(result: dict) -> None:
    decision = result["decision"]
    store = result["evidence_store"]
    facts = {fact["evidence_id"]: fact for fact in store["evidences"]}

    with st.container(horizontal=True):
        st.metric("Décision", DECISIONS.get(decision["decision"], decision["decision"]), border=True, height="stretch")
        st.metric("Route", ROUTES.get(decision["route"], decision["route"]), border=True, height="stretch")
        score = decision["fraud_score"]
        st.metric(
            "Risque de fraude",
            RISKS.get(decision["fraud_risk"], decision["fraud_risk"]),
            delta=None if score is None else f"score {score:.2f}".replace(".", ","),
            delta_color="off",
            delta_arrow="off",
            border=True,
            height="stretch",
        )
        amount = decision["eligible_amount_eur"]
        st.metric("Montant pris en charge", "—" if amount is None else euros(amount), border=True, height="stretch")

    alert = {"automatic": st.success, "human_review": st.warning, "fraud_review": st.error}[decision["route"]]
    alert(clean(decision["explanation"]), title="Pourquoi cette décision")
    if decision["clause_ids"]:
        st.caption("Clauses citées : " + ", ".join(decision["clause_ids"]))

    evidence_tab, fraud_tab, image_tab, letter_tab, json_tab = st.tabs(
        ["Preuves citées", "Fraude", "Images", "Lettre", "JSON complet"]
    )
    with evidence_tab:
        st.dataframe(
            [
                {
                    "Citée": "oui" if fact["evidence_id"] in decision["citations"] else "",
                    "Identifiant": fact["evidence_id"],
                    "Type": fact["source_type"],
                    "Source": clean(fact.get("source_ref", "")),
                    "Constat": clean(fact["claim"]),
                    "Confiance": fact["confidence"],
                }
                for fact in store["evidences"]
            ],
            hide_index=True,
            alt="Registre de preuves du dossier ; la colonne Citée marque les preuves utilisées par la décision",
        )
    with fraud_tab:
        rules = store["fraud"].get("rules", [])
        if rules:
            st.dataframe(
                [
                    {
                        "Règle": RULES.get(rule["rule_id"], rule["rule_id"]),
                        "Poids": rule["weight"],
                        "Déclenchée": "oui" if rule["fired"] else "non",
                        "Motif": rule["reason"] or "",
                        "Preuves": ", ".join(rule["evidence_ids"]) if rule["fired"] else "",
                    }
                    for rule in rules
                ],
                hide_index=True,
                alt="Règles de fraude, déclenchées ou non, avec leur poids et leur motif",
            )
            st.caption("Score = 0,1 + poids des règles déclenchées, plafonné à 0,95. À partir de 0,5 : revue fraude, jamais refus.")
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
    with letter_tab:
        try:
            st.code(clean(draft_letter(result)), language=None, wrap_lines=True)
        except ValueError as error:
            st.error(str(error), title="Lettre bloquée")
    with json_tab:
        st.json(result, expanded=1)


st.title("VeriClaim", anchor=False)
st.caption("Décision explicable et traçable pour un sinistre automobile. Tout tourne en local, sans service externe.")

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
        st.session_state.custom_inputs = (
            f"Pièces analysées : {', '.join(names) if names else 'aucune'} · "
            f"sinistre du {incident_date.strftime('%d/%m/%Y')} · {INCIDENT_TYPES[incident_type].lower()} · "
            f"{euros(int(amount))} déclarés · police {policy_id}"
        )
    if st.session_state.custom_result:
        st.info(
            st.session_state.get("custom_inputs", ""),
            title="Résultat de la dernière analyse",
            icon=":material/fact_check:",
        )
        st.caption("Si tu changes une pièce ou un champ, clique à nouveau sur « Analyser le dossier ».")
        show_result(st.session_state.custom_result)
    else:
        st.info("Remplis le formulaire puis clique sur « Analyser le dossier ».")
else:
    claim_id = st.selectbox("Dossier officiel", list(OFFICIAL), format_func=lambda c: f"{c} · {OFFICIAL[c]}", key="claim")
    show_result(analyse_official(claim_id))
