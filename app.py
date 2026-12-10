import os
import sys
import html
from pathlib import Path

from dotenv import load_dotenv
import streamlit as st

# -----------------------------------------------------------------------------
# Initialisation
# -----------------------------------------------------------------------------
BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env")
sys.path.insert(0, str(BASE_DIR / "src"))

from vericlaim.orchestrator import build_store_for
from vericlaim.rules import apply_rules
from vericlaim.garde_fou import expected_decision
from vericlaim.arbiter import arbiter
from vericlaim.agents.image_agent import parse_photo
from vericlaim.llm import vision_from_env

st.set_page_config(
    page_title="VeriClaim | AXA",
    page_icon=str(BASE_DIR / "assets" / "logo_axa.webp"),
    layout="wide",
    initial_sidebar_state="expanded",
)

# Palette AXA
AXA_BLUE = "#00008F"
AXA_RED = "#E30613"

# -----------------------------------------------------------------------------
# Design / CSS
# -----------------------------------------------------------------------------
st.markdown(
    """
    <style>
    @import url('https://fonts.googleapis.com/css2?family=DM+Sans:wght@400;500;600;700;800&display=swap');

    :root {
        --axa-blue: #00008F;
        --axa-red: #E30613;
        --ink: #172033;
        --muted: #687386;
        --line: #E7EAF1;
        --surface: #FFFFFF;
        --soft: #F5F7FC;
    }

    html, body, [class*="css"] {
        font-family: 'DM Sans', sans-serif;
    }

    .stApp {
        background: linear-gradient(180deg, #F7F8FC 0%, #FFFFFF 42%);
        color: var(--ink);
    }

    .block-container {
        max-width: 1450px;
        padding-top: 1.6rem;
        padding-bottom: 3rem;
    }

    [data-testid="stSidebar"] {
        background: #F1F3FA;
        border-right: 1px solid #E3E7F0;
    }
    [data-testid="stSidebar"] [data-testid="stMarkdownContainer"] p {
        color: #39445A;
    }

    h1, h2, h3 { color: var(--axa-blue) !important; letter-spacing: -0.035em; }
    h1 { font-weight: 800 !important; }
    h2, h3 { font-weight: 700 !important; }
    p, label { color: var(--ink); }

    .hero {
        background: linear-gradient(115deg, #FFFFFF 0%, #F1F3FF 100%);
        border: 1px solid #E6E9F4;
        border-radius: 20px;
        padding: 1.25rem 1.5rem;
        margin-bottom: 1.35rem;
        box-shadow: 0 8px 26px rgba(13, 28, 87, 0.055);
    }
    .hero-kicker {
        color: var(--axa-red);
        text-transform: uppercase;
        letter-spacing: .13em;
        font-size: .72rem;
        font-weight: 800;
        margin-bottom: .35rem;
    }
    .hero-title {
        color: var(--axa-blue);
        font-size: clamp(1.6rem, 3vw, 2.35rem);
        line-height: 1.1;
        font-weight: 800;
        margin: 0;
    }
    .hero-subtitle {
        color: #59657A;
        font-size: .98rem;
        margin-top: .55rem;
        margin-bottom: 0;
    }
    .section-eyebrow {
        color: var(--axa-red);
        font-size: .72rem;
        font-weight: 800;
        letter-spacing: .12em;
        text-transform: uppercase;
        margin-bottom: .15rem;
    }
    .metric-card {
        background: #FFFFFF;
        border: 1px solid #E8EBF3;
        border-top: 4px solid var(--axa-blue);
        border-radius: 15px;
        padding: 1.15rem 1.2rem;
        min-height: 126px;
        box-shadow: 0 7px 20px rgba(17, 30, 80, .055);
    }
    .metric-label {
        color: #778196;
        font-size: .72rem;
        font-weight: 800;
        text-transform: uppercase;
        letter-spacing: .09em;
        margin-bottom: .65rem;
    }
    .metric-value {
        color: var(--axa-blue);
        font-size: clamp(1.1rem, 2vw, 1.55rem);
        line-height: 1.2;
        font-weight: 800;
        overflow-wrap: anywhere;
    }
    .metric-caption {
        color: #7B8495;
        font-size: .78rem;
        margin-top: .45rem;
    }
    .panel {
        background: #FFFFFF;
        border: 1px solid #E8EBF3;
        border-radius: 16px;
        padding: 1rem 1.15rem;
        box-shadow: 0 5px 18px rgba(17, 30, 80, .04);
        margin: .5rem 0 1rem 0;
    }
    .status-pill {
        display: inline-block;
        padding: .32rem .7rem;
        border-radius: 999px;
        font-size: .76rem;
        font-weight: 800;
        background: #FFF0F1;
        color: var(--axa-red);
    }
    .status-pill.ok {
        background: #EAF7F0;
        color: #167447;
    }

    .stButton > button {
        background: var(--axa-blue);
        color: #FFFFFF;
        border: 1px solid var(--axa-blue);
        border-radius: 10px;
        padding: .62rem 1.15rem;
        font-weight: 700;
        min-height: 2.75rem;
        transition: all .18s ease;
    }
    .stButton > button:hover {
        background: var(--axa-red);
        border-color: var(--axa-red);
        color: #FFFFFF;
        transform: translateY(-1px);
        box-shadow: 0 5px 14px rgba(227, 6, 19, .18);
    }
    .stButton > button:focus:not(:active) {
        border-color: var(--axa-red);
        color: #FFFFFF;
    }
    [data-testid="stFileUploader"] section {
        border: 1.5px dashed #B9C1D8;
        border-radius: 14px;
        background: #FAFBFF;
    }
    [data-testid="stDataFrame"], [data-testid="stTable"] {
        border: 1px solid var(--line);
        border-radius: 10px;
        overflow: hidden;
    }
    hr { border-color: #E6E9F1; }
    </style>
    """,
    unsafe_allow_html=True,
)


