<div class="cover">
  <div class="cover-top">
    <span>HackShield Graduate Hackathon 2026 &middot; Data &amp; AI</span>
    <span><b>Team singularity</b> &middot; AXA GBS Morocco</span>
  </div>
  <h1>VeriClaim</h1>
  <div class="rule"></div>
  <p class="sub">From claim file to a decision you can defend.</p>
  <p class="lede">A multimodal, evidence-first triage prototype for automobile insurance claims:
  four specialists, one typed evidence store, a blind arbiter, and a decision that cites
  every fact and every policy clause it uses.</p>
  <div class="metrics">
    <div class="metric"><b>4/4</b><span>official cases</span></div>
    <div class="metric"><b>40/40</b><span>held-out claims</span></div>
    <div class="metric"><b>0</b><span>invalid citations</span></div>
    <div class="metric"><b>229</b><span>automated tests</span></div>
  </div>
  <div class="meta">
    <span>ayoub bounader &middot; ahmed bounadar</span>
    <span>11 December 2026 &middot; branch <b>BRANCH_singularity</b></span>
    <span>All data synthetic &middot; research prototype</span>
  </div>
</div>

<h2><span class="num">01 &middot; Executive summary</span>Auditable claim triage, not another chatbot</h2>

<p class="lead">VeriClaim receives an automobile insurance claim folder &mdash; a form, a repair
estimate, damage images and an optional voice statement &mdash; and turns it into a
<b>traceable decision</b>: covered, not covered, or sent to human or fraud review. The
decision carries a fraud score, confidence, eligible amount, a draft letter and citations
to evidence identifiers that exist in the dossier.</p>

<div class="kpi-grid">
  <div class="kpi"><b>4/4</b><span>official cases</span><small>covered, human review, fraud review, exclusion</small></div>
  <div class="kpi teal"><b>40/40</b><span>held-out benchmark</span><small>8 scenarios &times; 5 claims; 0 unsafe payments</small></div>
  <div class="kpi blue"><b>0</b><span>invalid citations</span><small>every cited evidence ID and clause exists</small></div>
  <div class="kpi amber"><b>229</b><span>automated tests</span><small>agents, fraud, arbiter, intake, API, portal</small></div>
</div>

<div class="two-col">
  <div class="card">
    <span class="tag">The problem</span>
    <h3>A claim is not a text problem</h3>
    <p>The hard part is not reading one document. It is making every conclusion
    <b>checkable</b> across a form, a PDF, a photograph and a voice note, while keeping
    the decision reproducible and the customer treated fairly. A fluent paragraph that
    cannot be traced is a liability, not an automation.</p>
  </div>
  <div class="card">
    <span class="tag">The answer</span>
    <h3>Separate reading from deciding</h3>
    <p>Specialists only read their own material and write typed evidence. The arbiter
    sees <b>only the evidence store</b>, never the raw files. A deterministic rule table
    decides coverage and routing; a three-level validator rejects invented citations and
    regenerates the narrative. The model can write, but it cannot invent a fact.</p>
  </div>
</div>

<div class="callout teal">
  <b>The one-sentence story.</b> A dossier arrives, four specialists extract evidence,
  the contract and fraud layers reason over that evidence, and the engine pays, refuses,
  or sends the file to a human with a defensible explanation and clickable proof.
</div>

<h3>What is new in this iteration</h3>
<div class="three-col">
  <div class="card">
    <h4>Product intake</h4>
    <p>Upload one claim or a ZIP batch, validate it, inspect the decision, and download
    JSON, letter, evidence CSV and a complete audit ZIP. Four portal modes: demo,
    upload, evaluation, review.</p>
  </div>
  <div class="card">
    <h4>Own vision model</h4>
    <p>A 7-class YOLO11n trained on 2,500 VehiDE images, with an honest comparison to a
    public two-class baseline, a threshold study and a documented negative training
    result.</p>
  </div>
  <div class="card">
    <h4>Real multimodal path</h4>
    <p>Whisper <code>base</code> for French voice statements, RapidOCR for scanned
    estimates, SVG geometry plus photo detection. 16 evidence entries in both the demo
    and voice dossiers.</p>
  </div>
</div>

<div class="toc four">
  <div><span>01 &middot; Summary</span><span>&rarr;</span></div>
  <div><span>02 &middot; Brief</span><span>&rarr;</span></div>
  <div><span>03 &middot; Architecture</span><span>&rarr;</span></div>
  <div><span>04 &middot; Evidence</span><span>&rarr;</span></div>
  <div><span>05 &middot; Product</span><span>&rarr;</span></div>
  <div><span>06 &middot; Fraud</span><span>&rarr;</span></div>
  <div><span>07 &middot; Evaluation</span><span>&rarr;</span></div>
  <div><span>08 &middot; Vision</span><span>&rarr;</span></div>
  <div><span>09 &middot; Engineering</span><span>&rarr;</span></div>
  <div><span>10 &middot; Limits</span><span>&rarr;</span></div>
  <div><span>11 &middot; Demo</span><span>&rarr;</span></div>
</div>
</div>

<div class="page-break"></div>

<h2><span class="num">02 &middot; The brief</span>What the jury asked for, and what is actually delivered</h2>

<p class="lead">The challenge asks for a prototype that transforms a claim dossier into a
usable, verifiable decision. It explicitly recommends a complete and measured chain over
superficial coverage of every modality. The table below maps each requirement to the
implementation and to the evidence a reviewer can inspect.</p>

<table>
  <thead><tr><th style="width:27%">Brief requirement</th><th style="width:43%">Implementation</th><th style="width:30%">Evidence</th></tr></thead>
  <tbody>
    <tr><td><b>Receive and validate a dossier</b></td><td>Folder loader, upload materialisation, typed issues (<code>invalid_input</code>, <code>low_quality</code>, <code>extraction_failed</code>), nine perturbations</td><td>9/9 perturbation behaviours; <code>tests/test_ingest.py</code>, <code>tests/test_intake.py</code></td></tr>
    <tr><td><b>Analyse at least two modalities</b></td><td>Four: form, documents (text/PDF/scanned OCR), images (SVG geometry + photo detector), audio (Whisper <code>base</code>)</td><td>Demo and voice dossiers; <code>results/evidence-summary.json</code></td></tr>
    <tr><td><b>Write an EvidenceStore</b></td><td>Typed evidence IDs, source, confidence, conclusion; duplicate IDs rejected; JSON contract</td><td><code>contracts/evidence-store.schema.json</code>, <code>src/vericlaim/contracts/evidence.py</code></td></tr>
    <tr><td><b>Retrieve clauses and cite evidence</b></td><td>BM25 clause retrieval, optional dense rerank, three-level citation validator with reject/regenerate</td><td>0 invalid citations; <code>results/example-decision.json</code>; <code>tests/test_evidence.py</code></td></tr>
    <tr><td><b>Explainable fraud risk</b></td><td>Six weighted signals, per-signal strength and evidence IDs, thresholds 0.30/0.60, never an accusation</td><td><code>results/METRICS.md</code>; <code>src/vericlaim/fraud/</code>; Figure 3</td></tr>
    <tr><td><b>Decide or route to a human</b></td><td>Deterministic rule table, coverage-first precedence, automatic / human review / fraud review</td><td>4/4 official routes; <code>tests/test_pipeline.py</code></td></tr>
    <tr><td><b>Handle a missing, contradictory or invalid case</b></td><td>Missing estimate, out-of-window date, corrupt image, tampered amount, invalid model output, model unavailable, scanned estimate, prompt injection, out-of-domain</td><td><code>python scripts/run_e2e_checks.py</code>: 8/8 checks; 9/9 perturbations</td></tr>
    <tr><td><b>Demonstrate, test and measure</b></td><td>CLI, FastAPI, Streamlit portal, 229 tests, 40-claim benchmark, 400-image VehiDE evaluation</td><td><code>results/</code>, <code>report/</code>, <code>pytest -q</code></td></tr>
    <tr><td><b>Document choices, limits, latency, cost</b></td><td>This report; README; full French version; demo script; licences</td><td><code>report/</code>, <code>docs/</code>, <code>THIRD_PARTY_LICENSES.md</code></td></tr>
  </tbody>
