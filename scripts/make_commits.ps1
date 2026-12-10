# Creates the VeriClaim history as a series of small, logical commits, with the git identity
# of the person who runs it (git config user.name / user.email). Run from the repository root,
# on the team branch:  powershell -ExecutionPolicy Bypass -File scripts\make_commits.ps1 [-First 1] [-Last 99]
param([int]$First = 1, [int]$Last = 99)
$ErrorActionPreference = "Stop"
git rev-parse --is-inside-work-tree | Out-Null
if (-not (git config user.name) -or -not (git config user.email)) {
  Write-Host "Configure your own identity first: git config user.name / git config user.email"; exit 1 }
$bad = git ls-files --others --exclude-standard | Where-Object { $_ -match "(^|/)\.env$|\.sqlite3$|\.ckpt$|\.pt$|\.pem$" }
if ($bad) { $bad; Write-Host "Refusing: a secret, database or model file is not ignored (see above)."; exit 1 }
function Step($n, $msg, $body, $paths) {
  if ($n -lt $First -or $n -gt $Last) { return }
  foreach ($p in $paths) { if (Test-Path -LiteralPath $p) { git add -- $p } }
  git diff --cached --quiet
  if ($LASTEXITCODE -eq 0) { Write-Host "[$n] nothing new: $msg"; return }
  if ($body) { git commit -q -m $msg -m $body } else { git commit -q -m $msg }
  Write-Host "[$n] $(git log -1 --format=%h) $msg" }
Step 1 'chore: project skeleton, configuration and dependencies' 'Python package, central config (paths, thresholds, env overrides), JSON schemas of the
EvidenceStore and of the decision, requirements and pytest setup. No secret: .env is ignored,
only .env.example is versioned.' @('.gitignore', '.env.example', 'requirements.txt', 'pytest.ini', 'vericlaim/__init__.py', 'vericlaim/config.py', 'contracts', 'config', 'certs/.gitkeep', 'models/damage/.gitkeep', 'models/tabpfn/.gitkeep', 'scripts/generate_cert.py')
Step 2 'feat(store): EvidenceStore, the only channel between specialists and arbiter' 'Typed evidences with stable ids, thread-safe writes, JSON-schema validation.' @('vericlaim/evidence_store.py', 'tests/test_evidence_store.py')
Step 3 'feat(ingest): claim validation and text extraction' 'Required fields, attachment existence/size/type checks, missing pieces recorded as facts.' @('vericlaim/ingest.py', 'vericlaim/text_extract.py')
Step 4 'feat(documents): local repair-quote classifier' 'XLM-RoBERTa CompanyDocs (local weights) + automotive lexicon validator.' @('vericlaim/doc_classifier.py', 'tests/test_doc_classifier_unit.py', 'tests/test_doc_classifier_model.py')
Step 5 'feat(ocr): RapidOCR reader and constat amiable layout parser' 'OCR boxes + form geometry + pen-ink detection; optional local document AI backends.' @('vericlaim/ocr.py', 'vericlaim/constat_ocr.py', 'vericlaim/docai.py', 'vericlaim/extractors.py', 'vericlaim/parts.py', 'vericlaim/bareme.py', 'tests/test_docai.py', 'scripts/start_nuextract.ps1', 'scripts/start_nuextract.sh')
Step 6 'feat(vision): damage detection, car-part segmentation and plausibility rules' 'YOLO11m damage models merged by IoU, YOLO11n parts masks for location, AutoScan rules,
image quality checks, photo-based cost range.' @('vericlaim/vision.py', 'vericlaim/damage_rules.py', 'vericlaim/rfdetr_models.py', 'vericlaim/cost_estimate.py', 'tests/test_vision.py', 'scripts/download_models.py')
Step 7 'feat(agents): form, policy, document, image and audio specialists' 'Zero-shot domain routing and local Whisper transcription of the oral declaration.' @('vericlaim/agents.py', 'vericlaim/routing.py', 'vericlaim/audio.py')
Step 8 'feat(verification): cross-document verification engine' 'Constat vs quote vs contract vs photos vs registration, with a verification score.' @('vericlaim/verification.py', 'tests/test_verification.py')
Step 9 'feat(fraud): consistency findings, noisy-OR score and TabPFN second opinion' 'Hand-set, explainable weights; the learned model can only add one capped, cited signal.' @('vericlaim/consistency.py', 'vericlaim/fraud.py', 'vericlaim/fraud_ml.py', 'data/fraud-training', 'eval/build_fraud_training.py')
Step 10 'feat(arbiter): contract RAG, blind arbiter and citation check' 'BM25 + TF-IDF fused with RRF; ordered rules R0-R6; invalid citations regenerated once, then human.' @('vericlaim/contract_rag.py', 'vericlaim/arbiter.py', 'vericlaim/citations.py', 'vericlaim/letter.py', 'tests/test_arbiter_blind.py', 'tests/test_rag_fraud.py')
Step 11 'feat(pipeline): orchestrator, CLI and PDF decision report' 'Specialists in parallel, every stage timed and logged, PDF dossier per case.' @('vericlaim/pipeline.py', 'vericlaim/cli.py', 'vericlaim/report_pdf.py', 'vericlaim/perturb.py', 'tests/conftest.py', 'tests/test_pipeline_cases.py', 'tests/test_perturbations.py')
Step 12 'feat(db): SQLite case database and reused-photo detection' 'Every dossier keeps its pieces (BLOB + sha256), result, PDF and reviews; dHash finds reused photos.' @('vericlaim/storage.py', 'vericlaim/duplicates.py')
Step 13 'feat(web): FastAPI server and claim web interface' 'CAPTCHA, rate limit, strict CSP, reviewer queue, dossier browser and dashboard.' @('web', 'scripts/serve.py', 'tests/test_api.py', 'tests/test_v4_features.py')
Step 14 'test(eval): evaluation scripts, fixtures, holdout and test kit' 'Synthetic dossiers only; results of the evaluation runs.' @('eval/build_carte_grise.py', 'eval/build_docai_fixtures.py', 'eval/build_fixtures.py', 'eval/build_test_kit.py', 'eval/run_docai_eval.py', 'eval/run_eval.py', 'eval/run_test_kit.py', 'eval/vision_stats.py', 'eval/fixtures', 'eval/holdout', 'test_kit', 'results')
Step 15 'eval: fraud model comparison in Python and Orange Data Mining' 'Rules, TabPFN, hybrid vs 8 classic models (incl. an MLP); ROC/AUC, CV, learning curve, .ows workflow.' @('eval/model_comparison')
Step 16 'docs: README, run guide, architecture, decisions and final report' '' @('README.md', 'LANCER.md', 'ARCHITECTURE.md', 'docs', 'PUSH.md', 'scripts/make_commits.sh', 'scripts/make_commits.ps1')
Step 17 "chore: remaining project files" "" @(".")
git log --oneline | Select-Object -First 20