def safe(value):
    """Évite d'injecter du contenu dynamique non échappé dans le HTML."""
    return html.escape(str(value))


def metric_card(label, value, caption="", value_color=None):
    color_style = f"color:{value_color};" if value_color else ""
    st.markdown(
        f"""
        <div class="metric-card">
            <div class="metric-label">{safe(label)}</div>
            <div class="metric-value" style="{color_style}">{safe(value)}</div>
            <div class="metric-caption">{safe(caption)}</div>
        </div>
        """,
        unsafe_allow_html=True,
    )


def section_heading(eyebrow, title):
    st.markdown(
        f'<div class="section-eyebrow">{safe(eyebrow)}</div><h3 style="margin-top:0">{safe(title)}</h3>',
        unsafe_allow_html=True,
    )


# -----------------------------------------------------------------------------
# En-tête
# -----------------------------------------------------------------------------
logo_path = BASE_DIR / "assets" / "logo_axa.webp"
col_logo, col_header = st.columns([1, 7], vertical_alignment="center")
with col_logo:
    if logo_path.exists():
        st.image(str(logo_path), width=105)
with col_header:
    st.markdown(
        """
        <div class="hero">
            <div class="hero-kicker">AXA · Intelligence & automatisation</div>
            <div class="hero-title">VeriClaim</div>
            <p class="hero-subtitle">Plateforme d'analyse et d'arbitrage traçable des sinistres automobiles.</p>
        </div>
        """,
        unsafe_allow_html=True,
    )

# -----------------------------------------------------------------------------
# Navigation
# -----------------------------------------------------------------------------
st.sidebar.markdown("## VeriClaim")
st.sidebar.caption("Espace de démonstration AXA")
st.sidebar.markdown("---")
st.sidebar.markdown("**NAVIGATION**")
mode = st.sidebar.radio(
    "Choisir un parcours",
    ["Dossiers de test AXA", "Analyse d'image"],
    label_visibility="collapsed",
)
st.sidebar.markdown("---")
st.sidebar.caption("Prototype de décision assistée · Les décisions sensibles restent soumises à validation humaine.")

# -----------------------------------------------------------------------------
# MODE 1 : DOSSIERS DE TEST
# -----------------------------------------------------------------------------
if mode == "Dossiers de test AXA":
    section_heading("Arbitrage automatisé", "Analyse des dossiers synthétiques")
    st.write("Sélectionnez un dossier pour lancer l'extraction des preuves, l'application des règles et l'arbitrage.")

    claim_id = st.selectbox(
        "Dossier à analyser",
        ["CLM-SYN-001", "CLM-SYN-002", "CLM-SYN-003", "CLM-SYN-004"],
    )

    if st.button("Lancer l'arbitrage", type="primary", use_container_width=False):
        with st.spinner("Analyse du dossier et calcul de la décision..."):
            try:
                result = build_store_for(claim_id)
                store = result.store
                rules = apply_rules(store)
                verdict = expected_decision(store, rules)
                decision = arbiter(store, clauses=[], rules=rules, verdict=verdict)

                st.success("Analyse terminée.")
                section_heading("Synthèse", f"Résultat du dossier {claim_id}")

                col1, col2, col3 = st.columns(3)
                with col1:
                    metric_card("Décision", decision.decision.upper(), "Décision proposée")
                with col2:
                    metric_card("Circuit", decision.route.replace("_", " ").upper(), "Orientation du dossier")
                with col3:
                    fraud_color = AXA_RED if decision.fraud_score > 0.5 else "#167447"
                    metric_card("Score de fraude", f"{decision.fraud_score:.2f}", "Score estimé", fraud_color)

                st.markdown("### Explication de la décision")
                st.info(decision.explanation)

                section_heading("Traçabilité", "Preuves extraites")
                evidences_data = [
                    {"ID de preuve": e.evidence_id, "Type de source": e.source_type, "Contenu": e.claim}
                    for e in store.evidences
                ]
                if evidences_data:
                    st.dataframe(evidences_data, use_container_width=True, hide_index=True)
                else:
                    st.caption("Aucune preuve n'a été retournée pour ce dossier.")

                section_heading("Détails", "Calcul et références")
                detail1, detail2 = st.columns(2)
                with detail1:
                    st.markdown('<div class="panel">', unsafe_allow_html=True)
                    st.caption("MONTANT ÉLIGIBLE CALCULÉ")
                    st.markdown(f"### {safe(decision.eligible_amount_eur)} EUR")
                    st.markdown('</div>', unsafe_allow_html=True)
                with detail2:
                    st.markdown('<div class="panel">', unsafe_allow_html=True)
                    st.caption("CLAUSES CITÉES")
                    citations = ", ".join(map(str, decision.citations)) if decision.citations else "Aucune clause citée"
                    st.write(citations)
                    st.markdown('</div>', unsafe_allow_html=True)

                if decision.needs_human_review:
                    st.warning("Ce dossier nécessite une revue humaine en raison d'un risque ou d'une ambiguïté.")
                else:
                    st.success("Aucune revue humaine supplémentaire n'est signalée par le système.")

            except Exception as e:
                st.error(f"Erreur lors du traitement : {e}")

