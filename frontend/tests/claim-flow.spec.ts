import { createHash } from 'node:crypto'
import { readFile } from 'node:fs/promises'
import { expect, test, type Locator, type Page } from '@playwright/test'
import { strFromU8, unzipSync } from 'fflate'

const policyId = 'POL-SYN-AUTO-001'
const estimateName = 'repair-estimate.txt'
const pdfName = 'accident-declaration.pdf'
const photoName = 'damage-left-side.svg'

type ExportedClaim = {
  schema_version: string
  claim_uuid: string
  claim_id: string
  policy_id: string
  policy: { deductible_eur: number }
  submission_status: string
  incident: { date: string; description: string; estimated_amount_eur: number }
  missing_evidence: { repair_estimate: boolean; unresolved_references: { path: string }[] }
  attachments: { attachment_id: string; path: string; storage_path: string; storage_provider: string; filename: string; sha256: string; category: string; mime_type: string; file_size: number; original_reference: string | null }[]
}

function pdfFixture() {
  const drawing = 'BT /F1 12 Tf 24 100 Td (Synthetic accident declaration) Tj ET'
  const objects = [
    '<< /Type /Catalog /Pages 2 0 R >>',
    '<< /Type /Pages /Kids [3 0 R] /Count 1 >>',
    '<< /Type /Page /Parent 2 0 R /MediaBox [0 0 320 160] /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>',
    `<< /Length ${drawing.length} >>\nstream\n${drawing}\nendstream`,
    '<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>',
  ]
  let file = '%PDF-1.4\n'
  const positions = objects.map((object, index) => {
    const offset = file.length
    file += `${index + 1} 0 obj\n${object}\nendobj\n`
    return `${String(offset).padStart(10, '0')} 00000 n \n`
  })
  const start = file.length
  file += `xref\n0 ${objects.length + 1}\n0000000000 65535 f \n${positions.join('')}trailer\n<< /Size ${objects.length + 1} /Root 1 0 R >>\nstartxref\n${start}\n%%EOF\n`
  return Buffer.from(file)
}

function sample(name: string) { return readFile(new URL(`../public/samples/${name}`, import.meta.url)) }

async function downloaded(page: Page, trigger: Locator, name: string, savePath?: string) {
  const [download] = await Promise.all([page.waitForEvent('download'), trigger.click()])
  expect(download.suggestedFilename()).toBe(name)
  if (savePath) await download.saveAs(savePath)
  return readFile(await download.path())
}

function readExport(bytes: Buffer) { return JSON.parse(bytes.toString('utf8')) as ExportedClaim }

async function continueStep(page: Page, heading: string) {
  await page.getByRole('button', { name: 'Continue' }).click()
  await expect(page.getByRole('heading', { name: heading, exact: true })).toBeVisible()
}

async function attachmentPreview(page: Page, name: string) {
  await page.getByRole('button', { name: new RegExp(name.replaceAll('.', '\\.')) }).click()
  const preview = page.getByRole('region', { name: `Preview of ${name}` })
  await expect(preview).toBeVisible()
  return preview
}