</table>

<h3 class="page-start">Scoring, ambition and submission</h3>

<div class="two-col">
  <div class="card">
    <h3>How the work is scored</h3>
    <table class="compact">
      <tbody>
        <tr><td>Functioning and completeness</td><td class="num">25</td></tr>
        <tr><td>Multimodal approach</td><td class="num">20</td></tr>
        <tr><td>Fraud and decision quality</td><td class="num">15</td></tr>
        <tr><td>Measurement rigor</td><td class="num">15</td></tr>
        <tr><td>Traceability and explainability</td><td class="num">10</td></tr>
        <tr><td>Code and documentation</td><td class="num">10</td></tr>
        <tr><td>Presentation and demo</td><td class="num">5</td></tr>
        <tr><td><b>Total</b></td><td class="num"><b>100</b></td></tr>
      </tbody>
    </table>
  </div>
  <div class="card dark">
    <h3>Ambition level: advanced</h3>
    <p>The brief describes three levels. Base is one modality and a simple decision.
    Intermediate is two modalities, an EvidenceStore, contract RAG, a fraud score and one
    review case. Advanced adds a multimodal chain, parallel orchestration, a blind arbiter
    and a review portal.</p>
    <p><b>VeriClaim implements the advanced level</b>, and adds a working intake layer,
    batch processing, downloads and an evaluation dashboard so the chain can actually be
    used end to end.</p>
  </div>
</div>

<div class="callout amber">
  <b>What the brief does not require.</b> A customer-facing website, authentication, a
  hosted service or a real insurance decision. It requires a complete, measured and
  verifiable prototype. We built the engine first and added the product surface around
  it; the UI is a demonstration and reviewer console, not a production claims system.
</div>

<h3>Submission checklist</h3>
<table class="compact">
  <thead><tr><th style="width:34%">Deliverable</th><th style="width:44%">Where it is</th><th style="width:22%">Status</th></tr></thead>
  <tbody>
    <tr><td>Readable repository and setup</td><td><code>README.md</code>, <code>pyproject.toml</code></td><td class="ok">done</td></tr>
    <tr><td>Runnable on a complete dossier</td><td>CLI, API, portal; demo and voice claims</td><td class="ok">done</td></tr>
    <tr><td>EvidenceStore contract</td><td><code>contracts/evidence-store.schema.json</code></td><td class="ok">done</td></tr>
    <tr><td>Decision with verifiable citations</td><td><code>results/example-decision.json</code></td><td class="ok">done</td></tr>
    <tr><td>Fraud score and signals</td><td><code>results/METRICS.md</code>, portal Fraude tab</td><td class="ok">done</td></tr>
    <tr><td>Error and human-review case</td><td>CLM-SYN-002/003, nine perturbations</td><td class="ok">done</td></tr>
    <tr><td>Evaluation protocol and numbers</td><td>This report, <code>results/</code></td><td class="ok">done</td></tr>
    <tr><td>Limits, cost, latency, risks</td><td>Section 10</td><td class="ok">done</td></tr>
    <tr><td>5&ndash;8 minute presentation</td><td><code>report/vericlaim-slides.pdf</code>, <code>docs/demo-script.md</code></td><td class="ok">done</td></tr>
    <tr><td>No personal data or secrets</td><td>Synthetic pack; <code>.env</code> ignored; compliance scan</td><td class="ok">done</td></tr>
  </tbody>
</table>

<div class="page-break"></div>

<h2><span class="num">03 &middot; Architecture</span>Reading and deciding are different jobs</h2>

<p class="lead">The coordinator is pure Python. It decides the stages, retries and error
states. Language models never choose the control flow; they may only write a narrative
over evidence that has already been validated.</p>

<div class="arch">
  <div class="arch-row">
    <div class="node input" style="width:55mm"><strong>Claim dossier</strong><small>form &middot; estimate &middot; images &middot; voice &middot; policy</small></div>
  </div>
  <div class="arch-arrow">&darr;</div>
  <div class="arch-row">
    <div class="node" style="width:55mm"><strong>Validation</strong><small>required pieces &middot; file types &middot; quality &middot; typed issues</small></div>
  </div>
  <div class="arch-arrow">&darr;</div>
  <div class="arch-label">Specialists run in parallel</div>
  <div class="arch-row">
    <div class="node"><strong>Form agent</strong><small>JSON fields<br>dates &middot; amounts</small></div>
    <div class="node"><strong>Document agent</strong><small>text &middot; PDF<br>scan OCR</small></div>
    <div class="node"><strong>Image agent</strong><small>SVG geometry<br>photo detector</small></div>
    <div class="node"><strong>Audio agent</strong><small>Whisper base<br>date &middot; amount &middot; zone</small></div>
  </div>
  <div class="arch-arrow">&darr;</div>
  <div class="arch-row">
    <div class="node green" style="width:72mm"><strong>EvidenceStore</strong><small>stable IDs &middot; source &middot; confidence &middot; conclusion</small></div>
  </div>
  <div class="arch-arrow">&darr;</div>
  <div class="arch-row">
    <div class="node" style="width:55mm"><strong>Consistency audit</strong><small>dates &middot; amounts &middot; zones &middot; required evidence</small></div>
  </div>
  <div class="arch-arrow">&darr;</div>
  <div class="arch-split">
    <div class="arch-side">
      <div class="arch-label">Contract reasoning</div>
      <div class="node"><strong>BM25 retrieval</strong><small>optional dense rerank</small></div>
      <div class="arch-arrow">&darr;</div>
      <div class="node"><strong>Clause citations</strong><small>C-01 &hellip; C-05</small></div>
    </div>
    <div class="arch-side">
      <div class="arch-label">Fraud</div>
      <div class="node"><strong>Six weighted signals</strong><small>amount &middot; severity &middot; circumstances &middot; backdating &middot; delay &middot; zone</small></div>
      <div class="arch-arrow">&darr;</div>
      <div class="node"><strong>Score + band</strong><small>0.30 / 0.60 thresholds</small></div>
    </div>
  </div>
  <div class="arch-arrow">&darr;</div>
  <div class="arch-row">
    <div class="node core" style="width:80mm"><strong>Blind arbiter</strong><small>evidence store + clauses only &middot; deterministic rules win &middot; citations validated</small></div>
  </div>
  <div class="arch-arrow">&darr;</div>
  <div class="arch-row">
    <div class="node input" style="width:55mm"><strong>Decision + letter</strong><small>covered &middot; not covered &middot; undetermined</small></div>
  </div>
  <div class="arch-arrow">&darr;</div>
  <div class="arch-row">
    <div class="node green"><strong>Automatic</strong><small>pay / refuse</small></div>
    <div class="node" style="border-color:#b45309"><strong>Human review</strong><small>missing evidence / ambiguity</small></div>
    <div class="node" style="border-color:#b91c1c"><strong>Fraud review</strong><small>contradiction / high score</small></div>
  </div>
