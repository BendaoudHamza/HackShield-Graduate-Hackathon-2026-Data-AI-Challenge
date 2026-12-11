import { useEffect, useState, type ReactNode } from 'react'
import { AlertCircle, ArrowLeft, Check, ChevronRight, CircleHelp, Clipboard, Clock3, CodeXml, Download, File, FileText, Image, Paperclip, ShieldCheck } from 'lucide-react'
import { Link, useParams } from 'react-router-dom'
import { strToU8, zip } from 'fflate'
import { attachmentCategories, buildClaimPackage, downloadClaimJSON, type Attachment, type Claim, type Policy } from './domain'
import { AttachmentPreview } from './Preview'
import { store, type PolicyContract } from './store'
import { evidenceJson, evidenceLocation, evidenceValue, loadEvidenceJob, loadEvidenceRun, openLocalEvidenceRun, type EvidenceJob, type EvidenceRun } from './evidenceRuns'
import { getInvestigation, stages, subscribeToInvestigation, type Investigation, type InvestigationResult } from './investigations'
import { Badge, money, shortDate, titleCase } from './Claims'
import { Button } from './components/ui/button'

function MiniHeading({ children }: { children: ReactNode }) { return <h2 className="panel-heading">{children}</h2> }

function DataRow({ label, children }: { label: string; children: ReactNode }) {
  return <div className="data-row"><dt>{label}</dt><dd>{children}</dd></div>
}

function download(blob: Blob, filename: string) {
  const url = URL.createObjectURL(blob)
  const anchor = document.createElement('a')
  anchor.href = url
  anchor.download = filename
  anchor.click()
  window.setTimeout(() => URL.revokeObjectURL(url), 1000)
}

function basename(value: string) { return value.replace(/[^a-zA-Z0-9_.-]/g, '_') }

async function buildBundle(claim: Claim, policy: Policy, contract: PolicyContract | null) {
  const payload = buildClaimPackage(claim, policy, contract?.metadata)
  const entries: Record<string, Uint8Array> = {}
  let contractEntry = payload.policy_contract
  if (contract && contractEntry) {
    const path = 'catalog/' + basename(contractEntry.filename).replace(/^\.+$/, 'contract')
    entries[path] = new Uint8Array(contract.bytes)
    contractEntry = { ...contractEntry, path }
  }
  const attachments = []
  for (const record of payload.attachments) {
    const attachment = claim.attachments.find((item) => item.id === record.attachment_id)
    if (!attachment) throw new Error('An attachment could not be located. Reload the claim and try again.')
    const path = `attachments/${basename(attachment.id)}.${basename(attachment.extension.replace(/^\./, ''))}`
    const blob = await store.getAttachmentPreview(attachment)
    entries[path] = new Uint8Array(await blob.arrayBuffer())
    attachments.push({ ...record, path })
  }
  entries['claim.json'] = strToU8(JSON.stringify({ ...payload, policy_contract: contractEntry, attachments }, null, 2))
  const bytes = await new Promise<Uint8Array>((resolve, reject) => zip(entries, { level: 0 }, (error, zipped) => error ? reject(error) : resolve(zipped)))
  return new Blob([new Uint8Array(bytes)], { type: 'application/zip' })
}

async function downloadBundle(claim: Claim, policy: Policy, contract: PolicyContract | null) {
  download(await buildBundle(claim, policy, contract), `${basename(claim.claimId)}.zip`)

}

