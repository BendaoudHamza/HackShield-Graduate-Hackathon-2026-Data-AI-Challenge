"""Streamlit portal for local demonstrations.

Run with ``streamlit run demo/app.py``. Streamlit is an optional dependency; this
module imports it lazily so the rest of the package works without the ``[demo]`` extra.
"""

from __future__ import annotations

import io
import json
import tempfile
import zipfile
from pathlib import Path

from vericlaim.config import load_settings
from vericlaim.evaluation.harness import apply_perturbation, load_synthetic_cases
from vericlaim.export import (
    batch_bundle_zip,
    batch_csv,
    bundle_zip,
    claim_slug,
    decision_json,
    evidence_csv,
    letter_text,
)
from vericlaim.ingest.policy import PolicyBook
from vericlaim.intake import IntakeError, materialize_files, materialize_zip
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
RESULTS_DIR = Path("results")

MODES = (
    "Démonstration",
    "Déposer un dossier",
    "Évaluation",
    "File de revue",
)
CLAIMS = (
    "Demonstration (CLM-DEMO-001)",
    "Demonstration vocale (CLM-DEMO-VOICE-001)",
    "CLM-SYN-001",
    "CLM-SYN-002",
    "CLM-SYN-003",
    "CLM-SYN-004",
)
PERTURBATIONS = (
    "none",
    "missing_estimate",
    "amount_tampered",
    "date_outside_window",
)
UPLOAD_TYPES = [
    "json",
    "txt",
    "md",
    "pdf",
    "svg",
    "png",
    "jpg",
    "jpeg",
    "webp",
    "mp3",
    "wav",
    "m4a",
    "ogg",
    "zip",
]


def build_pipeline() -> Pipeline:
    registry = load_clause_registry(
        DATA_DIR / "contracts" / "auto-policy-synthetic.md"
    )
    book = PolicyBook.from_json(DATA_DIR / "policies.json")
    return Pipeline(registry, book, load_settings())


def _folder_zip(folders: list[Path]) -> bytes:
    """Bundle one or more shipped claim folders for download as a sample."""
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        for folder in folders:
            for path in sorted(folder.rglob("*")):
                if path.is_file():
                    archive.write(path, f"{folder.name}/{path.relative_to(folder)}")
    return buffer.getvalue()


def render_downloads(st, result) -> None:
    """Download buttons for one decision."""
    slug = claim_slug(result)
    run_key = result.run_id or slug
    columns = st.columns(4)
    columns[0].download_button(
        "Décision JSON",
        data=decision_json(result),
        file_name=f"{slug}-decision.json",
        mime="application/json",
        key=f"download-json-{run_key}",
    )
    columns[1].download_button(
        "Lettre",
        data=letter_text(result),
        file_name=f"{slug}-lettre.txt",
        mime="text/plain",
        key=f"download-letter-{run_key}",
    )
    columns[2].download_button(
        "Preuves CSV",
        data=evidence_csv(result),
        file_name=f"{slug}-preuves.csv",
        mime="text/csv",
        key=f"download-evidence-{run_key}",
    )
    columns[3].download_button(
        "Dossier complet",
        data=bundle_zip(result),
        file_name=f"{slug}-dossier.zip",
        mime="application/zip",
        key=f"download-bundle-{run_key}",
    )


def render_decision(st, result) -> None:
    """The shared decision view used by the demo and the upload flow."""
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
    st.caption("Citations : " + ", ".join(decision.citations))
    render_downloads(st, result)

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


def render_batch(st, results) -> None:
    """Batch table, bulk downloads and one selected decision."""
    st.subheader(f"Lot de {len(results)} dossier(s)")
    st.dataframe(
        [
            {
                "dossier": item.decision.claim_id,
                "decision": item.decision.decision.value,
                "routage": item.decision.route.value,
                "fraude": round(item.decision.fraud_score, 4),
                "montant_eligible": item.decision.eligible_amount_eur,
                "confiance": item.decision.confidence,
                "citations": len(item.decision.citations),
            }
            for item in results
        ],
        use_container_width=True,
    )
    columns = st.columns(2)
    columns[0].download_button(
        "Résultats du lot (CSV)",
        data=batch_csv(results),
        file_name="vericlaim-lot-resultats.csv",
        mime="text/csv",
        key="download-batch-csv",
    )
    columns[1].download_button(
        "Lot complet (ZIP)",
        data=batch_bundle_zip(results),
        file_name="vericlaim-lot.zip",
        mime="application/zip",
        key="download-batch-zip",
    )
    labels = [
        f"{item.decision.claim_id} · {item.decision.decision.value} · "
        f"{item.decision.route.value}"
        for item in results
    ]
    selected = st.selectbox(
        "Inspecter un dossier du lot",
        range(len(results)),
        format_func=lambda index: labels[index],
    )
    st.divider()
    render_decision(st, results[selected])