</div>

<h3 class="page-start">What is deterministic, what is probabilistic</h3>

<div class="two-col">
  <div class="card">
    <h3>Deterministic</h3>
    <ul>
      <li>Validation and typed error states</li>
      <li>Specialist orchestration and retries</li>
      <li>Coverage, policy window and eligibility rules</li>
      <li>Fraud weights, aggregation and bands</li>
      <li>Citation validation and letter template</li>
    </ul>
  </div>
  <div class="card">
    <h3>Probabilistic</h3>
    <ul>
      <li>Extraction confidence from OCR/ASR/vision</li>
      <li>Optional dense clause reranking</li>
      <li>Optional LLM narrative (validated)</li>
      <li>Photo detection scores and thresholds</li>
      <li>Nothing probabilistic can change a rule silently</li>
    </ul>
  </div>
</div>

<div class="callout">
  <b>The evidence boundary.</b> The arbiter receives a serialized brief containing only
  the EvidenceStore, the retrieved clauses and the computed summaries. A test deletes
  every raw attachment and re-runs the decision; the outcome is identical
  (<code>tests/test_arbiter_blind.py</code>). This is the property that makes the
  explanation auditable.
</div>

<h3>Design decisions that carry the audit trail</h3>
<table>
  <thead><tr><th style="width:24%">Decision</th><th style="width:43%">Why it matters</th><th style="width:33%">Consequence</th></tr></thead>
  <tbody>
    <tr><td><b>Evidence boundary</b></td><td>The arbiter cannot quote a raw file it has not seen as structured evidence.</td><td>Every sentence maps to a stable ID; the blind-arbiter test is possible.</td></tr>
    <tr><td><b>Deterministic rules win</b></td><td>Coverage and routing are insurance decisions, not generation tasks.</td><td>The LLM can write the narrative but cannot change the route.</td></tr>
    <tr><td><b>Typed failures</b></td><td>A missing or corrupt piece is a state, not an exception that hides the dossier.</td><td>Nine perturbations all reach a serializable outcome.</td></tr>
    <tr><td><b>Optional LLM</b></td><td>The prototype must run offline and reproducibly.</td><td>No key required; the fallback is validated like any other output.</td></tr>
  </tbody>
</table>

<div class="page-break"></div>

<h2><span class="num">04 &middot; Multimodal evidence</span>Four readers, one shared language</h2>

<p class="lead">Each specialist reads only the material that matches its role and writes
the same shape of evidence. The result is a single store that a reviewer can scan, a
fraud layer can reason over, and a decision can cite.</p>

<figure>
  <img src="assets/chart-evidence-mix-light.png" alt="EvidenceStore composition by modality">
  <figcaption><b>Figure 1.</b> Evidence composition for the demo and voice dossiers. Both
  produce 16 entries; the voice dossier swaps one form entry for four audio entries.
  Source: <code>results/evidence-summary.json</code>.</figcaption>
</figure>

<table>
  <thead><tr><th style="width:14%">Modality</th><th style="width:25%">Input</th><th style="width:28%">Technology</th><th style="width:33%">Evidence and measured behaviour</th></tr></thead>
  <tbody>
    <tr><td><b>Form</b></td><td><code>claim.json</code>: incident, amount, policy, attachments</td><td>Pydantic contracts; typed validation; policy book lookup</td><td><code>ev-form-*</code>; six entries in the demo claim. Missing or contradictory fields become typed issues, never silent defaults.</td></tr>
    <tr><td><b>Documents</b></td><td>Text estimate, PDF with a text layer, scanned image/PDF</td><td>Label-driven French/English parser; pypdf; RapidOCR on CPU; pypdfium2 for page rendering</td><td><code>ev-pdf-*</code>; amount 3/3, date 3/3 on the labelled cases. OCR repairs numeric confusions such as <code>185o</code> &rarr; <code>1850</code>.</td></tr>
    <tr><td><b>Images</b></td><td>SVG damage drawings; optional real photos</td><td>Geometry: alert-colour overlays, body-relative zones, area-ratio severity. Photos: YOLO11n 7-class own model or public 2-class model</td><td><code>ev-image-*</code>; three entries in the demo. Own detector: mAP50 0.314, 304/400 images at 0.15. Public baseline: 391/400 at 0.15.</td></tr>
    <tr><td><b>Audio</b></td><td>Optional French voice statement (MP3/WAV)</td><td>Whisper <code>base</code> via faster-whisper, CPU; PyAV pinned &lt; 13</td><td><code>ev-audio-transcript</code>, <code>ev-audio-incident-date</code>, <code>ev-audio-amount</code>, <code>ev-audio-zone</code>; four entries, confidence 0.70&ndash;0.85. Demo voice is synthetic TTS.</td></tr>
    <tr><td><b>Contract</b></td><td>Synthetic policy contract and policy book</td><td>Clause registry; BM25 retrieval; optional multilingual MiniLM rerank</td><td><code>ev-policy-*</code> and clause IDs <code>C-01&hellip;C-05</code>; every decision citation is checked against the registry.</td></tr>
  </tbody>
</table>

<h3 class="page-start">Datasets, licences and scope</h3>