function Progress({ claim, investigation }: { claim: Claim; investigation: Investigation | null }) {
  const [preview, setPreview] = useState(false)
  const intakeSteps = claim.status === 'submitted' ? stages.slice(0, 3).map(([id]) => ({ id, status: 'completed' as const, completed_at: claim.declaredAt, message: undefined, duration_ms: undefined, started_at: undefined, output_reference: undefined })) : []
  const isSimulation = Boolean(investigation?.fixture && preview)
  return <section className="card panel progress-panel">
    <div className="panel-header"><MiniHeading>Investigation progress</MiniHeading>{investigation?.fixture && <Button variant="secondary" aria-pressed={preview} onClick={() => setPreview(!preview)}>{preview ? 'Hide demo timeline' : 'Preview demo timeline'}</Button>}</div>
    <p className="subtle">{isSimulation ? 'Simulated processing events for this sample claim.' : investigation?.fixture ? 'The result for this sample comes from the organizer’s expected outcomes. Processing events were not recorded.' : investigation ? 'Updates appear as the investigation service completes each stage.' : claim.status === 'submitted' ? 'Claim stored successfully. Waiting for the investigation service.' : 'Save and submit the claim to complete intake.'}</p>
    <ol className="timeline">{stages.map(([id, label], index) => {
      const step = investigation?.steps.find((item) => item.id === id) ?? intakeSteps.find((item) => item.id === id)
      const status = isSimulation ? (index < 4 ? 'completed' : index === 4 ? 'processing' : index === 5 ? 'queued' : 'pending') : step?.status ?? 'pending'
      const tone = status === 'completed' ? 'green' : status === 'failed' ? 'red' : status === 'processing' ? 'blue' : status === 'requires_review' ? 'amber' : 'neutral'
      return <li key={id}><span className={`timeline-marker ${tone}`}>{status === 'completed' ? <Check size={14} /> : <Clock3 size={13} />}</span><div><strong>{label}</strong>{step?.message && <p>{step.message}</p>}{(step?.completed_at || step?.started_at || step?.duration_ms != null) && <p>{shortDate(step.completed_at ?? step.started_at)}{step.duration_ms != null ? ` · ${step.duration_ms} ms` : ''}</p>}{step?.output_reference && <p>Output: {step.output_reference}</p>}</div><Badge tone={tone}>{titleCase(status)}</Badge></li>
    })}</ol>
  </section>
}

function AnnotatedImage({ attachment, annotations }: {
  attachment: Attachment
  annotations: { label: string; box?: [number, number, number, number] }[]
}) {
  const [url, setUrl] = useState('')
  const [error, setError] = useState('')
  useEffect(() => {
    let active = true
    let objectUrl = ''
    void store.getAttachmentPreview(attachment).then((blob) => {
      if (!active) return
      objectUrl = URL.createObjectURL(blob)
      setUrl(objectUrl)
    }).catch((cause: Error) => { if (active) setError(cause.message) })
    return () => { active = false; if (objectUrl) URL.revokeObjectURL(objectUrl) }
  }, [attachment])
  if (error) return <p className="notice error" role="alert">{error}</p>
  if (!url) return <p className="subtle" role="status">Loading image…</p>
  return <figure className="annotated-figure"><div><img alt={attachment.filename} src={url} />{annotations.map((finding, index) => finding.box && <span className="damage-box" key={`${finding.label}-${index}`} style={{ left: `${finding.box[0] * 100}%`, top: `${finding.box[1] * 100}%`, width: `${finding.box[2] * 100}%`, height: `${finding.box[3] * 100}%` }}><span>{finding.label}</span></span>)}</div><figcaption><a href={url} download={attachment.filename} className="button secondary"><Download size={15} /> Download original</a></figcaption></figure>
}