test('manual claim persists three files and exports exact bytes and a Python-readable package', async ({ page }, testInfo) => {
  const claimId = 'CLM-E2E-001'
  const estimate = await sample(estimateName)
  const photo = await sample(photoName)
  const pdf = pdfFixture()
  const inputFiles = new Map([[estimateName, estimate], [pdfName, pdf], [photoName, photo]])

  await page.goto('/new')
  await expect(page.getByRole('heading', { name: 'New claim' })).toBeVisible()
  await page.getByLabel('Claim ID', { exact: true }).fill(claimId)
  await page.getByLabel('Incident date', { exact: true }).fill('2026-11-17')
  await page.getByLabel('Incident type', { exact: true }).selectOption('collision')
  await page.getByLabel('Incident location', { exact: true }).fill('Synthetic test lot')
  await page.getByLabel('Reported by', { exact: true }).selectOption('policyholder')
  await page.getByLabel('Estimated amount', { exact: true }).fill('1850')
  const description = 'Synthetic parking collision for the browser test.'
  await page.getByLabel('Incident description', { exact: true }).fill(description)
  await continueStep(page, 'Insurance policy')
  await page.getByLabel('Policy ID', { exact: true }).fill(policyId)
  await expect(page.getByText('Policy found', { exact: true })).toBeVisible()
  await continueStep(page, 'Supporting evidence')

  await page.getByLabel('Select supporting evidence files').setInputFiles([
    { name: estimateName, mimeType: 'text/plain', buffer: estimate },
    { name: pdfName, mimeType: 'application/pdf', buffer: pdf },
    { name: photoName, mimeType: 'image/svg+xml', buffer: photo },
  ])
  await page.getByRole('button', { name: 'Upload files (3)', exact: true }).click()
  await expect(page.getByText('Stored', { exact: true })).toHaveCount(3)
  await continueStep(page, 'Review and submit')
  await page.getByRole('button', { name: 'Submit claim', exact: true }).click()
  await expect(page.getByRole('heading', { name: claimId })).toBeVisible()
  await expect(page.getByText('Awaiting investigation', { exact: true })).toBeVisible()
  const detailUrl = page.url()
  expect(new URL(detailUrl).pathname).toMatch(/^\/claims\/[a-f\d-]+$/)

  await page.reload()
  await expect(page.getByRole('heading', { name: claimId })).toBeVisible()
  await page.getByRole('link', { name: 'All claims', exact: true }).last().click()
  await page.getByRole('link', { name: claimId, exact: true }).click()
  await expect(page).toHaveURL(detailUrl)
  const estimatePreview = await attachmentPreview(page, estimateName)
  await expect(estimatePreview.getByText(/1850 EUR/)).toBeVisible()
  const pdfPreview = await attachmentPreview(page, pdfName)
  const pageCanvas = pdfPreview.getByRole('img', { name: `PDF preview of ${pdfName}` })
  await expect(pageCanvas).toBeVisible()
  expect(await pageCanvas.evaluate((canvas: HTMLCanvasElement) => canvas.width)).toBeGreaterThan(300)
  const pdfBytes = await downloaded(page, pdfPreview.getByRole('link', { name: 'Download', exact: true }), pdfName)
  expect(pdfBytes.equals(pdf)).toBe(true)
  const photoPreview = await attachmentPreview(page, photoName)
  const photoImage = photoPreview.getByRole('img', { name: photoName })
  await expect(photoImage).toBeVisible()
  await expect.poll(() => photoImage.evaluate((image: HTMLImageElement) => image.naturalWidth)).toBeGreaterThan(0)

  await page.getByRole('button', { name: 'Developer view', exact: true }).click()
  await expect(page.getByLabel('Generated claim JSON')).toContainText(claimId)
  const json = readExport(await downloaded(page, page.getByRole('button', { name: 'Export JSON', exact: true }), `${claimId}.json`))
  expect(json).toMatchObject({
    schema_version: '1.0', claim_id: claimId, policy_id: policyId,
    policy: { deductible_eur: 300 }, submission_status: 'submitted',
    incident: { date: '2026-11-17', description, estimated_amount_eur: 1850 },
    missing_evidence: { repair_estimate: false, unresolved_references: [] },
  })
  expect(json.claim_uuid).toBe(new URL(detailUrl).pathname.split('/').at(-1))
  expect(json.attachments).toHaveLength(3)
  expect(json.attachments.map((file) => file.mime_type).sort()).toEqual(['application/pdf', 'image/svg+xml', 'text/plain'])
  const zipBytes = await downloaded(page, page.getByRole('button', { name: 'Download claim package', exact: true }), `${claimId}.zip`, testInfo.outputPath('claim-package.zip'))
  const bundle = unzipSync(zipBytes)
  const manifest = JSON.parse(strFromU8(bundle['claim.json'])) as ExportedClaim
  expect(manifest.claim_uuid).toBe(json.claim_uuid)
  expect(Object.keys(bundle)).toHaveLength(4)
  for (const file of manifest.attachments) {
    expect(file.path).toMatch(/^attachments\/[a-f\d-]+\.(pdf|svg|txt)$/)
    expect(file.sha256).toBe(createHash('sha256').update(bundle[file.path]).digest('hex'))
    expect(Buffer.from(bundle[file.path]).equals(inputFiles.get(file.filename)!)).toBe(true)
    expect(file.file_size).toBe(bundle[file.path].byteLength)
  }
})