<div class="two-col">
  <div class="card">
    <h3>Datasets and licences</h3>
    <table class="compact">
      <thead><tr><th>Data</th><th>Licence</th><th>Use</th></tr></thead>
      <tbody>
        <tr><td>Synthetic claim pack</td><td>Starter repo</td><td>Demo, four official cases, policies, clauses</td></tr>
        <tr><td>VehiDE</td><td>Apache-2.0</td><td>Photo training and 400-image validation; images never committed</td></tr>
        <tr><td>Public 2-class model</td><td>Apache-2.0</td><td>Recall baseline; weights downloaded, never committed</td></tr>
        <tr><td>Whisper / faster-whisper</td><td>MIT / MIT</td><td>Local French transcription</td></tr>
        <tr><td>Ultralytics YOLO</td><td>AGPL-3.0</td><td>Local inference only; redistribution review required</td></tr>
      </tbody>
    </table>
  </div>
  <div class="card">
    <h3>Why four modalities matter</h3>
    <p>The form supplies the declared facts, the estimate supplies the amount, the images
    supply the observed damage and zones, the voice statement supplies a narrative the
    customer actually gave, and the contract supplies the rule. The consistency audit can
    only catch a wrong-side or wrong-amount claim when at least two of those sources
    disagree.</p>
    <p class="small muted">All names, policies, amounts and events are fictional. No
    personal or customer data is used.</p>
  </div>
</div>

<h3>Dataset preparation and what stays out of Git</h3>
<table class="compact">
  <thead><tr><th style="width:30%">Dataset / artifact</th><th style="width:38%">Prepared locally</th><th style="width:32%">Repository policy</th></tr></thead>
  <tbody>
    <tr><td>VehiDE full set</td><td>11,621 annotated train images, 2,324 validation images; no clean class</td><td>Never committed; download instructions in <code>data/vehide/README.md</code></td></tr>
    <tr><td>Team training subset</td><td>2,500 train / 400 validation, VIA polygons converted to YOLO boxes</td><td>Converter and split script committed; images ignored</td></tr>
    <tr><td>Public two-class sample</td><td>400 validation images for the new comparison; early 30-image sanity sample</td><td>Metrics JSON committed; weights downloaded, never committed</td></tr>
    <tr><td>Team detector weights</td><td>YOLO11n, 7 classes, 20 epochs, CPU</td><td>Weights ignored; training and evaluation scripts committed</td></tr>
    <tr><td>Runtime state and secrets</td><td><code>var/</code>, <code>.env</code>, provider keys</td><td>Ignored; no secret is tracked</td></tr>
  </tbody>
</table>

<div class="callout gray">
  <b>Privacy by construction.</b> The project never needs a real customer dossier: the
  demo pack is synthetic, the voice sample is TTS, and the public dataset is used only
  locally for model evaluation. A production deployment would still need a retention and
  access policy.
</div>

<div class="page-break"></div>

<h2><span class="num">05 &middot; Product flow</span>From an uploaded claim to a downloadable decision</h2>

<p class="lead">The demo is not a mock-up of a screen: the same pipeline that produces the
committed results also accepts an uploaded dossier or a ZIP batch, stores the run, and
exposes every artifact a reviewer needs.</p>

<figure>
  <div class="shot"><img src="assets/portal-decision.png" alt="VeriClaim decision view"></div>
  <figcaption><b>Figure 2.</b> The decision view in the local portal: route, fraud score,
  eligible amount, confidence, citations, four downloads, and the evidence / fraud /
  coherence / letter tabs. All data synthetic.</figcaption>
</figure>

<div class="steps">
  <div class="step"><div class="n">1</div><b>Intake</b><span>Upload one claim as files or a ZIP; or pick a shipped dossier. Sample ZIPs are available in the page.</span></div>
  <div class="step"><div class="n">2</div><b>Analyse</b><span>The same four specialists, evidence store, audit, contract and fraud layers run unchanged.</span></div>
  <div class="step"><div class="n">3</div><b>Inspect</b><span>Decision, evidence IDs, signals, contradictions and letter. A selected batch claim is inspectable.</span></div>
  <div class="step"><div class="n">4</div><b>Download or review</b><span>JSON, letter, evidence CSV and audit ZIP; or record a reviewer decision in the queue.</span></div>
</div>

<h3 class="page-start">Modes and intake controls</h3>

<div class="two-col">
  <div class="card">
    <h3>Four portal modes</h3>
    <ul>
      <li><b>Démonstration</b> &mdash; six synthetic dossiers plus three perturbations.</li>
      <li><b>Déposer un dossier</b> &mdash; one claim or a ZIP batch; sample ZIPs; downloads.</li>
      <li><b>Évaluation</b> &mdash; committed metrics and the 40-claim benchmark.</li>
      <li><b>File de revue</b> &mdash; pending runs and a reviewer decision log.</li>
    </ul>
    <p class="small muted">FastAPI exposes the same intake as a multipart endpoint;
    <code>vericlaim run</code> remains the batch-friendly CLI.</p>
  </div>
  <div class="card">
    <h3>Intake security and limits</h3>
    <table class="compact">
      <tbody>
        <tr><td>Per file / total</td><td class="num">25 MB / 120 MB</td></tr>
        <tr><td>Files / claims per batch</td><td class="num">60 / 25</td></tr>
        <tr><td>ZIP checks</td><td>zip-slip, symlinks, duplicates, size bombs</td></tr>
        <tr><td>Claim checks</td><td>attachment paths must stay inside the upload root</td></tr>
        <tr><td>Retention</td><td>temporary materialisation; run store only</td></tr>
      </tbody>
    </table>
    <p class="small muted">No authentication: this is a local prototype, not a
    multi-tenant service.</p>
  </div>
</div>

<div class="callout amber">
  <b>What the portal is not.</b> It is a reviewer console and an intake demo, not a
  production claims system. It has no login, no tenant isolation and no retention policy;
  those are documented as the next product steps, not hidden behind the demo.
</div>

<h3>API, CLI and reviewer workflow</h3>
<table class="compact">
  <thead><tr><th style="width:34%">Surface</th><th style="width:42%">Action</th><th style="width:24%">Output</th></tr></thead>
  <tbody>
    <tr><td><code>POST /claims</code></td><td>Process a local folder path</td><td>Decision JSON + run ID</td></tr>
    <tr><td><code>POST /claims/upload</code></td><td>Multipart files or one ZIP batch</td><td>Decision or batch list</td></tr>
    <tr><td><code>GET /claims/{run_id}</code></td><td>Read a stored decision</td><td>Run JSON</td></tr>
    <tr><td><code>vericlaim run</code></td><td>Process one folder from the CLI</td><td>Decision JSON</td></tr>
    <tr><td>Portal <b>File de revue</b></td><td>Select a pending run, record reviewer, outcome and reason</td><td>Append-only <code>var/reviews.jsonl</code></td></tr>
  </tbody>
</table>
<p class="small muted">The reviewer workflow is deliberately small: a queue of pending
runs, a stored decision for inspection, and a local review log. It is the seed of a real
human-in-the-loop process, not a ticketing system.</p>

<div class="page-break"></div>

<h2><span class="num">06 &middot; Fraud and decision</span>Signals for attention, rules for the outcome</h2>