def render_demo(st) -> None:
    """One-click demonstration on shipped synthetic dossiers."""
    st.subheader("Démonstration")
    st.caption(
        "Six dossiers synthétiques. Choisissez-en un, appliquez éventuellement une "
        "dégradation, puis lancez l'analyse."
    )
    selection = st.radio("Dossier a analyser", CLAIMS, horizontal=True)

    perturbation = "none"
    if not selection.startswith("Demonstration"):
        perturbation = st.selectbox(
            "Perturbation appliquee au dossier",
            PERTURBATIONS,
            help=(
                "missing_estimate retire le devis, amount_tampered declare un "
                "montant incoherent, date_outside_window sort le sinistre de la "
                "periode de couverture."
            ),
        )

    result = st.session_state.get("demo_result")

    if st.button("Analyser le dossier", type="primary", key="demo_run"):
        pipeline = build_pipeline()
        if selection.startswith("Demonstration vocale"):
            result = pipeline.run_sync(SAMPLE_VOICE)
        elif selection.startswith("Demonstration"):
            result = pipeline.run_sync(SAMPLE_CLAIM)
        else:
            folder = next(
                case
                for case in load_synthetic_cases(DATA_DIR)
                if case.form.claim_id == selection
            )
            if perturbation != "none":
                folder = apply_perturbation(folder, perturbation)
            result = pipeline.run_sync(folder)
        st.session_state.demo_result = result

    if result is None:
        st.info("Choisissez un dossier puis lancez l'analyse.")
        return
    render_decision(st, result)


def render_upload(st) -> None:
    """Upload one claim (flat files) or a ZIP batch, then run the pipeline."""
    st.subheader("Déposer un dossier")
    st.caption(
        "Dossier unique : déposez claim.json, le devis et les images (et l'audio). "
        "Lot : déposez un seul ZIP contenant un sous-dossier par dossier, chacun avec "
        "son claim.json. Toutes les données restent locales et synthétiques."
    )
    samples = st.columns(2)
    samples[0].download_button(
        "Télécharger un dossier d'exemple",
        data=_folder_zip([SAMPLE_CLAIM]),
        file_name="sample-claim.zip",
        mime="application/zip",
        key="download-sample-single",
    )
    samples[1].download_button(
        "Télécharger un lot d'exemple (2 dossiers)",
        data=_folder_zip([SAMPLE_CLAIM, SAMPLE_VOICE]),
        file_name="sample-batch.zip",
        mime="application/zip",
        key="download-sample-batch",
    )

    uploaded = st.file_uploader(
        "Pièces du dossier",
        accept_multiple_files=True,
        type=UPLOAD_TYPES,
        help=(
            "Un dossier unique peut être déposé fichier par fichier. Pour un lot, "
            "utilisez un ZIP : un sous-dossier par dossier, avec claim.json à la racine "
            "de chaque sous-dossier."
        ),
    )

    if st.button("Analyser le dépôt", type="primary", key="upload_run"):
        if not uploaded:
            st.session_state.upload_error = (
                "Déposez au moins un claim.json (ou un ZIP de dossiers)."
            )
            st.session_state.upload_results = []
            st.session_state.upload_failures = []
        else:
            with tempfile.TemporaryDirectory(prefix="vericlaim-upload-") as tmp:
                root = Path(tmp)
                try:
                    if (
                        len(uploaded) == 1
                        and uploaded[0].name.lower().endswith(".zip")
                    ):
                        claims = materialize_zip(uploaded[0].getvalue(), root)
                    else:
                        if any(
                            file.name.lower().endswith(".zip") for file in uploaded
                        ):
                            raise IntakeError(
                                "déposez le ZIP seul, ou les fichiers d'un seul dossier"
                            )
                        claims = materialize_files(
                            [(file.name, file.getvalue()) for file in uploaded],
                            root,
                        )
                except IntakeError as exc:
                    st.session_state.upload_error = str(exc)
                    st.session_state.upload_results = []
                    st.session_state.upload_failures = []
                else:
                    st.session_state.upload_error = None
                    results = []
                    failures = []
                    progress = st.progress(0.0, text="Analyse du dépôt...")
                    pipeline = build_pipeline()
                    for index, claim in enumerate(claims, start=1):
                        try:
                            results.append(pipeline.run_sync(claim))
                        except Exception as exc:  # pragma: no cover - defensive
                            failures.append(f"{claim.name}: {exc}")
                        progress.progress(
                            index / len(claims),
                            text=f"Dossier {index}/{len(claims)}",
                        )
                    progress.empty()
                    st.session_state.upload_results = results
                    st.session_state.upload_failures = failures

    error = st.session_state.get("upload_error")
    if error:
        st.error(error)
    failures = st.session_state.get("upload_failures") or []
    if failures:
        st.warning("Certains dossiers ont échoué : " + " · ".join(failures))
    results = st.session_state.get("upload_results") or []
    if len(results) == 1 and not failures:
        render_decision(st, results[0])
    elif results:
        render_batch(st, results)
    elif not error and not failures:
        st.info("Déposez les pièces puis lancez l'analyse.")