# -----------------------------------------------------------------------------
# MODE 2 : ANALYSE D'IMAGE
# -----------------------------------------------------------------------------
elif mode == "Analyse d'image":
    section_heading("Agent Vision", "Analyse visuelle d'un dommage")
    st.write("Importez une photo du véhicule pour extraire des éléments visuels utiles à l'analyse du sinistre.")

    uploaded_file = st.file_uploader(
        "Déposer une image du véhicule",
        type=["jpg", "jpeg", "png"],
        help="Formats acceptés : JPG et PNG.",
    )

    if uploaded_file is not None:
        col_img, col_analysis = st.columns([1.1, 1], gap="large")
        with col_img:
            st.markdown("**Image source**")
            st.image(uploaded_file, use_container_width=True)
        with col_analysis:
            st.markdown("**Analyse intelligente**")
            st.markdown(
                '<div class="panel">L’agent Vision examine l’image afin d’identifier la présence éventuelle d’un dommage, sa zone et son niveau de gravité.</div>',
                unsafe_allow_html=True,
            )
            analyze_clicked = st.button("Analyser l'image", type="primary", use_container_width=True)

        if analyze_clicked:
            with st.spinner("L'agent Vision analyse l'image..."):
                try:
                    temp_dir = BASE_DIR / "data" / "demo" / "uploads"
                    temp_dir.mkdir(parents=True, exist_ok=True)
                    # On conserve uniquement le nom du fichier, sans chemin fourni par le navigateur.
                    safe_filename = Path(uploaded_file.name).name
                    temp_path = temp_dir / safe_filename
                    temp_path.write_bytes(uploaded_file.getbuffer())

                    vision = vision_from_env()
                    if vision is None:
                        st.error("La variable GROQ_API_KEY est absente ou n'a pas été chargée. Vérifiez votre fichier .env.")
                    else:
                        evidence = parse_photo(temp_path, vision)
                        st.success("Analyse visuelle terminée.")

                        damage_visible = bool(evidence.attributes.get("damage_visible"))
                        damage_status = "Dommage détecté" if damage_visible else "Aucun dommage détecté"
                        status_color = AXA_RED if damage_visible else "#167447"
                        status_class = "" if damage_visible else "ok"

                        st.markdown(
                            f"""
                            <div class="metric-card" style="margin-top:1rem">
                                <div class="metric-label">Résultat de l'agent Vision</div>
                                <div class="metric-value" style="color:{status_color}">{safe(damage_status.upper())}</div>
                                <div style="margin-top:.85rem;color:#59657A">
                                    Zone : <b>{safe(evidence.attributes.get('zone', 'Inconnue'))}</b>
                                    &nbsp; · &nbsp;
                                    Gravité : <b>{safe(evidence.attributes.get('severity', 'Non spécifiée'))}</b>
                                </div>
                                <div style="margin-top:.8rem"><span class="status-pill {status_class}">{'À examiner' if damage_visible else 'Pas de dommage visible signalé'}</span></div>
                            </div>
                            """,
                            unsafe_allow_html=True,
                        )

                        st.markdown("### Description extraite par l'IA")
                        st.info(evidence.claim)

                except Exception as e:
                    st.error(f"Erreur lors de l'extraction : {e}")

# Pied de page
st.markdown("---")
st.caption("VeriClaim · Prototype de démonstration AXA | Analyse assistée et décision traçable")