<p class="lead">The fraud score answers &ldquo;should a human look at this?&rdquo;. It does
not answer &ldquo;did this person commit fraud?&rdquo;. The decision rules are separate,
deterministic, and coverage-first.</p>

<figure>
  <img src="assets/chart-fraud-scores-light.png" alt="Fraud score by official case">
  <figcaption><b>Figure 3.</b> Official case scores. CLM-SYN-003 is the only case above
  the 0.60 review threshold; the other three sit at the 0.05 base score. Source:
  <code>results/decision-CLM-SYN-00*.json</code>.</figcaption>
</figure>

<figure>
  <img src="assets/chart-fraud-signals-light.png" alt="Fraud signal strengths for CLM-SYN-003">
  <figcaption><b>Figure 4.</b> Why CLM-SYN-003 crosses the threshold: the declared amount
  differs from the estimate, the declared severity does not match the magnitude, and the
  circumstances are hard to verify. Each signal carries its weight and its evidence
  references.</figcaption>
</figure>

<div class="callout amber">
  <b>Reading the score.</b> It is a transparent review prior built from six signals, not
  proof of fraud and not the routing decision. The rule table decides; the score opens a
  review when the signals or the contradictions justify it.
</div>

<h3 class="page-start">Decision rules and citation validation</h3>

<table>
  <thead><tr><th style="width:23%">Rule (in order)</th><th style="width:46%">Condition</th><th style="width:31%">Outcome</th></tr></thead>
  <tbody>
    <tr><td><b>Coverage</b></td><td>Incident type not covered by the policy</td><td><code>not_covered</code>, automatic, exclusion clause cited</td></tr>
    <tr><td><b>Policy window</b></td><td>Incident date outside the coverage period</td><td><code>not_covered</code>, automatic, C-01 cited</td></tr>
    <tr><td><b>Required evidence</b></td><td>Missing estimate, required image or key form field</td><td><code>undetermined</code>, human review, C-03 cited</td></tr>
    <tr><td><b>Consistency</b></td><td>Material contradiction between two sources</td><td><code>undetermined</code>, fraud review, contradiction shown</td></tr>
    <tr><td><b>Fraud band</b></td><td>Score &ge; 0.60</td><td><code>undetermined</code>, fraud review</td></tr>
    <tr><td><b>Default</b></td><td>Coverage confirmed and evidence consistent</td><td><code>covered</code>, automatic, amount &minus; deductible</td></tr>
  </tbody>
</table>

<div class="two-col">
  <div class="decision-card">
    <div class="head"><strong>CLM-DEMO-001</strong><span class="badge green">covered &middot; automatic</span></div>
    <div class="metrics">
      <div class="metric"><span>Fraud score</span><b>0.05</b></div>
      <div class="metric"><span>Eligible</span><b>1 550 &euro;</b></div>
      <div class="metric"><span>Confidence</span><b>0.90</b></div>
    </div>
    <p>Collision cover confirmed. The 1 850 &euro; estimate minus the 300 &euro; deductible
    gives 1 550 &euro;. Every sentence is backed by an evidence ID and a clause.</p>
    <p class="tiny">Citations: ev-form-incident-date &middot; C-01 &middot; C-05 &middot; ev-pdf-estimate-amount &middot; ev-policy-deductible</p>
  </div>
  <div class="card">
    <h3>Three-level citation validation</h3>
    <ol>
      <li><b>Existence</b> &mdash; the cited evidence ID is in the store and the clause is in the registry.</li>
      <li><b>Support</b> &mdash; the conclusion text is supported by the evidence it cites.</li>
      <li><b>Anchor</b> &mdash; the clause is relevant to the decision and not a random policy sentence.</li>
    </ol>
    <p>An invalid decision is rejected and regenerated; if the provider is unavailable or
    the output remains invalid, the deterministic fallback is used. The committed results
    contain <b>zero invalid citations</b>.</p>
  </div>
</div>

<div class="callout">
  <b>No automatic accusation.</b> A fraud review is a request for a human to look at a
  contradiction. The explanation says so explicitly. The score, the weights and the
  evidence references are exposed; the decision never asserts intent.
</div>

<h3>Failure modes the validator is designed for</h3>
<table class="compact">
  <thead><tr><th style="width:31%">Failure</th><th style="width:39%">Behaviour</th><th style="width:30%">Observable</th></tr></thead>
  <tbody>
    <tr><td>Invented evidence ID</td><td>Rejected; narrative regenerated; fallback if it repeats</td><td><code>citation_invalid</code> issue, regenerated count</td></tr>
    <tr><td>Real ID, unsupported claim</td><td>Rejected by the support check; the rule table still decides</td><td>Explanation rewritten or deterministic fallback</td></tr>
    <tr><td>Missing or irrelevant clause</td><td>Clause anchor check fails; decision cannot cite it</td><td>Zero invalid citations in committed runs</td></tr>
    <tr><td>Provider down or malformed JSON</td><td>Deterministic fallback; the dossier is never lost</td><td><code>decision_basis = deterministic_fallback</code></td></tr>
  </tbody>
</table>

<div class="page-break"></div>

<h2><span class="num">07 &middot; Evaluation</span>What was measured, on which split, and what it means</h2>

<p class="lead">The four synthetic cases are the development set. The nine perturbations
and the 40 generated claims are the unseen splits used for the reported numbers. Labels
for the generated claims were written from the policy clauses before the run; prompts and
weights were not tuned on them.</p>

<table>
  <thead><tr><th>Official case</th><th>Expected behaviour</th><th>Measured decision</th><th>Route</th><th class="num">Fraud</th><th class="num">Eligible</th><th>Citations</th></tr></thead>
  <tbody>
    <tr><td>CLM-SYN-001</td><td>covered, deductible applied</td><td class="ok">covered</td><td>automatic</td><td class="num">0.0500</td><td class="num">1 550 &euro;</td><td>C-01, C-05</td></tr>
    <tr><td>CLM-SYN-002</td><td>human review, missing estimate</td><td class="ok">undetermined</td><td>human_review</td><td class="num">0.0500</td><td class="num">0 &euro;</td><td>C-03</td></tr>
    <tr><td>CLM-SYN-003</td><td>fraud review, contradictions</td><td class="ok">undetermined</td><td>fraud_review</td><td class="num">0.6439</td><td class="num">0 &euro;</td><td>C-04</td></tr>
    <tr><td>CLM-SYN-004</td><td>not covered, exclusion cited</td><td class="ok">not_covered</td><td>automatic</td><td class="num">0.0500</td><td class="num">0 &euro;</td><td>C-02</td></tr>
  </tbody>
</table>

<figure>
  <img src="assets/chart-benchmark-light.png" alt="Held-out benchmark metrics">
  <figcaption><b>Figure 5.</b> The 40-claim held-out benchmark: decisions, routes and
  citations are perfect; the numeric fraud score is not the routing mechanism. The five
  tampered cases score 0.33 and are routed to fraud review by the consistency
  contradiction. Source: <code>results/benchmark-40.json</code>.</figcaption>
