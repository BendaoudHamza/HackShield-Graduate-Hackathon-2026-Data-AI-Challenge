"""Streamlit review portal for local demonstrations.

Run with ``streamlit run demo/app.py``. Streamlit is an optional dependency; this
module imports it lazily so the rest of the package works without the ``[demo]`` extra.
"""

from __future__ import annotations

from pathlib import Path

from vericlaim.config import load_settings
from vericlaim.evaluation.harness import apply_perturbation, load_synthetic_cases
from vericlaim.ingest.policy import PolicyBook
from vericlaim.persistence import RunStore
from vericlaim.pipeline import Pipeline
from vericlaim.reasoning.clauses import load_clause_registry
from vericlaim.review import (
    OUTCOMES,
    ReviewEntry,
    load_reviews,
    pending_reviews,
    record_review,
)

DATA_DIR = Path("data/synthetic-dataset")
SAMPLE_CLAIM = Path("data/sample-claim")
SAMPLE_VOICE = Path("data/sample-voice-claim")


def build_pipeline() -> Pipeline:
    registry = load_clause_registry(
        DATA_DIR / "contracts" / "auto-policy-synthetic.md"
    )
    book = PolicyBook.from_json(DATA_DIR / "policies.json")
    return Pipeline(registry, book, load_settings())


def render_review_queue(st) -> None:
    """Pending claims and reviewer decision capture."""
    settings = load_settings()
    db_path = Path(settings.var_dir) / "vericlaim.db"
    if not db_path.is_file():
        st.caption("Aucun dossier traite pour le moment.")
        return
    with RunStore(db_path) as store:
        runs = store.list_runs(100)
    pending = pending_reviews(runs)
    st.write(f"{len(pending)} dossier(s) en revue.")
    if pending:
        labels = [
            f"{run.get('claim_id')} · {run.get('decision')} · {run.get('route')}"
            for run in pending
        ]
        index = st.selectbox(
            "Dossier a examiner",
            range(len(pending)),
            format_func=lambda position: labels[position],
        )
        run = pending[index]
        st.json(run)
        reviewer = st.text_input("Examinateur", key="reviewer")
        outcome = st.selectbox("Decision", OUTCOMES, key="review_outcome")
        reason = st.text_area("Motif", key="review_reason")
        if st.button("Enregistrer la revue", key="save_review"):
            try:
                entry = ReviewEntry(
                    claim_id=str(run.get("claim_id")),
                    reviewer=reviewer,
                    outcome=outcome,
                    reason=reason,
                )
                record_review(Path(settings.var_dir) / "reviews.jsonl", entry)
                st.success("Revue enregistree dans le journal local.")
            except Exception as exc:
                st.error(f"Revue invalide: {exc}")
    else:
        st.caption("Aucun dossier en attente de revue.")

    reviews = load_reviews(Path(settings.var_dir) / "reviews.jsonl")
    if reviews:
        st.dataframe(
            [review.model_dump() for review in reviews],
            use_container_width=True,
        )


def main() -> None:
    import streamlit as st

    st.set_page_config(page_title="VeriClaim", layout="wide")
    st.title("VeriClaim - revue de sinistre automobile")
    st.caption(
        "Toutes les donnees sont synthetiques. Le score de fraude est un indice "
        "de revue, jamais une preuve."
    )

    with st.expander("File de revue", expanded=False):
        render_review_queue(st)

    selection = st.radio(
        "Dossier a analyser",
        [
            "Demonstration (CLM-DEMO-001)",
            "Demonstration vocale (CLM-DEMO-VOICE-001)",
            "CLM-SYN-001",
            "CLM-SYN-002",
            "CLM-SYN-003",
            "CLM-SYN-004",
        ],
        horizontal=True,
    )

    perturbation = "none"
    if not selection.startswith("Demonstration"):
        perturbation = st.selectbox(
            "Perturbation appliquee au dossier",
            ["none", "missing_estimate", "amount_tampered", "date_outside_window"],
            help=(
                "missing_estimate retire le devis, amount_tampered declare un "
                "montant incoherent, date_outside_window sort le sinistre de la "
                "periode de couverture."
            ),
        )

    result = st.session_state.get("last_result")

    if st.button("Analyser le dossier", type="primary"):
        pipeline = build_pipeline()
        if selection.startswith("Demonstration vocale"):
            result = pipeline.run_sync(SAMPLE_VOICE)
        elif selection.startswith("Demonstration"):
            result = pipeline.run_sync(SAMPLE_CLAIM)
        else:
            claim_id = selection
            folder = next(
                case
                for case in load_synthetic_cases(DATA_DIR)
                if case.form.claim_id == claim_id
            )
            if perturbation != "none":
                folder = apply_perturbation(folder, perturbation)
            result = pipeline.run_sync(folder)
        st.session_state.last_result = result

    if result is None:
        st.info("Choisissez un dossier puis lancez l'analyse.")
        return

    decision = result.decision
    st.subheader(
        f"Decision : {decision.decision.value} - routage : {decision.route.value}"
    )
    col_a, col_b, col_c = st.columns(3)
    col_a.metric(
        "Score de fraude",
        f"{decision.fraud_score:.2f}",
        decision.fraud_status,
    )
    col_b.metric(
        "Montant eligible",
        f"{(decision.eligible_amount_eur or 0.0):.2f} EUR",
    )
    col_c.metric("Confiance", f"{decision.confidence:.2f}")

    st.write(decision.explanation)
    st.caption(
        "Citations : " + ", ".join(decision.citations)
    )

    evidence_tab, fraud_tab, consistency_tab, letter_tab = st.tabs(
        ["Preuves", "Fraude", "Coherence", "Lettre"]
    )
    with evidence_tab:
        if result.store is not None:
            st.dataframe(
                [
                    {
                        "identifiant": entry.evidence_id,
                        "source": entry.source_type.value,
                        "confiance": entry.confidence,
                        "conclusion": entry.claim,
                    }
                    for entry in result.store.evidences
                ],
                use_container_width=True,
            )
    with fraud_tab:
        st.dataframe(
            [
                {
                    "signal": signal.signal_id,
                    "poids": signal.weight,
                    "force": signal.strength,
                    "explication": signal.explanation,
                }
                for signal in decision.fraud_signals
            ],
            use_container_width=True,
        )
    with consistency_tab:
        if result.audit is not None:
            for issue in result.audit.issue_strings():
                st.warning(issue)
            if not result.audit.issue_strings():
                st.success("Aucune incoherence detectee.")
        if result.store is not None:
            st.caption(f"Statut de coherence : {result.store.consistency.status.value}")
    with letter_tab:
        st.text(decision.letter or "")


if __name__ == "__main__":
    main()