function Findings({ result, fixture, claim, onCite }: { result: InvestigationResult | undefined; fixture?: boolean; claim: Claim; onCite: (id: string) => void }) {
  const citation = (id: string) => {
    const linkable = result?.evidence_store?.evidences.some((item) => item.evidence_id === id)
    return linkable ? <button className="citation" type="button" onClick={() => onCite(id)} key={id}>{id}<ChevronRight size={12} /></button> : <span className="citation" key={id}>{id}</span>
  }
  if (!result) return <section className="card panel findings-panel"><MiniHeading>Investigation findings</MiniHeading><div className="mini-empty"><span className="empty-icon"><Clock3 size={22} /></span><strong>{claim.status === 'submitted' ? 'Awaiting investigation' : 'Awaiting submission'}</strong><p>{claim.status === 'submitted' ? 'The claim and documents are saved. Findings will appear here when the service returns results.' : 'Submit the draft when the claim is ready.'}</p></div></section>
  return <section className="card panel findings-panel">
    <MiniHeading>Investigation findings</MiniHeading>
    {fixture && <p className="small-label demo-result">Organizer example</p>}
    <div className="decision-callout"><ShieldCheck size={19} /><div><small>Coverage recommendation</small><strong>{titleCase(result.coverage_decision)}</strong></div></div>
    <dl className="details-list"><DataRow label="Route">{titleCase(result.route)}</DataRow><DataRow label="Fraud risk">{titleCase(result.fraud_risk)}</DataRow>{result.fraud_score != null && <DataRow label="Risk score">{result.fraud_score.toFixed(2)}</DataRow>}<DataRow label="Claimed estimate">{money(claim.estimatedAmount, claim.currency)}</DataRow>{result.deductible_eur != null && <DataRow label="Deductible">{money(result.deductible_eur)}</DataRow>}{result.eligible_amount_eur != null && <DataRow label="Eligible amount">{money(result.eligible_amount_eur)}</DataRow>}{result.processing_ms != null && <DataRow label="Processing time">{result.processing_ms} ms</DataRow>}</dl>
    {result.explanations?.map((item) => <p key={item} className="finding-text">{item}</p>)}
    {result.citations.length > 0 && <div className="result-section"><h3>Evidence citations</h3><div className="citations">{result.citations.map(citation)}</div></div>}
    {result.clauses?.length ? <div className="result-section"><h3>Policy clauses</h3>{result.clauses.map((clause) => <div className="signal" key={clause.id}><strong>{clause.id}</strong>{clause.excerpt && <p>{clause.excerpt}</p>}{clause.evidence_id && citation(clause.evidence_id)}</div>)}</div> : null}
    {result.fraud_signals?.length ? <div className="result-section"><h3>Fraud indicators</h3>{result.fraud_signals.map((item, index) => <div className="signal" key={index}><strong>{item.label}</strong><div className="citations">{item.evidence_ids.map(citation)}</div></div>)}</div> : null}
    {result.recommended_actions?.length ? <div className="result-section"><h3>Recommended actions</h3><ul>{result.recommended_actions.map((action) => <li key={action}>{action}</li>)}</ul></div> : null}
    {result.report_text && <details className="result-section"><summary>Investigation report</summary><p className="pre-line">{result.report_text}</p></details>}
    {result.decision_letter && <details className="result-section"><summary>Decision letter</summary><p className="pre-line">{result.decision_letter}</p></details>}
  </section>
}

const localRuns = new Map<string, Promise<EvidenceRun>>()

function analyzeLocally(claim: Claim): Promise<EvidenceRun> {
  const existing = localRuns.get(claim.id)
  if (existing) return existing

  const pending = (async () => {
    const policy = await store.getPolicy(claim.policyId)
    if (!policy) throw new Error('Policy unavailable')

    const contract = await store.getPolicyContract(policy.contractRef)
    const bundle = await buildBundle(claim, policy, contract)

    const response = await fetch('/api/local-investigation', {
      method: 'POST',
      headers: {
        'Content-Type': 'application/zip',
        'X-VeriClaim-Local': '1',
      },
      body: bundle,
    })

    if (!response.ok) {
      throw new Error(await response.text())
    }

    const report = new window.File(
      [await response.blob()],
      'run.json',
      { type: 'application/json' },
    )

    return openLocalEvidenceRun(report, claim)
  })()

  localRuns.set(claim.id, pending)
  void pending.finally(() => localRuns.delete(claim.id)).catch(() => {})
  return pending
}