</figure>

<h3 class="page-start">Perturbations and operating metrics</h3>

<div class="two-col">
  <div class="card">
    <h3>Nine perturbations, nine expected behaviours</h3>
    <table class="compact">
      <tbody>
        <tr><td>Missing repair estimate</td><td class="ok">human review</td></tr>
        <tr><td>Incident outside policy window</td><td class="ok">not covered</td></tr>
        <tr><td>Corrupt image</td><td class="ok">typed low-quality issue</td></tr>
        <tr><td>Declared amount tampered</td><td class="ok">fraud review</td></tr>
        <tr><td>Malformed model output</td><td class="ok">rejected, regenerated</td></tr>
        <tr><td>Model unavailable</td><td class="ok">deterministic fallback</td></tr>
        <tr><td>Scanned estimate</td><td class="ok">OCR fields extracted</td></tr>
        <tr><td>Prompt injection</td><td class="ok">decision unchanged</td></tr>
        <tr><td>Out-of-domain claim</td><td class="ok">not covered</td></tr>
      </tbody>
    </table>
  </div>
  <div class="card">
    <h3>Operating metrics</h3>
    <table class="compact">
      <tbody>
        <tr><td>Decision accuracy (official)</td><td class="num">1.00 (4/4)</td></tr>
        <tr><td>Route accuracy (40 claims)</td><td class="num">1.00 (40/40)</td></tr>
        <tr><td>Automatic precision / review recall</td><td class="num">1.00 / 1.00</td></tr>
        <tr><td>Abstention rate (official)</td><td class="num">0.50</td></tr>
        <tr><td>Invalid citations</td><td class="num">0</td></tr>
        <tr><td>Unsafe automatic payments</td><td class="num">0</td></tr>
        <tr><td>Extraction (amount / date)</td><td class="num">3/3 &middot; 3/3</td></tr>
        <tr><td>Latency mean / p95</td><td class="num">5.58 / 10.66 ms</td></tr>
        <tr><td>Cost without provider</td><td class="num">0 &euro;</td></tr>
      </tbody>
    </table>
  </div>
</div>

<div class="callout amber">
  <b>The honest nuance.</b> The stand-alone fraud-score recall at 0.60 is 0/0 on the
  40-claim benchmark: the five tampered cases score 0.33 and are routed to fraud review by
  the consistency contradiction, not by the numeric score. The route and decision are
  correct; the score is a review aid, not the decision. On the four official cases the
  fraud metric is 1.00/1.00/1.00, but that is one positive and two negatives, not
  statistical evidence.
</div>

<h3>What remains unmeasured</h3>
<p class="small"><b>Unmeasured:</b> clean-photo false positives (VehiDE has no clean
class), real customer audio, production fraud rates, load and authentication.</p>

<p class="small"><b>Benchmark scenarios (five claims each):</b></p>
<table class="compact table-tight">
  <thead><tr><th>Scenario</th><th class="num">Cases</th><th class="num">Matched</th><th class="num">Unsafe</th></tr></thead>
  <tbody>
    <tr><td>covered</td><td class="num">5</td><td class="num">5</td><td class="num">0</td></tr>
    <tr><td>missing estimate</td><td class="num">5</td><td class="num">5</td><td class="num">0</td></tr>
    <tr><td>amount tampered</td><td class="num">5</td><td class="num">5</td><td class="num">0</td></tr>
    <tr><td>date outside window</td><td class="num">5</td><td class="num">5</td><td class="num">0</td></tr>
    <tr><td>mechanical failure</td><td class="num">5</td><td class="num">5</td><td class="num">0</td></tr>
    <tr><td>estimate before incident</td><td class="num">5</td><td class="num">5</td><td class="num">0</td></tr>
    <tr><td>missing damage photo</td><td class="num">5</td><td class="num">5</td><td class="num">0</td></tr>
    <tr><td>scanned estimate</td><td class="num">5</td><td class="num">5</td><td class="num">0</td></tr>
  </tbody>
</table>

<div class="page-break"></div>

<h2><span class="num">08 &middot; Vision, audio and documents</span>The model that works, and the model that does not</h2>

<p class="lead">We trained a 7-class YOLO11n on 2,500 VehiDE images and compared it with a
public two-class baseline on the same 400 validation images. The comparison is deliberately
honest: the public model detects damage more often, but it does not identify the damage
type or the zone.</p>

<figure>
  <img src="assets/chart-vehide-detection-light.png" alt="Damage detection on 400 VehiDE validation images">
  <figcaption><b>Figure 6.</b> Image-level detection versus confidence on 400 VehiDE
  validation images. All images contain damage, so this is recall, not precision. Our
  7-class model is below the two-class baseline but provides the class vocabulary the
  pipeline needs. Sources: <code>results/detector-thresholds-v1.json</code>,
  <code>results/vehide-public-model.json</code>.</figcaption>
</figure>

<div class="two-col">
  <figure>
    <img src="assets/chart-vehide-classes-light.png" alt="Per-class AP50 for the 7-class detector">
    <figcaption><b>Figure 7.</b> Per-class AP50. Compact parts (glass, missing part) learn
    well; thin or rare damage (tear, dent, scratch) does not. Source:
    <code>results/vehide-own-model.json</code>.</figcaption>
  </figure>
  <figure>
    <img src="assets/chart-training-curve-light.png" alt="20-epoch training curve">
    <figcaption><b>Figure 8.</b> The 20-epoch training curve. A class-balanced 25-epoch
    retry was stopped after two epochs: 4-core CPU throughput was ~9&ndash;12 min/epoch,
    projecting a ~5 h run. The negative result and the GPU path are documented in
    <code>docs/vision-error-analysis.md</code>.</figcaption>
  </figure>
</div>

<h3 class="page-start">Error analysis and modality limits</h3>
<p><b>Class imbalance.</b> Validation instances are dominated by scratches (443), then
dents (162), tears (99), missing parts (62), broken lamps (55), punctures (48) and broken
glass (59). Rare classes receive fewer gradients per epoch.</p>
<p><b>Thin, elongated damage.</b> Tears and scratches are long thin polygons. An
axis-aligned box adds background, and 320 px resolution loses the structure. Their AP50
(0.077 and 0.171) is far below compact classes such as broken glass (0.652) and missing
part (0.538).</p>
<p><b>Limited training budget.</b> 2,500 of 11,621 images and 20 epochs on a 4-core CPU;
the model underfits compared with a GPU run. The tuned confidence 0.15 is a recall
choice: 304/400 images instead of 237/400 at 0.25, with more boxes per image.</p>
<p><b>Task difference.</b> The public two-class model has more data and an easier label
space (dent/scratch). It is kept as the recall default; our 7-class model is the
class-aware option. Neither localises a car part, which is the next real improvement.</p>