test('official JSON import preserves attachment references, resumes a draft, and supports incomplete submission', async ({ page }) => {
  await page.goto('/new')
  const fixture = await readFile(new URL('../src/fixtures/claims.json', import.meta.url))
  await page.getByLabel('Import claim JSON file').setInputFiles({ name: 'claims.json', mimeType: 'application/json', buffer: fixture })
  await page.getByLabel('Choose a claim from claims.json').selectOption('1')
  await page.getByRole('button', { name: 'Use this claim' }).click()
  await expect(page.getByLabel('Claim ID', { exact: true })).toHaveValue('CLM-SYN-002')
  await expect(page.getByLabel('Incident description', { exact: true })).toHaveValue('Front impact at low speed.')
  await continueStep(page, 'Insurance policy')
  await expect(page.getByLabel('Policy ID', { exact: true })).toHaveValue('POL-SYN-AUTO-002')
  await continueStep(page, 'Supporting evidence')
  await expect(page.getByText('0/1 matched')).toBeVisible()
  await expect(page.getByText('Awaiting upload', { exact: true })).toBeVisible()
  await page.getByRole('button', { name: 'Save draft', exact: true }).click()
  await expect(page.getByText('Draft saved. You can resume it from your claims list.')).toBeVisible()
  await page.getByRole('navigation', { name: 'Main navigation' }).getByRole('link', { name: 'Drafts', exact: true }).click()
  await page.getByRole('link', { name: 'CLM-SYN-002', exact: true }).click()
  await expect(page.getByRole('heading', { name: 'Resume claim draft' })).toBeVisible()
  await page.reload()
  await expect(page.getByLabel('Claim ID', { exact: true })).toHaveValue('CLM-SYN-002')
  await continueStep(page, 'Insurance policy')
  await continueStep(page, 'Supporting evidence')
  await expect(page.getByText('0/1 matched')).toBeVisible()

  const selectedPhotoName = 'linked-damage.svg'
  await page.getByLabel('Select supporting evidence files').setInputFiles({
    name: selectedPhotoName, mimeType: 'image/svg+xml', buffer: await sample('damage-front-bumper.svg'),
  })
  await page.getByRole('combobox', { name: 'Match imported attachment', exact: true }).selectOption('../sample-claim/damage-front-bumper.svg')
  await page.getByRole('button', { name: 'Upload files (1)', exact: true }).click()
  await expect(page.getByText('1/1 matched')).toBeVisible()
  await expect(page.getByText(/Repair estimate missing/)).toBeVisible()
  await continueStep(page, 'Review and submit')
  await page.getByRole('button', { name: 'Submit claim', exact: true }).click()
  await expect(page.getByRole('heading', { name: 'CLM-SYN-002' })).toBeVisible()
  const result = readExport(await downloaded(page, page.getByRole('button', { name: 'Export JSON', exact: true }), 'CLM-SYN-002.json'))
  expect(result.submission_status).toBe('submitted')
  expect(result.missing_evidence.repair_estimate).toBe(true)
  expect(result.missing_evidence.unresolved_references).toEqual([])
  expect(result.attachments[0]).toMatchObject({ filename: selectedPhotoName, original_reference: '../sample-claim/damage-front-bumper.svg' })
})

test('mobile viewport exposes navigation and fits the intake form', async ({ page }, testInfo) => {
  await page.setViewportSize({ width: 390, height: 844 })
  await page.goto('/')
  const openNavigation = page.getByRole('button', { name: 'Open navigation' })
  await expect(openNavigation).toBeVisible()
  await openNavigation.click()
  await page.getByRole('navigation', { name: 'Main navigation' }).getByRole('link', { name: 'New claim' }).click()
  await expect(page.getByRole('heading', { name: 'New claim' })).toBeVisible()
  await expect(page.getByLabel('Incident description', { exact: true })).toBeVisible()
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(390)
  await page.screenshot({ path: testInfo.outputPath('intake-mobile.png'), fullPage: true })
})

test('organizer example citations open the evidence explorer and select their source', async ({ page }) => {
  await page.goto('/')
  await page.getByRole('link', { name: 'CLM-SYN-003', exact: true }).click()
  await expect(page.getByText('Organizer example', { exact: true })).toBeVisible()
  await page.locator('.findings-panel').getByRole('button', { name: 'ev-estimate-amount', exact: true }).first().click()
  await expect(page.locator('#evidence-detail')).toContainText('Repair estimate totals 1850 EUR')
  await expect(page.getByRole('region', { name: 'Preview of repair-estimate.txt' })).toContainText('1850 EUR')
  await page.getByRole('button', { name: 'Progress', exact: true }).click()
  await page.getByRole('button', { name: 'Preview demo timeline', exact: true }).click()
  await expect(page.getByText('Simulated processing events for this sample claim.')).toBeVisible()
})