export function ClaimDetails() {
  const { id = '' } = useParams()
  const [claim, setClaim] = useState<Claim | null>(null)
  const [policy, setPolicy] = useState<Policy | null>(null)
  const [contract, setContract] = useState<PolicyContract | null>(null)
  const [policyLoading, setPolicyLoading] = useState(true)
  const [policyError, setPolicyError] = useState('')
  const [investigation, setInvestigation] = useState<Investigation | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [auxError, setAuxError] = useState('')
  const [retry, setRetry] = useState(0)
  const [tab, setTab] = useState<'files' | 'progress' | 'developer'>('files')
  const [fileId, setFileId] = useState('')
  const [evidenceId, setEvidenceId] = useState('')
  const [evidenceRun, setEvidenceRun] = useState<EvidenceRun | null>(null)
  const [evidenceJob, setEvidenceJob] = useState<EvidenceJob | null>(null)
  const [evidenceError, setEvidenceError] = useState('')
  const [localAnalyzing, setLocalAnalyzing] = useState(false)
  const [exporting, setExporting] = useState(false)
  const [actionMessage, setActionMessage] = useState('')
  const [actionError, setActionError] = useState('')

  useEffect(() => {
    let active = true
    setLoading(true)
    setError('')
    setAuxError('')
    setPolicy(null)
    setContract(null)
    setPolicyError('')
    setPolicyLoading(true)
    setInvestigation(null)
    setEvidenceRun(null)
    setEvidenceJob(null)
    setEvidenceError('')
    setEvidenceId('')
    void store.getClaim(id).then((record) => {
      if (!active) return
      setClaim(record)
      setLoading(false)
      if (!record) return
      void store.getPolicy(record.policyId).then(async (selectedPolicy) => {
        if (!active) return
        setPolicy(selectedPolicy)
        const selectedContract = await store.getPolicyContract(selectedPolicy?.contractRef ?? null)
        if (active) setContract(selectedContract)
      }).catch(() => { if (active) setPolicyError('Some policy or catalog contract details are unavailable.') })
        .finally(() => { if (active) setPolicyLoading(false) })
      if (store.isDemo) void loadEvidenceRun(record).then(async (run) => {
        if (!active) return
        if (run) {
          setEvidenceRun(run)
          if (
            run.investigation?.result &&
            (run.fraud as { score_type?: string } | undefined)?.score_type === 'nova-risk-v2'
          ) return
        }
        if (record.status !== 'submitted' || record.fixture) return

        setLocalAnalyzing(true)

        try {
          const result = await analyzeLocally(record)
          if (active) setEvidenceRun(result)
        } finally {
          if (active) setLocalAnalyzing(false)
        }
      }).catch((error: unknown) => {
        if (active) setEvidenceError(error instanceof Error ? error.message : 'Local analysis failed.')
      })
      void getInvestigation(record).then((result) => {
        if (active) setInvestigation(result)
      }).catch(() => { if (active) setAuxError('Investigation details are temporarily unavailable.') })
    }).catch((cause: Error) => { if (active) { setLoading(false); setError(cause.message) } })
    return () => { active = false }
  }, [id, retry])

  useEffect(() => {
    if (!claim) return
    let active = true
    const stop = subscribeToInvestigation(claim.id, () => { void getInvestigation(claim).then((item) => { if (active) setInvestigation(item) }).catch(() => { if (active) setAuxError('A new investigation update could not be read.') }) })
    return () => { active = false; stop() }
  }, [claim])

  useEffect(() => {
    if (store.isDemo || claim?.status !== 'submitted') return
    let active = true
    let timer: number | undefined
    const refresh = async () => {
      try {
        const job = await loadEvidenceJob(claim)
        if (!active) return
        setEvidenceJob(job)
        if (!job || job.status === 'completed') {
          const report = await loadEvidenceRun(claim)
          if (active) setEvidenceRun(report)
        }
        if (!active) return
        setEvidenceError('')
        if (job?.status === 'queued' || job?.status === 'processing') timer = window.setTimeout(() => void refresh(), 2000)
      } catch {
        if (active) {
          setEvidenceError('Could not refresh the evidence. Retrying…')
          timer = window.setTimeout(() => void refresh(), 4000)
        }
      }
    }
    void refresh()
    return () => { active = false; window.clearTimeout(timer) }
  }, [claim])

  if (loading) return <div className="card empty-state" role="status">Loading claim…</div>
  if (error || !claim) return <div className="card empty-state"><span className="empty-icon"><CircleHelp size={22} /></span><h1>{error ? 'Claim unavailable' : 'Claim not found'}</h1><p role={error ? 'alert' : undefined}>{error || 'This claim is unavailable in your workspace.'}</p><div className="actions"><Button variant="secondary" asChild><Link to="/claims">Back to claims</Link></Button>{error && <Button onClick={() => setRetry(retry + 1)}>Retry</Button>}</div></div>

  const activeClaim = claim
  const currentFile = claim.attachments.find((file) => file.id === fileId) ?? claim.attachments[0]
  const report = evidenceRun?.claim_uuid === claim.id ? evidenceRun : null
  const result = report?.investigation?.result ?? investigation?.result ?? undefined
  const extractionInProgress = evidenceJob?.status === 'queued' || evidenceJob?.status === 'processing'
  const supported = report ? report.evidence.map((item) => ({
    evidence_id: item.evidence_id, claim: item.summary, source_type: item.source_type,
    source_ref: item.source_ref, attachment_id: item.attachment_id ?? undefined,
    location: evidenceLocation(item.location), method: item.method,
    confidence: item.confidence ?? undefined, validation_status: undefined,
    related_ids: report.evidence_links.filter((link) => link.finding_evidence_id === item.evidence_id)
      .map((link) => link.supporting_evidence_id),
  })) : result?.evidence_store?.evidences ?? []
  const groups = new Map<string, { heading: string; filename: string; items: typeof supported }>([
    ['claim', { heading: 'Web form', filename: '', items: [] }],
  ])
  for (const file of claim.attachments) {
    groups.set(file.id, { heading: attachmentCategories[file.category], filename: file.filename, items: [] })
  }
  groups.set('catalog', { heading: 'Policy catalog', filename: '', items: [] })
  groups.set('other', { heading: 'Other sources', filename: '', items: [] })
  for (const item of supported) {
    const group = (item.attachment_id && groups.get(item.attachment_id)) ||
      groups.get(item.source_type === 'contract' || item.method === 'catalog_lookup' ? 'catalog'
        : ['claim', 'form'].includes(item.source_type) ? 'claim' : 'other')
    group?.items.push(item)
  }
  const documentRoutes = report && report.run_id !== evidenceJob?.run_id
    ? claim.attachments.flatMap((file) => {
      const readers = [...new Set(report.evidence.filter((item) => item.attachment_id === file.id).map((item) => item.method))]
      const hasIssue = report.issues.some((issue) => issue.attachment_id === file.id)
      if (!readers.length && !hasIssue) return []
      return [{ attachment_id: file.id, readers, status: readers.length ? hasIssue ? 'partial' : 'extracted' : 'needs_review' }]
    })
    : evidenceJob?.document_routes ?? []
  const reportRecord = report?.evidence.find((item) => item.evidence_id === evidenceId)
  const selectedEvidence = supported.find((item) => item.evidence_id === evidenceId)
  const document = result?.documents?.find((item) => item.attachment_id === currentFile?.id)
  const damage = (result?.damage ?? []).filter((item) => item.attachment_id === currentFile?.id)
  const selectedBox = reportRecord?.location.bbox
  const annotations = reportRecord && reportRecord.attachment_id === currentFile?.id &&
    Array.isArray(selectedBox) && selectedBox.length === 4 && selectedBox.every((value) => typeof value === 'number')
    ? [{ label: titleCase(reportRecord.field), box: selectedBox as [number, number, number, number] }]
    : damage
  let generatedJson = ''
  let packageError = ''
  if (tab === 'developer' && !policyLoading) {
    try { generatedJson = JSON.stringify(buildClaimPackage(claim, policy, contract?.metadata), null, 2) }
    catch { packageError = 'This draft needs valid claim details before a package can be generated.' }
  }
  function cite(evidence: string) {
    setTab('files')
    setEvidenceId(evidence)
    const finding = supported.find((item) => item.evidence_id === evidence)
    if (finding?.attachment_id) setFileId(finding.attachment_id)
    window.setTimeout(() => documentElementFocus('evidence-detail'), 0)
  }

  async function copyJson() {
    setActionError('')
    setActionMessage('')
    try { await navigator.clipboard.writeText(generatedJson); setActionMessage('Claim JSON copied.') }
    catch { setActionError('Copy failed. Use Export JSON to download the package data.') }
  }

  function exportJson() {
    setActionError('')
    try { downloadClaimJSON(activeClaim, policy, contract?.metadata) }
    catch (cause) { setActionError(cause instanceof Error ? cause.message : 'Export failed.') }
  }

  async function exportBundle() {
    setExporting(true)
    setActionError('')
    try {
      const selectedPolicy = policy ?? await store.getPolicy(activeClaim.policyId)
      if (!selectedPolicy) throw new Error('The catalog policy could not be included in the package.')
      const selectedContract = contract ?? await store.getPolicyContract(selectedPolicy.contractRef)
      setPolicy(selectedPolicy)
      setContract(selectedContract)
      setPolicyError('')
      await downloadBundle(activeClaim, selectedPolicy, selectedContract)
    }
    catch (cause) { setActionError(cause instanceof Error ? cause.message : 'An attachment could not be included.') }
    finally { setExporting(false) }
  }

  return <>
    <Link className="back-link" to="/claims"><ArrowLeft size={15} /> All claims</Link>
    <div className="page-heading detail-heading"><div><div className="heading-with-badge"><h1>{claim.claimId}</h1><Badge tone={claim.status === 'submitted' ? 'blue' : 'neutral'}>{titleCase(claim.status)}</Badge>{claim.fixture && <Badge>Sample claim</Badge>}</div><p>{titleCase(claim.incidentType)} · {shortDate(claim.incidentDate)} · {claim.policyId || 'Policy pending'}</p></div><div className="actions">{claim.status === 'draft' ? <Button asChild><Link to={`/claims/${claim.id}/edit`}>Resume draft</Link></Button> : <><Button variant="secondary" onClick={exportJson} disabled={policyLoading}><Download size={16} />Export JSON</Button><Button onClick={() => void exportBundle()} disabled={policyLoading || exporting}><Paperclip size={16} />{exporting ? 'Preparing ZIP…' : 'Download claim package'}</Button></>}</div></div>
    {policyError && <div className="notice warning" role="alert">{policyError}</div>}{auxError && <div className="notice warning" role="alert">{auxError}</div>}{actionError && <div className="notice error" role="alert">{actionError}</div>}{actionMessage && <div className="notice" role="status">{actionMessage}</div>}
    <nav className="page-tabs" aria-label="Claim workspace"><button type="button" aria-pressed={tab === 'files'} onClick={() => setTab('files')}><FileText size={16} />Workspace</button><button type="button" aria-pressed={tab === 'progress'} onClick={() => setTab('progress')}><Clock3 size={16} />Progress</button><button type="button" aria-pressed={tab === 'developer'} onClick={() => setTab('developer')}><CodeXml size={16} />Developer view</button></nav>
    {tab === 'progress' && <Progress claim={claim} investigation={report?.investigation ?? investigation} />}
    {tab === 'developer' && <section className="card panel developer-panel"><div className="panel-header"><div><MiniHeading>Claim package JSON</MiniHeading><p className="subtle">Storage references, file formats, validation warnings, and missing evidence.</p></div><div className="actions"><Button variant="secondary" disabled={policyLoading || Boolean(packageError)} onClick={() => void copyJson()}><Clipboard size={15} />Copy JSON</Button><Button disabled={policyLoading || Boolean(packageError)} onClick={exportJson}><Download size={16} />Download JSON</Button></div></div>{policyLoading ? <p className="subtle" role="status">Loading policy catalog…</p> : packageError ? <p className="notice warning" role="alert">{packageError}</p> : <pre aria-label="Generated claim JSON">{generatedJson}</pre>}{claim.originalPayload != null && <details className="result-section"><summary>Original imported JSON</summary><pre aria-label="Original imported JSON">{JSON.stringify(claim.originalPayload, null, 2)}</pre></details>}</section>}
    {tab === 'files' && <div className="investigation-grid">
      <div className="investigation-left">
        <section className="card panel"><MiniHeading>Claim information</MiniHeading><dl className="details-list"><DataRow label="Incident date">{shortDate(claim.incidentDate)}</DataRow><DataRow label="Location">{claim.incidentLocation || '—'}</DataRow><DataRow label="Estimate">{money(claim.estimatedAmount, claim.currency)}</DataRow><DataRow label="Reported by">{titleCase(claim.reportedBy)}</DataRow></dl><p className="incident-description">{claim.incidentDescription || 'Description pending.'}</p></section>
        <section className="card panel"><MiniHeading>Policy details</MiniHeading>{policy ? <dl className="details-list"><DataRow label="Policy ID">{policy.policyId}</DataRow><DataRow label="Coverage">{policy.coverage.map(titleCase).join(', ')}</DataRow><DataRow label="Effective">{shortDate(policy.effectiveFrom)}</DataRow><DataRow label="Expires">{shortDate(policy.effectiveTo)}</DataRow><DataRow label="Deductible">{money(policy.deductibleEur)}</DataRow><DataRow label="Contract">{policy.contractRef || '—'}</DataRow></dl> : <p className="subtle">Policy details are unavailable.</p>}</section>
        <section className="card panel"><MiniHeading>Supporting attachments</MiniHeading>{claim.attachments.length ? <div className="attachment-nav">{claim.attachments.map((file) => <button key={file.id} type="button" aria-pressed={currentFile?.id === file.id} onClick={() => { setFileId(file.id); setEvidenceId('') }}>{file.mime.startsWith('image/') ? <Image size={16} /> : <File size={16} />}<span>{file.filename}<small>{titleCase(file.category)}</small></span><ChevronRight size={14} /></button>)}</div> : <p className="subtle">No attachments were recorded.</p>}{claim.warnings.length > 0 && <div className="warning-stack">{claim.warnings.map((warning) => <p className="notice warning" key={warning}><AlertCircle size={15} />{warning}</p>)}</div>}</section>
      </div>
      <div className="investigation-center">
        <section className="card panel document-panel"><MiniHeading>{currentFile?.mime.startsWith('image/') ? 'Vehicle and image viewer' : 'Document viewer'}</MiniHeading>
        {currentFile ? <><div className="file-metadata"><strong>{currentFile.filename}</strong><span>{currentFile.mime} · {new Intl.NumberFormat('en').format(currentFile.size)} B</span></div>{annotations.some((item) => item.box) && /^image\/(jpeg|png|webp)$/.test(currentFile.mime) ? <AnnotatedImage key={currentFile.id} attachment={currentFile} annotations={annotations} /> : <AttachmentPreview key={currentFile.id} filename={currentFile.filename} format={currentFile.mime} previewKey={currentFile.id} load={() => store.getAttachmentPreview(currentFile)} />}</> : <div className="mini-empty"><span className="empty-icon"><FileText size={23} /></span><strong>No document selected</strong><p>Files added during intake can be viewed here.</p></div>}
        {document && <div className="result-section"><h3>Extracted information</h3>{document.confidence != null && <p className="subtle">Reading confidence {Math.round(document.confidence * 100)}%</p>}{document.fields && <dl className="details-list">{Object.entries(document.fields).map(([name, value]) => <DataRow key={name} label={titleCase(name)}>{value == null ? '—' : String(value)}</DataRow>)}</dl>}{document.text && <pre className="extracted-text">{document.text}</pre>}</div>}
        {damage.length > 0 && <div className="result-section"><h3>Damage findings</h3>{damage.map((item, index) => <p className="finding-text" key={index}>{[item.label, item.part, item.model, item.version].filter(Boolean).join(' · ')}{item.confidence != null && ` · ${Math.round(item.confidence * 100)}% confidence`}</p>)}</div>}</section>
        <section className="card panel" tabIndex={-1} id="evidence-detail">
          <div className="panel-header"><MiniHeading>Evidence explorer</MiniHeading>
            {store.isDemo && claim.status === 'submitted' && <label className="button secondary">
              Open evidence report
              <input aria-label="Open evidence report" className="sr-only" type="file" accept=".json,application/json" onChange={(event) => {
                const file = event.currentTarget.files?.[0]
                event.currentTarget.value = ''
                if (!file) return
                setEvidenceError('')
                void openLocalEvidenceRun(file, claim).then((run) => {
                  setEvidenceRun(run)
                  setEvidenceId('')
                }).catch((cause: unknown) => setEvidenceError(cause instanceof Error ? cause.message : 'Could not open the evidence report.'))
              }} />
            </label>}
          </div>
          {localAnalyzing && <p role="status" className="notice">AI investigation running: OCR and vehicle analysis...</p>}
          {evidenceError && <p role="alert" className="notice warning">{evidenceError}</p>}
          {evidenceJob && <p className="subtle" role="status">
            {{
              queued: 'Waiting for the OCR worker. Extracted fields will appear here.',
              processing: 'Reading your documents. Extracted fields will appear here when they are saved.',
              completed: 'Evidence saved',
              failed: 'Document extraction failed.',
            }[evidenceJob.status]}
            {evidenceJob.last_error && ' · ' + evidenceJob.last_error}
          </p>}
          {supported.length ? <>
            {[...groups].filter(([, group]) => group.items.length).map(([key, group]) => (
              <section key={key} className="result-section" aria-label={group.heading}>
                <h3>{group.heading}</h3>
                {group.filename && <p className="subtle">{group.filename}</p>}
                <div className="citations">{group.items.map((item) => (
                  <button key={item.evidence_id} type="button" aria-pressed={evidenceId === item.evidence_id} className="citation" onClick={() => cite(item.evidence_id)}>
                    {report ? item.claim : item.evidence_id}
                  </button>
                ))}</div>
              </section>
            ))}
            {selectedEvidence && <dl className="details-list">
              <DataRow label={reportRecord?.kind === 'observation' ? 'Observation' : 'Finding'}>{selectedEvidence.claim}</DataRow>
              {reportRecord && <><DataRow label="Field">{titleCase(reportRecord.field)}</DataRow><DataRow label="Value">{evidenceValue(reportRecord.value)}</DataRow></>}
              <DataRow label="Source">{selectedEvidence.source_ref || titleCase(selectedEvidence.source_type)}</DataRow>
              <DataRow label="Location">{selectedEvidence.location || '—'}</DataRow>
              <DataRow label="Method">{selectedEvidence.method || '—'}</DataRow>
              {reportRecord?.original_text && <DataRow label="Source text">{reportRecord.original_text}</DataRow>}
              {selectedEvidence.validation_status && <DataRow label="Validation">{selectedEvidence.validation_status}</DataRow>}
              {selectedEvidence.confidence != null && <DataRow label="Confidence">{Math.round(selectedEvidence.confidence * 100)}%</DataRow>}
              {selectedEvidence.related_ids?.length ? <DataRow label="Supporting evidence"><span className="citations">
                {selectedEvidence.related_ids.map((reference) => (
                  <button key={reference} type="button" className="citation" onClick={() => cite(reference)}>
                    {supported.find((item) => item.evidence_id === reference)?.claim ?? reference}
                  </button>
                ))}
              </span></DataRow> : null}
            </dl>}
          </> : !extractionInProgress && <p className="subtle">No evidence extracted yet.</p>}
          {report && <details className="result-section">
            <summary>EvidenceStore JSON</summary>
            <pre aria-label="EvidenceStore JSON">{JSON.stringify(evidenceJson(report, claim), null, 2)}</pre>
          </details>}
          {documentRoutes.length > 0 && <details className="result-section">
            <summary>Document readers</summary>
            <ul>{documentRoutes.map((route) => (
              <li key={route.attachment_id}>
                {claim.attachments.find((file) => file.id === route.attachment_id)?.filename ?? route.attachment_id}
                {' · '}{titleCase(route.status)}
                {route.readers.length > 0 && ' · ' + route.readers.map(titleCase).join(', ')}
              </li>
            ))}</ul>
          </details>}
          {report?.issues.map((issue, index) => <p key={index} className="subtle">{titleCase(issue.code)}{issue.detail && ' · ' + issue.detail}</p>)}
        </section>
        {result?.comparisons?.length ? <section className="card panel"><MiniHeading>Consistency checks</MiniHeading>{result.comparisons.map((item) => <article className="signal" key={item.label}><strong>{item.label} · {item.status}</strong><p>Declared: {item.declaration} · Evidence: {item.finding}</p><div className="citations">{item.evidence_ids.map((evidence) => <button type="button" className="citation" key={evidence} onClick={() => cite(evidence)}>{evidence}</button>)}</div></article>)}</section> : null}
      </div>
      <div className="investigation-right"><Findings result={result} fixture={investigation?.fixture} claim={claim} onCite={cite} /></div>
    </div>}
  </>
}

function documentElementFocus(id: string) { window.document.getElementById(id)?.focus() }