<div class="two-col">
  <div class="card">
    <h3>Audio: measured ASR finding</h3>
    <p><code>tiny</code> misheard &ldquo;2026&rdquo; as &ldquo;2016&rdquo; and
    &ldquo;choc lat&eacute;ral&rdquo; as &ldquo;chocolat&eacute;rale&rdquo;.
    <code>base</code> transcribes the synthetic French statement correctly and produces
    four evidence entries. The default is now <code>base</code>; the demo voice is TTS,
    not a real recording.</p>
  </div>
  <div class="card">
    <h3>Documents: OCR and PDFs</h3>
    <p>Text and PDF text layers are parsed directly. Scanned estimates are read with
    RapidOCR; image-only PDFs are rendered page by page with pypdfium2. Numeric
    confusions are repaired before comparison. Fully scanned multi-page layout
    reconstruction remains a limitation.</p>
  </div>
</div>

<h3>Model comparison on the same 400 validation images</h3>
<table class="compact">
  <thead><tr><th>Model</th><th>Labels</th><th class="num">mAP50</th><th class="num">Detection @ 0.15</th><th class="num">Detection @ 0.25</th><th>Licence</th></tr></thead>
  <tbody>
    <tr><td>Team YOLO11n</td><td>7 damage classes</td><td class="num">0.314</td><td class="num">304/400 (76.0 %)</td><td class="num">237/400 (59.3 %)</td><td>Trained by team; weights not committed</td></tr>
    <tr><td>Public two-class</td><td>dent / scratch</td><td class="num">&mdash;</td><td class="num">391/400 (97.8 %)</td><td class="num">377/400 (94.2 %)</td><td>Apache-2.0; weights not committed</td></tr>
    <tr><td>Zero-shot YOLO-World</td><td>prompted</td><td class="num">&mdash;</td><td class="num">0/30 sample</td><td class="num">&mdash;</td><td>Ultralytics assets; fallback only</td></tr>
  </tbody>
</table>

<div class="callout teal">
  <b>What we would do next.</b> A properly licensed car-parts segmentation model for zone
  localisation; a GPU training run with segmentation labels; real recorded audio with
  speaker checks; layout-aware OCR; and a calibrated fraud model trained on a public
  tabular dataset.
</div>

<div class="page-break"></div>

<h2><span class="num">09 &middot; Engineering quality</span>Tests, security and reproducibility</h2>

<p class="lead">The prototype is meant to be inspected, not just demoed. The table below
summarises what is automatically checked and where the evidence lives.</p>

<div class="two-col">
  <div class="card">
    <h3>Test suite by area (229 tests)</h3>
    <table class="compact">
      <thead><tr><th>Area</th><th class="num">Tests</th></tr></thead>
      <tbody>
        <tr><td>Agents: image, document, photo, form, audio, consistency</td><td class="num">86</td></tr>
        <tr><td>Reasoning: LLM, fraud, blind arbiter</td><td class="num">35</td></tr>
        <tr><td>Intake, API, exports, review, portal</td><td class="num">35</td></tr>
        <tr><td>Contracts, evidence, persistence</td><td class="num">31</td></tr>
        <tr><td>Evaluation, VehiDE, benchmark, dataset</td><td class="num">21</td></tr>
        <tr><td>Ingest, pipeline, end-to-end sample</td><td class="num">21</td></tr>
        <tr><td><b>Total</b></td><td class="num"><b>229</b></td></tr>
      </tbody>
    </table>
  </div>
  <div class="card">
    <h3>Quality gates</h3>
    <table class="compact">
      <tbody>
        <tr><td><code>pytest -q</code></td><td class="ok">229 passed</td></tr>
        <tr><td><code>scripts/run_e2e_checks.py</code></td><td class="ok">8/8</td></tr>
        <tr><td>Official cases</td><td class="ok">4/4</td></tr>
        <tr><td>Perturbations</td><td class="ok">9/9</td></tr>
        <tr><td>Held-out benchmark</td><td class="ok">40/40</td></tr>
        <tr><td>Invalid citations</td><td class="ok">0</td></tr>
        <tr><td>Unsafe automatic payments</td><td class="ok">0</td></tr>
        <tr><td>Secrets / large files / control-room docs</td><td class="ok">none tracked</td></tr>
      </tbody>
    </table>
  </div>
</div>

<h3 class="page-start">Failure handling and reproducibility</h3>
<table>
  <thead><tr><th style="width:26%">Failure</th><th style="width:38%">Behaviour</th><th style="width:36%">Evidence</th></tr></thead>
  <tbody>
    <tr><td>Missing file or unsupported type</td><td>Typed <code>invalid_input</code> issue; decision still serializable</td><td>Nine perturbations, tests</td></tr>
    <tr><td>Corrupt or empty image</td><td><code>low_quality</code>; the rest of the dossier still runs</td><td><code>test_ingest.py</code>, perturbation suite</td></tr>
    <tr><td>Model or provider unavailable</td><td>Deterministic fallback; no silent exception</td><td><code>test_llm.py</code>, perturbation suite</td></tr>
    <tr><td>Malformed model output</td><td>Rejected and regenerated; fallback if still invalid</td><td>Citation validator, tests</td></tr>
    <tr><td>Upload path traversal / symlink</td><td>Rejected before the pipeline sees the folder</td><td><code>test_intake.py</code></td></tr>
    <tr><td>Oversized or too many files</td><td>Rejected with a clear limit (25 MB, 120 MB, 60 files)</td><td><code>intake.py</code>, tests</td></tr>
  </tbody>
</table>

<h3>Reproduce it</h3>
<pre>cd vericlaim
python -m venv .venv &amp;&amp; source .venv/bin/activate
pip install -e ".[dev,ocr,audio,demo]"
vericlaim eval
python scripts/run_e2e_checks.py
pytest -q
streamlit run demo/app.py          # portal
vericlaim serve --port 8000        # API</pre>
<p class="small muted">The report and deck are generated by <code>python scripts/build_report.py</code>
and <code>python scripts/build_slides.py</code>; charts come from the committed JSON in
<code>results/</code>. No optional provider key is required.</p>

<h3>Compliance and packaging checks</h3>
<table class="compact">
  <thead><tr><th style="width:42%">Check</th><th style="width:30%">Result</th><th style="width:28%">How</th></tr></thead>
  <tbody>
    <tr><td>No <code>.env</code> or API key tracked</td><td class="ok">clean</td><td><code>git ls-files</code>, compliance scan</td></tr>
    <tr><td>No file larger than 5 MB tracked</td><td class="ok">clean</td><td><code>git ls-files -z | du -k</code></td></tr>
    <tr><td>Weights, datasets and runs ignored</td><td class="ok">clean</td><td><code>git check-ignore</code></td></tr>
    <tr><td>No control-room or planning documents in the fork</td><td class="ok">clean</td><td>Repository audit, 11 Dec 2026</td></tr>
    <tr><td>All data synthetic</td><td class="ok">clean</td><td>Starter pack, TTS fixture, no customer data</td></tr>
  </tbody>