def render_evaluation(st) -> None:
    """Read the committed evaluation outputs as a lightweight dashboard."""
    st.subheader("Évaluation")
    st.caption(
        "Résultats commités, générés par `vericlaim eval`, "
        "`python scripts/run_benchmark.py` et la suite pytest."
    )
    benchmark_path = RESULTS_DIR / "benchmark-40.json"
    metrics_path = RESULTS_DIR / "METRICS.md"
    benchmark_md = RESULTS_DIR / "benchmark-40.md"

    if benchmark_path.is_file():
        payload = json.loads(benchmark_path.read_text(encoding="utf-8"))
        columns = st.columns(4)
        columns[0].metric("Décisions", f"{payload['decision_accuracy']:.2f}")
        columns[1].metric("Routage", f"{payload['route_accuracy']:.2f}")
        columns[2].metric(
            "Citations valides", f"{payload['citation_existence_rate']:.2f}"
        )
        columns[3].metric(
            "Paiements automatiques non sûrs",
            str(payload["unsafe_automatic_payments"]),
        )

    if metrics_path.is_file():
        st.markdown(metrics_path.read_text(encoding="utf-8"))
    else:
        st.info("Aucun résultat : lancez `vericlaim eval`.")
    if benchmark_md.is_file():
        st.markdown(benchmark_md.read_text(encoding="utf-8"))
    with st.expander("Protocole et commandes"):
        st.markdown(
            """
- **4 cas officiels** : `vericlaim eval`
- **9 perturbations** : `python scripts/run_e2e_checks.py`
- **40 dossiers générés** : `python scripts/run_benchmark.py`
- **400 photos VehiDE** : `python scripts/run_vehide_eval.py`
- **Suite complète** : `pytest -q` (203 tests)
"""
        )


def render_review_queue(st) -> None:
    """Pending claims and reviewer decision capture."""
    st.subheader("File de revue")
    st.caption(
        "Dossiers orientés vers une revue humaine ou fraude. La décision du "
        "gestionnaire est journalisée localement."
    )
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
        with st.expander("Voir la décision stockée"):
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
    st.title("VeriClaim - décision de sinistre automobile")
    st.caption(
        "Toutes les donnees sont synthetiques. Le score de fraude est un indice "
        "de revue, jamais une preuve."
    )

    mode = st.radio("Mode", MODES, horizontal=True, key="mode")
    st.divider()

    if mode == "Démonstration":
        render_demo(st)
    elif mode == "Déposer un dossier":
        render_upload(st)
    elif mode == "Évaluation":
        render_evaluation(st)
    else:
        render_review_queue(st)


if __name__ == "__main__":
    main()
