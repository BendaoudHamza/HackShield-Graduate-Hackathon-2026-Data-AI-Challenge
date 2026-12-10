import sys
import os
sys.path.insert(0, os.path.abspath("src"))

import streamlit as st
import json
from pathlib import Path

# On importe vos modules
from vericlaim.orchestrator import build_store_for
from vericlaim.rules import apply_rules
from vericlaim.garde_fou import expected_decision
from vericlaim.arbiter import arbiter
from vericlaim.llm import LLM

st.set_page_config(page_title="VeriClaim - AXA Hackathon", page_icon="🚗", layout="wide")

st.title("🚗 VeriClaim - Arbitrage de Sinistres Auto")
st.markdown("Sélectionnez un dossier pour simuler l'analyse et voir la décision traçable.")

# Menu déroulant pour choisir le dossier
claim_id = st.selectbox(
    "Choisissez un dossier de sinistre :",
    ["CLM-SYN-001", "CLM-SYN-002", "CLM-SYN-003", "CLM-SYN-004"]
)

if st.button("🚀 Lancer l'analyse", type="primary"):
    with st.spinner("Analyse des pièces en cours..."):
        try:
            # 1. Extraction (Orchestrateur -> Agents -> EvidenceStore)
            result = build_store_for(claim_id)
            store = result.store
            
            # 2. Règles métier
            rules = apply_rules(store)
            
            # 3. Garde-fou (Décision mathématique)
            verdict = expected_decision(store, rules)
            
            # 4. Arbitre (LLM pour l'explication - on simule sans clé API pour la démo)
            # Si vous avez une clé API, vous pouvez passer llm=LLM()
            decision = arbiter(store, clauses=[], rules=rules, verdict=verdict)
            
            # --- AFFICHAGE DES RÉSULTATS ---
            st.success("Analyse terminée !")
            
            col1, col2, col3 = st.columns(3)
            col1.metric("Décision", decision.decision.upper())
            col2.metric("Route", decision.route)
            col3.metric("Score de Fraude", f"{decision.fraud_score:.2f}")
            
            st.subheader("📝 Explication de la décision")
            st.info(decision.explanation)
            
            st.subheader("🔍 Preuves utilisées (EvidenceStore)")
            evidences_data = [{"ID": e.evidence_id, "Type": e.source_type, "Contenu": e.claim} for e in store.evidences]
            st.table(evidences_data)
            
            st.subheader("⚖️ Clauses et Citations")
            st.write(f"**Montant éligible calculé :** {decision.eligible_amount_eur} EUR")
            st.write(f"**Citations :** {', '.join(decision.citations)}")
            
            if decision.needs_human_review:
                st.warning("⚠️ Ce dossier nécessite une revue humaine (ambiguïté ou risque).")

        except Exception as e:
            st.error(f"Erreur lors du traitement : {e}")