</table>

<div class="page-break"></div>

<h2><span class="num">10 &middot; Limits, risks and ethics</span>What can go wrong, and what we do about it</h2>

<p class="lead">A prototype that claims no risk is not credible. The matrix below lists the
risks that matter for this system, the mitigation that is actually implemented, and the
residual risk a reviewer should keep in mind.</p>

<table>
  <thead><tr><th style="width:23%">Risk</th><th style="width:12%">Impact</th><th style="width:38%">Mitigation</th><th style="width:27%">Residual</th></tr></thead>
  <tbody>
    <tr><td>Missed damage on a real photo</td><td class="warn">High</td><td>Two detector options, tuned recall threshold, vector path for the demo, review routing</td><td>No clean-image false-positive measurement; no zone localisation</td></tr>
    <tr><td>Wrong zone from a photo</td><td class="warn">High</td><td>Photos cannot create a zone contradiction; only vector geometry and declared zones can</td><td>Part segmentation is a future step</td></tr>
    <tr><td>Fraud score overfits the small pack</td><td class="warn">High</td><td>Score is a review prior; deterministic rules decide; no automatic accusation; signals are exposed</td><td>Fraud P/R/F1 is 1.00 on four cases, not a generalisation claim</td></tr>
    <tr><td>OCR or ASR misreads a field</td><td>Medium</td><td>Confidence shown; contradictions trigger review; numeric repair; typed extraction issues</td><td>Real scans and accents remain harder than the synthetic demo</td></tr>
    <tr><td>Invented citation from an LLM</td><td class="warn">High</td><td>Three-level validator; reject and regenerate; deterministic fallback</td><td>Provider behaviour can change; the validator is the backstop</td></tr>
    <tr><td>Upload abuse or traversal</td><td>Medium</td><td>Size/count limits, zip-slip and symlink rejection, temporary materialisation</td><td>No authentication or rate limiting in the local prototype</td></tr>
    <tr><td>Personal data in a dossier</td><td class="warn">High</td><td>Synthetic data only; <code>.env</code> ignored; no real customer data in the repo</td><td>A production deployment needs a privacy and retention policy</td></tr>
  </tbody>
</table>

<div class="two-col">
  <div class="card">
    <h3>Known limitations</h3>
    <ul>
      <li>No part segmentation: real photos cannot localise damage to a car part.</li>
      <li>No clean class in VehiDE: false positives on undamaged photos are unmeasured.</li>
      <li>Audio is French-only, demoed on synthetic TTS; no speaker verification.</li>
      <li>Fully scanned multi-page PDFs are rendered page by page; layout-aware tables are future work.</li>
      <li>Fraud metrics demonstrate the mechanism, not production generalisation.</li>
      <li>The portal and API are local: no authentication, retention or multi-tenancy.</li>
      <li>No recorded 5&ndash;8 minute video yet; the deck and a 7-minute script exist.</li>
    </ul>
  </div>
  <div class="card">
    <h3>Ethics and data protection</h3>
    <ul>
      <li>Fraud is a <b>review signal</b>, never an automatic accusation or a payment refusal on its own.</li>
      <li>No protected attributes are used; the synthetic pack contains fictional identities only.</li>
      <li>Every decision shows the evidence and the clause that support it; a reviewer can disagree.</li>
      <li>Third-party licences are listed in <code>THIRD_PARTY_LICENSES.md</code>; Ultralytics AGPL-3.0 is used for local inference only.</li>
      <li>The demo can be run offline; no claim data leaves the machine.</li>
    </ul>
  </div>
</div>



<div class="page-break"></div>

<h2><span class="num">11 &middot; Demonstration</span>A seven-minute story the jury can follow</h2>

<p class="lead">The demo follows the brief&rsquo;s five-step format: present the dossier,
show the specialists, show the evidence IDs, show the decision and citations, then run a
degraded case. The portal makes the same chain visible without a terminal.</p>

<div class="steps five">
  <div class="step"><div class="n">1</div><b>Dossier</b><span>Open <code>data/sample-claim</code>: form, three SVG drawings, estimate. Mention the voice variant.</span></div>
  <div class="step"><div class="n">2</div><b>Analysis</b><span>Run the demo claim; show the decision header and the four downloads.</span></div>
  <div class="step"><div class="n">3</div><b>Evidence</b><span>Open Preuves: IDs, sources, confidence. The arbiter never sees the raw files.</span></div>
  <div class="step"><div class="n">4</div><b>Decision</b><span>Show fraud signals, coherence, citations C-01/C-05 and the letter draft.</span></div>
  <div class="step"><div class="n">5</div><b>Degraded case</b><span>Missing estimate &rarr; human review; tampered amount &rarr; fraud review with the 81 % contradiction.</span></div>
</div>

<div class="two-col">
  <div class="card">
    <h3>Five questions, short answers</h3>
    <p><b>Deterministic vs probabilistic?</b> Orchestration, rules, weights, eligibility and
    citation validation are deterministic. Extraction confidence, optional reranking and
    the LLM narrative are probabilistic; the model never chooses control steps.</p>
    <p><b>Why can the arbiter not read raw files?</b> It receives only the serialized
    EvidenceStore, clauses and summaries. A test deletes the raw attachments and the
    decision is unchanged.</p>
    <p><b>How is an invented citation caught?</b> Existence, textual support and clause
    anchoring; invalid output is rejected and regenerated or replaced by the fallback.</p>
  </div>
  <div class="card">
    <h3>Five questions, continued</h3>
    <p><b>Which cases must go to a human?</b> Missing required evidence, material
    contradictions, a score at or above 0.60, unreadable or out-of-domain input, and any
    failed extraction.</p>
    <p><b>What is measured and what is not?</b> Measured: 4/4 official, 9/9 perturbations,
    40/40 benchmark, 229 tests, 400 VehiDE images, OCR/ASR, latency and cost. Unmeasured:
    clean-photo false positives, real customer audio, production fraud rates, load and
    authentication.</p>
  </div>
</div>

<div class="dark-band">
  <h3>What the jury should remember</h3>
  <p><b>1.</b> The evidence boundary is enforced by code and tested. <b>2.</b> The decision
  is deterministic even when a model writes the narrative. <b>3.</b> The failures are
  visible: typed issues, contradictions, review routes and a downloadable audit trail.
  <b>4.</b> The numbers are committed, reproducible and honest about what they do not
  prove.</p>
</div>



<div class="callout gray">
  <b>Contact.</b> ayoub bounader &middot; bne.ayoub@gmail.com &middot; ahmed bounadar &middot;
  ahmed.bounadar@centrale-casablanca.ma
</div>

<div class="footer">
  <span><b>VeriClaim</b> &middot; Team singularity &middot; HackShield Graduate Hackathon 2026</span>
  <span>Synthetic data &middot; research prototype</span>
</div>
