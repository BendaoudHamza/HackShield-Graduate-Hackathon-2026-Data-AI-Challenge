"""Build the 16:9 defense deck as a designed PDF.

HTML/CSS slides -> headless Chrome -> PDF. Charts are the dark variants produced
by ``scripts/charts.py``. Run from the repository root:
``python scripts/build_slides.py``.
"""

from __future__ import annotations

from pathlib import Path

import pypdf

from charts import build_charts
from pdf_tools import html_to_pdf

ROOT = Path(__file__).resolve().parents[1]
REPORT = ROOT / "report"
STYLE = REPORT / "style-slides.css"
OUT = REPORT / "vericlaim-slides.pdf"
TOTAL = 12


def slide(number: int, section: str, body: str, extra: str = "") -> str:
    return f"""
    <section class="slide {extra}">
      <div class="top">
        <span>{section}</span>
        <span><b>Team singularity</b> &middot; HackShield 2026</span>
      </div>
      {body}
      <div class="footer">
        <span><b>VeriClaim</b> &middot; ayoub bounader &middot; ahmed bounadar</span>
        <span>All data synthetic &middot; {number:02d} / {TOTAL:02d}</span>
      </div>
    </section>
    """


def build() -> str:
    slides: list[str] = []

    slides.append(
        slide(
            1,
            "HackShield Graduate Hackathon 2026 &middot; Data &amp; AI",
            """
      <div class="title-main">
        <div class="kicker">Car-insurance claim triage</div>
        <h1>VeriClaim</h1>
        <p class="title-sub">From claim file to a decision you can defend.</p>
        <p class="title-lede">Four specialists &middot; one evidence store &middot; a blind
        arbiter &middot; citations that exist. Upload a dossier, inspect the proof,
        download the audit trail, or send it to a human.</p>
        <div class="title-kpis">
          <div class="title-kpi"><b>4/4</b><span>official cases</span></div>
          <div class="title-kpi"><b>40/40</b><span>held-out claims</span></div>
          <div class="title-kpi"><b>0</b><span>invalid citations</span></div>
          <div class="title-kpi"><b>229</b><span>tests</span></div>
        </div>
      </div>
      <div class="title-shot"><img src="assets/portal-decision.png" alt="VeriClaim decision view"></div>
      """,
            extra="title",
        )
    )

    slides.append(
        slide(
            2,
            "01 &middot; The problem",
            """
      <h2>The hard part is not reading.<br><span class="muted">It is proving.</span></h2>
      <p style="max-width:900px;margin-bottom:18px">A claim is a form, an estimate, a photo and sometimes a voice note. A fluent
      paragraph that cannot be traced is a liability, not an automation.</p>
      <div class="three">
        <div class="card red"><span class="tag">Multimodal by nature</span><h3>No single parser</h3>
          <p>Dates and amounts live in the form, the estimate and the audio. Damage lives in an SVG drawing or a photograph. A claim is a reconciliation problem.</p></div>
        <div class="card teal"><span class="tag teal">Every conclusion needs a defence</span><h3>Evidence, then prose</h3>
          <p>The decision must cite a fact that exists in the dossier. The arbiter never sees the raw file; it sees the EvidenceStore.</p></div>
        <div class="card amber"><span class="tag amber">Fraud is a signal</span><h3>Never an accusation</h3>
          <p>A score is a request for a human to look at a contradiction. The rule table decides; the model only writes a validated narrative.</p></div>
      </div>
      <div class="callout" style="margin-top:22px"><b>If the jury asks one thing, ask for the evidence ID.</b>
      Every sentence in a decision maps to an <span class="red">ev-*</span> identifier and a policy clause.</div>
      """,
        )
    )

    slides.append(
        slide(
            3,
            "02 &middot; The product",
            """
      <h2>Upload, decide, download, review.</h2>
      <div class="two wide-left" style="margin-top:12px">
        <div class="validator">
          <div class="v"><div class="n">1</div><div><b>Intake</b><span>One claim as files or a ZIP batch. Sample ZIPs are in the page; size, zip-slip and symlinks are checked.</span></div></div>
          <div class="v"><div class="n">2</div><div><b>Analyse</b><span>The same four specialists, evidence store, audit, contract and fraud layers.</span></div></div>
          <div class="v"><div class="n">3</div><div><b>Inspect</b><span>Decision, evidence IDs, fraud signals, contradictions and letter.</span></div></div>
          <div class="v"><div class="n">4</div><div><b>Download</b><span>Decision JSON, letter, evidence CSV and a complete audit ZIP.</span></div></div>
          <div class="v"><div class="n">5</div><div><b>Review</b><span>Human / fraud routes land in the queue; the reviewer decision is logged locally.</span></div></div>
        </div>
        <div class="shot"><img src="assets/portal-decision.png" alt="VeriClaim decision view"></div>
      </div>
      <p class="small" style="margin-top:12px">Four modes: <b>Démonstration</b> &middot; <b>Déposer un dossier</b> &middot; <b>Évaluation</b> &middot; <b>File de revue</b>. Single claim or ZIP batch; JSON, letter, CSV and audit ZIP downloads.</p>
      """,
        )
    )

    slides.append(
        slide(
            4,
            "03 &middot; Architecture",
            """
      <h2>One boundary makes the explanation auditable.</h2>
      <div class="arch" style="margin-top:14px">
        <div class="arch-row">
          <div class="node input"><strong>Dossier</strong><small>form &middot; estimate<br>images &middot; audio</small></div>
          <div class="arch-arrow">&rarr;</div>
          <div class="node"><strong>Validation</strong><small>typed issues<br>no silent crash</small></div>
          <div class="arch-arrow">&rarr;</div>
          <div class="node"><strong>4 specialists</strong><small>form &middot; documents<br>images &middot; audio</small></div>
          <div class="arch-arrow">&rarr;</div>
          <div class="node green"><strong>EvidenceStore</strong><small>IDs &middot; source<br>confidence</small></div>
          <div class="arch-arrow">&rarr;</div>
          <div class="node"><strong>Rules + contract<br>+ fraud</strong><small>coverage &middot; clauses<br>6 signals</small></div>
          <div class="arch-arrow">&rarr;</div>
          <div class="node core"><strong>Blind arbiter</strong><small>evidence only<br>citations validated</small></div>
          <div class="arch-arrow">&rarr;</div>
          <div class="node input"><strong>Decision</strong><small>covered &middot; refused<br>review</small></div>
        </div>
      </div>
      <div class="two" style="gap:18px">
        <div class="callout teal"><b>The evidence boundary.</b> The arbiter receives only the serialized EvidenceStore,
        the clauses and the computed summaries. A test deletes every raw attachment and re-runs the decision; the outcome is identical.</div>
        <div class="callout amber"><b>Deterministic rules win.</b> Orchestration, coverage, eligibility and routing are code.
        The optional LLM may write the narrative, but it cannot change the route or invent a fact.</div>
      </div>
      <div class="two" style="margin-top:16px;gap:18px">
        <div class="card teal"><h3>Deterministic</h3><p>Validation &middot; orchestration &middot; coverage and policy window &middot; eligibility &middot; fraud weights and bands &middot; citation validation &middot; letter template.</p></div>
        <div class="card amber"><h3>Probabilistic</h3><p>Extraction confidence (OCR / ASR / vision) &middot; optional dense reranking &middot; optional LLM narrative. None of it can change a rule silently.</p></div>
      </div>
      """,
        )
    )

    slides.append(
        slide(
            5,
            "04 &middot; Multimodal evidence",
            """
      <h2>Four readers. One evidence language.</h2>
      <div class="four" style="margin:10px 0 12px">
        <div class="card"><span class="tag">Form</span><h3>Declared facts</h3><p><code>claim.json</code> &middot; typed validation<br><b>6 ev-form-*</b></p></div>
        <div class="card"><span class="tag blue">Documents</span><h3>Estimate</h3><p>text / PDF / scan OCR<br><b>5 ev-pdf-*</b></p></div>
        <div class="card"><span class="tag amber">Images</span><h3>Damage</h3><p>SVG geometry + YOLO photos<br><b>3 ev-image-*</b></p></div>
        <div class="card"><span class="tag teal">Audio</span><h3>Voice statement</h3><p>Whisper base, CPU, French<br><b>4 ev-audio-*</b></p></div>
      </div>
      <div class="chart" style="max-width:820px;margin:6px auto 0"><img src="assets/chart-evidence-mix-dark.png" alt="Evidence composition"></div>
      <p class="small" style="text-align:center;margin-top:8px">Both dossiers produce 16 evidence entries; the voice dossier swaps one form entry for four audio entries.</p>
      """,
        )
    )

    slides.append(
        slide(
            6,
            "05 &middot; Citations",
            """
      <h2>No citation, no decision.</h2>
      <div class="two" style="margin-top:14px">
        <div class="validator">
          <div class="v"><div class="n">1</div><div><b>Existence</b><span>The evidence ID is in the store; the clause is in the parsed contract.</span></div></div>
          <div class="v"><div class="n">2</div><div><b>Support</b><span>The conclusion text is supported by the evidence it cites.</span></div></div>
          <div class="v"><div class="n">3</div><div><b>Anchor</b><span>The clause is relevant to the decision, not a random policy sentence.</span></div></div>
          <div class="callout" style="margin-top:6px"><b>Reject &rarr; regenerate &rarr; fallback.</b>
          Committed runs: <span class="teal">0 invalid citations</span>. The rule table remains the authority.</div>
        </div>
        <div class="decision">
          <div class="head"><strong>CLM-DEMO-001</strong><span class="badge green">covered &middot; automatic</span></div>
          <div class="metrics">
            <div class="metric"><span>Fraud</span><b>0.05</b></div>
            <div class="metric"><span>Eligible</span><b>1 550 &euro;</b></div>
            <div class="metric"><span>Confidence</span><b>0.90</b></div>
          </div>
          <p>Collision cover confirmed. The 1 850 &euro; estimate minus the 300 &euro; deductible gives 1 550 &euro;.</p>
          <p class="tiny" style="margin-top:8px;color:#8fa0b8">ev-form-incident-date &middot; C-01 &middot; C-05 &middot; ev-pdf-estimate-amount &middot; ev-policy-deductible</p>
          <div style="margin-top:14px" class="callout teal"><b>Downloadable.</b> Decision JSON, letter, evidence CSV, complete audit ZIP.</div>
        </div>
      </div>
      <div class="two" style="margin-top:18px;gap:18px">
        <div class="card teal"><h3>What the arbiter receives</h3><p>The typed EvidenceStore, the parsed clauses and the computed summaries. Nothing else.</p></div>
        <div class="card red"><h3>What it never receives</h3><p>Raw images, PDFs, audio or form files. A test deletes every raw attachment and the decision is unchanged.</p></div>
      </div>
      """,
        )
    )

    slides.append(
        slide(
            7,
            "06 &middot; Fraud and decision",
            """
      <h2>Fraud is a review prior, <span class="muted">not a verdict.</span></h2>
      <div class="two" style="margin-top:10px;gap:16px">
        <div class="chart"><img src="assets/chart-fraud-scores-dark.png" alt="Fraud scores"></div>
        <div class="chart"><img src="assets/chart-fraud-signals-dark.png" alt="Fraud signals"></div>
      </div>
      <div class="two" style="margin-top:14px;gap:18px">
        <div class="callout amber"><b>What the score is.</b> A transparent aggregation of six weighted signals,
        each with its strength and the evidence it used. It opens a review.</div>
        <div class="callout"><b>What it is not.</b> Not proof, not an accusation, not the routing decision. Coverage and
        contradictions decide; a human sees the contradiction before any conclusion.</div>
      </div>
      <div class="arch" style="margin-top:16px;padding:12px">
        <div class="arch-row">
          <div class="node"><strong>Coverage</strong><small>policy</small></div><div class="arch-arrow">&rarr;</div>
          <div class="node"><strong>Window</strong><small>dates</small></div><div class="arch-arrow">&rarr;</div>
          <div class="node"><strong>Evidence</strong><small>required pieces</small></div><div class="arch-arrow">&rarr;</div>
          <div class="node"><strong>Consistency</strong><small>contradictions</small></div><div class="arch-arrow">&rarr;</div>
          <div class="node"><strong>Fraud band</strong><small>&ge; 0.60</small></div><div class="arch-arrow">&rarr;</div>
          <div class="node input"><strong>Covered</strong><small>default</small></div>
        </div>
        <div class="arch-label">first matching rule wins &middot; coverage before fraud</div>
      </div>
      """,
        )
    )

    slides.append(
        slide(
            8,
            "07 &middot; Results",
            """
      <h2>Measured, not asserted.</h2>
      <div class="kpi-grid">
        <div class="kpi"><b>4/4</b><span>official cases</span></div>
        <div class="kpi"><b>9/9</b><span>perturbations</span></div>
        <div class="kpi"><b>40/40</b><span>held-out claims</span></div>
        <div class="kpi"><b>0</b><span>unsafe automatic payments</span></div>
      </div>
      <div class="chart" style="max-width:900px;margin:4px auto 0"><img src="assets/chart-benchmark-dark.png" alt="Benchmark"></div>
      <p class="small" style="text-align:center;margin-top:8px">Decision and route accuracy 1.00 &middot; citation existence 1.00 &middot; 0 invalid citations.
      The five tampered cases score 0.33 and are routed by the consistency contradiction, not by the score.</p>
      """,
        )
    )

    slides.append(
        slide(
            9,
            "08 &middot; Vision",
            """
      <h2>We trained it. <span class="muted">We report what it cannot do.</span></h2>
      <div class="two wide-left" style="margin-top:10px;gap:18px">
        <div class="chart"><img src="assets/chart-vehide-detection-dark.png" alt="VehiDE detection"></div>
        <div>
          <div class="kpi" style="margin-bottom:10px"><b>0.314</b><span>mAP50 &middot; own 7-class YOLO11n</span><small>304/400 images @ 0.15</small></div>
          <div class="kpi" style="margin-bottom:10px"><b>97.8%</b><span>public 2-class @ 0.15</span><small>391/400; detects more, labels less</small></div>
          <div class="card amber"><h3>What the curve says</h3>
            <p>Compact parts (glass, missing part) learn; thin tears, dents and scratches do not. A balanced 25-epoch retry was stopped at epoch 2: ~9&ndash;12 min/epoch on a 4-core CPU projected ~5 h.</p></div>
        </div>
      </div>
      <p class="small" style="margin-top:8px">Both models use the same 400 validation images; all images contain damage, so this is image-level recall, not precision. Neither model localises a car part.</p>
      """,
        )
    )

    slides.append(
        slide(
            10,
            "09 &middot; Engineering",
            """
      <h2>Failure is a state, <span class="muted">not an exception.</span></h2>
      <div class="three" style="margin-top:16px">
        <div class="card red"><span class="tag">Robustness</span><h3>9 / 9 perturbations</h3>
          <p>Missing estimate &middot; out-of-window date &middot; corrupt image &middot; tampered amount &middot; malformed output &middot; model down &middot; scanned estimate &middot; prompt injection &middot; out-of-domain.</p></div>
        <div class="card teal"><span class="tag teal">Verification</span><h3>229 tests &middot; 8 / 8 e2e</h3>
          <p>Contracts, agents, fraud, blind arbiter, intake, API, portal. Official 4/4, held-out 40/40, 0 invalid citations, 0 unsafe payments.</p></div>
        <div class="card blue"><span class="tag blue">Intake</span><h3>Safe by default</h3>
          <p>25 MB/file, 120 MB total, 60 files, 25 claims. Zip-slip, symlinks, duplicate names and attachment paths escaping the dossier are rejected.</p></div>
      </div>
      <div class="two" style="margin-top:18px;gap:18px">
        <div class="card dark"><h3>What the reviewer sees</h3><p>Evidence IDs, fraud signals, contradictions, the letter and four downloads. The review queue logs a human decision locally; no silent automation.</p></div>
        <div class="card dark"><h3>What the platform does not have</h3><p>No authentication, tenant isolation or retention policy. The portal and API are local prototypes; those are the next product steps, documented not hidden.</p></div>
      </div>
      <div class="two" style="margin-top:14px;gap:18px">
        <div class="card"><span class="tag teal">Inspect it yourself</span><p><code>contracts/evidence-store.schema.json</code> &middot; <code>tests/test_arbiter_blind.py</code> &middot; <code>results/*.json</code> &middot; <code>docs/vision-error-analysis.md</code></p></div>
        <div class="card"><span class="tag amber">Failure path</span><p>Missing file &rarr; typed issue &middot; corrupt image &rarr; low quality &middot; invalid output &rarr; regenerate &middot; provider down &rarr; fallback.</p></div>
      </div>
      """,
        )
    )

    slides.append(
        slide(
            11,
            "10 &middot; Limits",
            """
      <h2>What can go wrong is part of the design.</h2>
      <div class="two" style="margin-top:14px;gap:14px">
        <div class="card red"><span class="tag">Vision</span><h3>Photo recall and zones</h3>
          <p>Own 7-class detector 76% image detection @ 0.15; no part segmentation. Photos cannot create a zone contradiction; only vector geometry and declared zones can. VehiDE has no clean class, so false positives are unmeasured.</p></div>
        <div class="card amber"><span class="tag amber">Fraud</span><h3>Small pack, review only</h3>
          <p>P/R/F1 1.00 on four cases demonstrates the mechanism, not generalisation. The score never decides; a material contradiction or a high score opens a human review.</p></div>
        <div class="card blue"><span class="tag blue">Extraction</span><h3>OCR / ASR</h3>
          <p>Scanned PDFs are rendered page by page; no layout-aware table reconstruction. Audio is French TTS, no speaker verification. Confidence and typed issues keep failures visible.</p></div>
        <div class="card"><span class="tag">Product</span><h3>Local prototype</h3>
          <p>No authentication, retention or multi-tenancy. No recorded 5&ndash;8 minute video yet; the deck and a 7-minute script are in the repo.</p></div>
      </div>
      <div class="callout" style="margin-top:16px"><b>Documented, not hidden.</b> The report has a risk matrix with impact, mitigation and residual risk for each of these.</div>
      <div class="three" style="margin-top:16px">
        <div class="card"><span class="tag teal">Next</span><h3>Parts + zones</h3><p>A properly licensed segmentation model; real photos can then contribute a zone.</p></div>
        <div class="card"><span class="tag amber">Next</span><h3>GPU + real audio</h3><p>Longer training with segmentation labels; recorded French statements with speaker checks.</p></div>
        <div class="card"><span class="tag blue">Next</span><h3>Authenticated intake</h3><p>Multi-tenant access, retention policy and a reviewer feedback loop.</p></div>
      </div>
      """,
        )
    )

    slides.append(
        slide(
            12,
            "11 &middot; Demonstration",
            """
      <h2>Seven minutes, five moves.</h2>
      <div class="steps" style="margin-top:18px">
        <div class="step"><div class="n">1</div><b>Dossier</b><span>Form, three SVG drawings, estimate; voice variant.</span></div>
        <div class="step"><div class="n">2</div><b>Analysis</b><span>Covered / automatic, 1 550 &euro;, 0.05, four downloads.</span></div>
        <div class="step"><div class="n">3</div><b>Evidence</b><span>IDs, sources, confidence; the arbiter never sees raw files.</span></div>
        <div class="step"><div class="n">4</div><b>Decision</b><span>Fraud signals, coherence, C-01/C-05, letter.</span></div>
        <div class="step"><div class="n">5</div><b>Degraded</b><span>Missing estimate &rarr; human; tampered amount &rarr; fraud review.</span></div>
      </div>
      <div class="close-band">
        <h3>The decision is deterministic. The evidence is clickable. The limits are documented.</h3>
        <p>Thank you &mdash; questions welcome.</p>
      </div>
      <div class="two" style="margin-top:18px;gap:18px">
        <div class="card dark"><h3>Repository</h3><p><code>BRANCH_singularity</code> &middot; fork under <code>bneayoub</code>. Report, FR summary, deck, tests and committed results.</p></div>
        <div class="card dark"><h3>Team singularity</h3><p>ayoub bounader &middot; ahmed bounadar<br>HackShield Graduate Hackathon 2026 &middot; all data synthetic.</p></div>
      </div>
      <div class="closing">
        <div class="kicker">The one-line takeaway</div>
        <p>A decision is only as good as the evidence you can show for it.</p>
      </div>
      """,
        )
    )

    return "".join(slides)


def main() -> int:
    css = STYLE.read_text(encoding="utf-8")
    build_charts()
    html = (
        "<!doctype html><html lang='en'><head><meta charset='utf-8'>"
        "<meta name='viewport' content='width=device-width, initial-scale=1'>"
        f"<style>{css}</style></head><body>{build()}</body></html>"
    )
    html_path = REPORT / "vericlaim-slides.html"
    html_path.write_text(html, encoding="utf-8")
    try:
        html_to_pdf(html_path, OUT)
    finally:
        html_path.unlink(missing_ok=True)

    reader = pypdf.PdfReader(str(OUT))
    writer = pypdf.PdfWriter()
    writer.append(reader)
    writer.add_metadata(
        {
            "/Title": "VeriClaim — defense deck",
            "/Author": "Team singularity",
            "/Subject": "HackShield Graduate Hackathon 2026 — Data & AI",
            "/Creator": "VeriClaim slide builder (HTML + Chrome)",
        }
    )
    with OUT.open("wb") as handle:
        writer.write(handle)
    print(f"deck written to {OUT} ({len(reader.pages)} slides)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
