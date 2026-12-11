import { expect, test, type Page } from "@playwright/test";
import { fixtures, mockApi } from "./mock-api";

const DATA = "../data/sample-claim";

/** Fails the test on any uncaught page error (React crash, hydration error...). */
function trackPageErrors(page: Page) {
  const errors: string[] = [];
  page.on("pageerror", (e) => errors.push(e.message));
  return errors;
}

async function expectNoHorizontalScroll(page: Page) {
  const overflow = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
  expect(overflow, "la page ne doit pas défiler horizontalement").toBeLessThanOrEqual(1);
}

test.describe("pages principales (API en ligne)", () => {
  test("vue d'ensemble : chargement, navigation et absence de débordement", async ({ page }) => {
    const errors = trackPageErrors(page);
    await mockApi(page);
    await page.goto("/");
    await expect(page.locator("h1")).toBeVisible();
    await expect(page.getByText("API de décision non démarrée")).toHaveCount(0);
    await expect(page.getByText("Serveur injoignable")).toHaveCount(0);
    await expectNoHorizontalScroll(page);
    expect(errors).toEqual([]);
  });

  test("liste des dossiers : les 4 dossiers officiels et leur état", async ({ page }) => {
    await mockApi(page);
    await page.goto("/claims");
    await expect(page.getByRole("heading", { name: "Tous les dossiers" })).toBeVisible();
    const table = page.getByRole("table", { name: "Dossiers de sinistre" });
    for (const c of fixtures.claims) await expect(table.getByRole("link", { name: c.claim_id })).toBeVisible();
    await expect(table.getByRole("row").filter({ hasText: "CLM-SYN-003" })).toContainText("Revue fraude");
    await expect(table.getByRole("row").filter({ hasText: "CLM-SYN-002" })).toContainText("Revue humaine");
    await expectNoHorizontalScroll(page);
  });

  test("dossier couvert (CLM-SYN-001) : décision, preuves citées et lettre", async ({ page }) => {
    const errors = trackPageErrors(page);
    await mockApi(page);
    await page.goto("/claims");
    await page.getByRole("link", { name: "CLM-SYN-001" }).click();
    await expect(page).toHaveURL(/\/claims\/CLM-SYN-001$/);
    await expect(page.getByRole("heading", { name: "Dossier CLM-SYN-001" })).toBeVisible();
    await expect(page.getByText("Couvert", { exact: true }).first()).toBeVisible();
    // every citation of the decision is displayed and exists in the EvidenceStore
    const stored = new Set(fixtures.claim["CLM-SYN-001"].evidence.evidences.map((e) => e.evidence_id));
    for (const id of ["ev-form-incident-date", "ev-pdf-estimate-amount"]) {
      expect(stored.has(id)).toBe(true);
      await expect(page.getByText(id, { exact: true }).first()).toBeVisible();
    }
    await expect(page.getByText("Projet de lettre")).toBeVisible();
    await expectNoHorizontalScroll(page);
    expect(errors).toEqual([]);
  });

  test("dossier en revue fraude (CLM-SYN-003) : jamais présenté comme une fraude confirmée", async ({ page }) => {
    await mockApi(page);
    await page.goto("/claims/CLM-SYN-003");
    await expect(page.getByRole("heading", { name: "Dossier CLM-SYN-003" })).toBeVisible();
    await expect(page.getByText("Revue fraude").first()).toBeVisible();
    await expect(page.locator("main")).not.toContainText(/fraude (confirmée|avérée|prouvée)/i);
  });

  test("dossier inconnu : message 404 explicite, sans données inventées", async ({ page }) => {
    await mockApi(page);
    await page.goto("/claims/CLM-INCONNU-999");
    await expect(page.getByText("Introuvable").first()).toBeVisible();
  });
});

test.describe("déclaration d'un sinistre", () => {
  test("validation : champs obligatoires signalés, rien n'est envoyé", async ({ page }) => {
    const calls = await mockApi(page);
    await page.goto("/claims/new");
    await page.getByRole("button", { name: "Envoyer le dossier" }).click();
    await expect(page.getByText("Indiquez le numéro de police.")).toBeVisible();
    await expect(page.getByText("Indiquez la date du sinistre.")).toBeVisible();
    expect(calls.filter((c) => c.method === "POST")).toEqual([]);
  });

  test("pièce refusée par le serveur : l'envoi est bloqué", async ({ page }) => {
    const calls = await mockApi(page);
    await page.goto("/claims/new");
    await page.getByLabel("Numéro de police").fill("POL-SYN-AUTO-001");
    await page.getByLabel("Date du sinistre").fill("2026-11-17");
    await page.getByLabel("Que s'est-il passé ?").fill("Lateral impact while parking.");
    await page.locator('input[type="file"]').setInputFiles(`${DATA}/damage-left-side.svg`);
    await expect(page.getByText("Type de fichier non accepté par le serveur")).toBeVisible();
    await page.getByRole("button", { name: "Envoyer le dossier" }).click();
    await expect(page.getByText("Retirez les pièces refusées.")).toBeVisible();
    expect(calls.filter((c) => c.method === "POST")).toEqual([]);
  });

  test("envoi complet : création, téléversement binaire, puis lancement de l'analyse", async ({ page }) => {
    const calls = await mockApi(page);
    await page.goto("/claims/new");
    await page.getByLabel("Numéro de police").fill("POL-SYN-AUTO-001");
    await page.getByLabel("Date du sinistre").fill("2026-11-17");
    await page.getByLabel("Que s'est-il passé ?").fill("Lateral impact while parking.");
    await page.getByLabel("Montant estimé des dégâts (EUR, facultatif)").fill("1850");
    await page.locator('input[type="file"]').setInputFiles(`${DATA}/repair-estimate.txt`);
    await page.getByRole("button", { name: "Envoyer le dossier" }).click();
    await expect(page.getByText("exécution run-e2e-mock")).toBeVisible();

    const posts = calls.filter((c) => c.method === "POST");
    expect(posts.map((c) => c.path.replace(/CLM-[\w-]+/, "{id}"))).toEqual([
      "/claims",
      "/claims/{id}/attachments",
      "/claims/{id}/process",
    ]);
    const created = JSON.parse(posts[0].body ?? "{}");
    expect(created.domain).toBe("auto");
    expect(created.form_data).toMatchObject({
      policy_id: "POL-SYN-AUTO-001",
      incident: { date: "2026-11-17", type: "collision" },
      estimated_amount_eur: 1850,
      attachments: ["repair-estimate.txt"],
    });
    expect(posts[1].headers["content-type"]).toBe("application/octet-stream");
    expect(posts[1].headers["x-filename"]).toBe("repair-estimate.txt");
  });
});

test.describe("revue humaine", () => {
  test("file d'attente : la revue fraude passe en premier, demande de pièces enregistrée", async ({ page }) => {
    const calls = await mockApi(page);
    await page.goto("/review");
    const queue = page.getByRole("list").filter({ hasText: "CLM-SYN-002" });
    await expect(queue.getByRole("button").first()).toContainText("CLM-SYN-003");
    await queue.getByRole("button", { name: /CLM-SYN-002/ }).click();
    await page.getByText("Demander des pièces").click();
    await page.getByLabel("Pièces demandées (une par ligne)").fill("Devis de réparation détaillé");
    // the identity is imposed by the server: shown, never typed
    await expect(page.getByLabel("Identifiant du gestionnaire")).toHaveCount(0);
    await expect(page.getByText(/^Gestionnaire :/)).toContainText("reviewer-demo");
    await page.getByLabel(/Motif/).fill("Le devis de réparation manque au dossier.");
    await page.getByRole("button", { name: "Envoyer la demande" }).click();
    await expect(page.getByText(/Pièces demandées et enregistrée \(rev-e2e-0001\)/)).toBeVisible();
    const post = calls.find((c) => c.method === "POST" && c.path === "/reviews/CLM-SYN-002/request-documents");
    expect(JSON.parse(post?.body ?? "{}")).toMatchObject({
      reviewer_id: "reviewer-demo",
      requested_documents: ["Devis de réparation détaillé"],
    });
    // the browser never carries the review token
    expect(Object.keys(post?.headers ?? {}).filter((h) => h.startsWith("x-review"))).toEqual([]);
  });

  test("jeton de revue absent du serveur : aucune action possible, message explicite", async ({ page }) => {
    await mockApi(page, "online", { "@review-identity": { reviewer_id: "reviewer-demo", configured: false } });
    await page.goto("/review");
    await page.getByRole("button", { name: /CLM-SYN-002/ }).click();
    await page.getByLabel(/Motif/).fill("Contrôle du dossier par le gestionnaire.");
    await expect(page.getByText("Le jeton de revue n'est pas configuré sur le serveur")).toBeVisible();
    await expect(page.getByRole("button", { name: "Confirmer", exact: true })).toBeDisabled();
  });

  test("proxy de revue : requêtes d'un autre site et corps non JSON refusés (CSRF)", async ({ request }) => {
    const url = "/api/v1/reviews/CLM-SYN-002/request-documents";
    const body = JSON.stringify({ reason: "csrf", requested_documents: ["photo"] });
    const textPlain = await request.post(url, { data: body, headers: { "content-type": "text/plain" } });
    expect(textPlain.status()).toBe(415);
    const form = await request.post(url, { data: body, headers: { "content-type": "application/x-www-form-urlencoded" } });
    expect(form.status()).toBe(415);
    const otherOrigin = await request.post(url, { data: body, headers: { "content-type": "application/json", origin: "http://site-malveillant.test" } });
    expect(otherOrigin.status()).toBe(403);
    const crossSite = await request.post(url, { data: body, headers: { "content-type": "application/json", "sec-fetch-site": "cross-site" } });
    expect(crossSite.status()).toBe(403);
  });

  test("authentification de revue non configurée : erreur explicite", async ({ page }) => {
    await mockApi(page, "review_unconfigured");
    await page.goto("/review");
    await expect(page.getByText("review authentication is not configured").first()).toBeVisible();
  });
});

test.describe("API indisponible", () => {
  test("API de décision non démarrée : message dédié, rien d'inventé", async ({ page }) => {
    await mockApi(page, "core_missing");
    await page.goto("/claims");
    await expect(page.getByText("API de décision non démarrée")).toBeVisible();
    await expect(page.getByRole("table")).toHaveCount(0);
  });

  test("serveur injoignable : message dédié", async ({ page }) => {
    await mockApi(page, "offline");
    await page.goto("/claims");
    await expect(page.getByText("Serveur injoignable")).toBeVisible();
    await expect(page.getByRole("table")).toHaveCount(0);
  });
});

test.describe("graphe des preuves", () => {
  test("revue fraude (CLM-SYN-003) : signaux, preuves qui les fondent et décision reliés", async ({ page }) => {
    const errors = trackPageErrors(page);
    await mockApi(page);
    await page.goto("/claims/CLM-SYN-003");
    const panel = page.locator("#graphe");
    await expect(panel.getByRole("heading", { name: "Graphe des preuves" })).toBeVisible();
    await expect(panel).toContainText("9 nœuds · 11 liens");
    await expect(panel.locator(".react-flow__node")).toHaveCount(9 + 4); // + 4 column labels
    await expect(panel.locator(".react-flow__node").filter({ hasText: "Devis antérieur au sinistre" })).toBeVisible();
    await expect(panel.locator(".react-flow__node").filter({ hasText: "Décision : Non déterminé" })).toBeVisible();
    // clicking a node shows its detail, taken from the EvidenceStore
    await panel.locator(".react-flow__node").filter({ hasText: "ev-pdf-estimate-date" }).click();
    await expect(panel.getByRole("status")).toContainText("Date du devis : 18/11/2026.");
    // text version of the graph
    await panel.getByText("Liste des liens (11)").click();
    const links = panel.getByRole("table", { name: /Liens entre preuves/ });
    await expect(links.getByRole("row").filter({ hasText: "fonde le signal" })).toHaveCount(4);
    await expect(links.getByRole("row").filter({ hasText: "pris en compte" })).toHaveCount(2);
    await expect(panel).not.toContainText(/fraude (confirmée|avérée|prouvée)/i);
    expect(errors).toEqual([]);
  });

  test("dossier retraité : une relation répétée par un second run n'est affichée qu'une fois", async ({ page }) => {
    const relations = fixtures.claim["CLM-SYN-003"].relations;
    const rerun = relations.map((r: { relation_id: string }) => ({ ...r, relation_id: `${r.relation_id}-run2` }));
    await mockApi(page, "online", { "/claims/CLM-SYN-003/relations": [...relations, ...rerun] });
    await page.goto("/claims/CLM-SYN-003");
    await expect(page.locator("#graphe")).toContainText("9 nœuds · 11 liens");
  });

  test("citation inventée : l'identifiant absent de l'EvidenceStore est signalé, pas masqué", async ({ page }) => {
    const decision = { ...fixtures.claim["CLM-SYN-001"].decision };
    decision.citations = [...decision.citations, "ev-invented-999"];
    await mockApi(page, "online", { "/claims/CLM-SYN-001/decision": decision });
    await page.goto("/claims/CLM-SYN-001");
    const panel = page.locator("#graphe");
    await expect(panel.getByRole("alert")).toContainText("Identifiants cités absents de l'EvidenceStore : ev-invented-999");
    await expect(panel.locator(".react-flow__node").filter({ hasText: "ev-invented-999" })).toContainText("absente de l'EvidenceStore");
  });
});

test.describe("centre de contrôle des agents", () => {
  test("agents observés, agents silencieux et exécution d'un dossier", async ({ page }) => {
    const errors = trackPageErrors(page);
    await mockApi(page);
    await page.goto("/command");
    await expect(page.getByRole("heading", { name: "Centre de contrôle des agents" })).toBeVisible();
    const agents = page.getByRole("table", { name: "État des agents sur les dossiers suivis" });
    await expect(agents.getByRole("row").filter({ hasText: "deterministic_pipeline" })).toContainText("4 succès");
    // an agent that never reported is shown as such, never as "OK"
    for (const name of ["form", "document", "vision", "audio"]) {
      await expect(agents.getByRole("row").filter({ hasText: new RegExp(`^${name}`) })).toContainText("aucun événement reçu");
    }
    await page.getByRole("button", { name: /CLM-SYN-003/ }).click();
    await expect(page).toHaveURL(/\/command\?claim=CLM-SYN-003$/);
    await expect(page.getByRole("heading", { name: "Exécution de CLM-SYN-003" })).toBeVisible();
    await expect(page.getByRole("region", { name: /Exécution run-/ })).toContainText("coordinator");
    await expect(page.getByRole("link", { name: "Graphe des preuves" }).last()).toHaveAttribute("href", "/claims/CLM-SYN-003#graphe");
    await expectNoHorizontalScroll(page);
    expect(errors).toEqual([]);
  });
});

test.describe("laboratoires d'analyse", () => {
  test("analyse documentaire : champs extraits du devis avec leur provenance", async ({ page }) => {
    const calls = await mockApi(page);
    await page.goto("/lab/document");
    await page.locator('input[type="file"]').setInputFiles(`${DATA}/repair-estimate.txt`);
    await expect(page.getByRole("heading", { name: "Champs extraits" })).toBeVisible();
    await expect(page.getByText("ev-pdf-estimate-amount").first()).toBeVisible();
    const post = calls.find((c) => c.path === "/multimodal/analyze/document");
    expect(post?.headers["x-filename"]).toBe("repair-estimate.txt");
    await expectNoHorizontalScroll(page);
  });

  test("analyse visuelle : SVG nettoyé, constat et preuve image", async ({ page }) => {
    await mockApi(page);
    await page.goto("/lab/vision");
    await page.locator('input[type="file"]').setInputFiles(`${DATA}/damage-left-side.svg`);
    await expect(page.getByRole("heading", { name: "Constats" })).toBeVisible();
    await expect(page.getByRole("heading", { name: "Nettoyage du SVG" })).toBeVisible();
    const imageEvidence = fixtures.analyze_vision.result.evidences[0].evidence_id;
    await expect(page.getByText(imageEvidence).first()).toBeVisible();
    await expectNoHorizontalScroll(page);
  });
});

test.describe("signaux de risque", () => {
  test("répartition, tri par indicateur et détail des signaux avec leurs preuves", async ({ page }) => {
    const errors = trackPageErrors(page);
    await mockApi(page);
    await page.goto("/fraud");
    await expect(page.getByRole("heading", { name: "Signaux de risque" })).toBeVisible();
    await expect(page.getByRole("note")).toContainText("Aucune accusation automatique");
    const split = page.getByLabel("Répartition par niveau de risque");
    await expect(split).toContainText(/Risque élevé\s*1/);
    await expect(split).toContainText(/Risque faible\s*2/);
    await expect(split).toContainText(/Non évaluable\s*1/);
    // highest indicator first, selected by default
    const table = page.getByRole("table", { name: "Indicateur de risque par dossier" });
    await expect(table.getByRole("row").nth(1)).toContainText("CLM-SYN-003");
    await expect(page.getByRole("heading", { name: "Signaux de CLM-SYN-003" })).toBeVisible();
    await expect(page.getByText("Devis antérieur au sinistre")).toBeVisible();
    await expect(page.getByText("Écart important de montant")).toBeVisible();
    await expect(page.getByRole("link", { name: "ev-pdf-estimate-date" })).toHaveAttribute("href", "/claims/CLM-SYN-003#ev-pdf-estimate-date");
    // a claim without enough evidence is "non évaluable", with the engine's own reason
    await table.getByRole("button", { name: "CLM-SYN-002" }).click();
    await expect(page).toHaveURL(/\/fraud\?claim=CLM-SYN-002$/);
    const motif = page.getByText(/^Motif :/);
    await expect(motif).toContainText("Preuves insuffisantes pour estimer le risque.");
    // the engine's original text stays available
    await expect(motif.locator("[title]")).toHaveAttribute("title", /Insufficient evidence to estimate fraud risk\./);
    await expect(page.locator("main")).not.toContainText(/fraude (confirmée|avérée|prouvée)/i);
    await expectNoHorizontalScroll(page);
    expect(errors).toEqual([]);
  });
});

test.describe("décision détaillée", () => {
  test("dossier couvert (CLM-SYN-001) : montant, citations vérifiées, clauses et devis cité", async ({ page }) => {
    const errors = trackPageErrors(page);
    await mockApi(page);
    await page.goto("/claims/CLM-SYN-001");
    await page.getByRole("link", { name: "Décision détaillée" }).click();
    await expect(page).toHaveURL(/\/claims\/CLM-SYN-001\/decision$/);
    await expect(page.getByRole("heading", { name: "Décision détaillée · CLM-SYN-001" })).toBeVisible();
    await expect(page.getByText("Couvert", { exact: true })).toBeVisible();
    const amount = page.locator("section").filter({ has: page.getByRole("heading", { name: "Calcul du montant" }) });
    await expect(amount).toContainText(/Montant éligible \(décision\)\s*1\s550,00\s€/);
    await expect(amount).toContainText(/Écart devis − éligible\s*300,00\s€/);
    await expect(amount).not.toContainText("ne cite pas ev-pdf-estimate-amount");
    await expect(page.getByText("ev-pdf-estimate-amount", { exact: true }).first()).toBeVisible();
    await expect(page.getByText("5/5 vérifiées")).toBeVisible();
    await expect(page.getByText("C-05 · Franchise")).toBeVisible();
    await expectNoHorizontalScroll(page);
    expect(errors).toEqual([]);
  });

  test("citation inventée : signalée comme introuvable dans le contrôle des citations", async ({ page }) => {
    const decision = { ...fixtures.claim["CLM-SYN-001"].decision };
    decision.citations = [...decision.citations, "ev-invented-999"];
    await mockApi(page, "online", { "/claims/CLM-SYN-001/decision": decision });
    await page.goto("/claims/CLM-SYN-001/decision");
    await expect(page.getByText("5/6 vérifiées")).toBeVisible();
    await expect(page.getByText("Absente de l'EvidenceStore et des clauses du dossier.")).toBeVisible();
  });
});

test.describe("laboratoire d'évaluation", () => {
  test("mesures réelles de la décision, de l'OCR et de la vision, avec leurs limites", async ({ page }) => {
    const errors = trackPageErrors(page);
    await mockApi(page);
    await page.goto("/lab/evaluation");
    await expect(page.getByRole("heading", { name: "Laboratoire d'évaluation" })).toBeVisible();
    const decision = page.locator("section").filter({ has: page.getByRole("heading", { name: "Décision et routage" }) });
    await expect(decision).toContainText(/Décisions exactes\s*100 %/);
    await expect(decision).toContainText("ce n'est pas un jeu de test indépendant");
    const ocr = page.getByRole("table", { name: "Benchmark OCR par corpus" });
    await expect(ocr.getByRole("row").filter({ hasText: "Contrôle" })).toContainText("100,0 %");
    const vehide = page.locator("section").filter({ has: page.getByRole("heading", { name: "Vision sur photos réelles (VehiDE)" }) });
    await expect(vehide).toContainText("88,7 %");
    await expect(vehide).toContainText("0,41");
    await expect(vehide).toContainText("Images sans détection : 34");
    await expect(vehide).toContainText("non calculé");
    await expect(page.getByText("portière (côté et avant/arrière non déterminable)").first()).toBeVisible();
    await expect(page.getByRole("heading", { name: "Ce qui n'est pas mesuré" })).toBeVisible();
    await expectNoHorizontalScroll(page);
    expect(errors).toEqual([]);
  });

  test("mesures absentes : message explicite au lieu de chiffres inventés", async ({ page }) => {
    await mockApi(page, "online", {
      "/multimodal/measurements": { source: "vide", cases: [], ocr_benchmark: {}, vision_findings: [], vehide: null, vlm_stability: null },
    });
    await page.goto("/lab/evaluation");
    await expect(page.getByText("Aucun benchmark OCR n'a encore été exécuté sur ce serveur.")).toBeVisible();
    await expect(page.getByText("L'évaluation VehiDE n'a pas encore été exécutée sur ce serveur.")).toBeVisible();
  });
});

test.describe("interface en français", () => {
  test("textes du moteur traduits, valeurs techniques et citations d'origine conservées", async ({ page }) => {
    await mockApi(page);
    await page.goto("/claims/CLM-SYN-003");
    const evidence = page.locator("section").filter({ has: page.getByRole("heading", { name: "Preuves (EvidenceStore)" }) });
    await expect(evidence).toContainText("Montant déclaré : 9 800 €.");
    await expect(evidence).toContainText("Date du devis : 18/11/2026.");
    await expect(evidence).not.toContainText("Declared amount is");
    // identifiers and source references are technical values: unchanged
    await expect(evidence.getByText("ev-pdf-estimate-amount", { exact: true })).toBeVisible();
    await expect(evidence).toContainText("repair-estimate.txt#Montant total TTC");
    // contract clauses are quotations: translation AND original text
    await expect(evidence).toContainText("Un signal de fraude ne constitue pas, à lui seul, une preuve de fraude.");
    await expect(evidence.locator("q").filter({ hasText: "A fraud signal is not, by itself, proof of fraud." })).toHaveCount(1);
    await expect(page.getByText("Incohérences relevées").locator("..")).toContainText("Le devis de réparation est antérieur au sinistre déclaré.");
  });

  test("texte inconnu du moteur : affiché tel quel, jamais à moitié traduit", async ({ page }) => {
    const decision = { ...fixtures.claim["CLM-SYN-001"].decision, explanation: "Your claim is covered. A sentence the interface does not know." };
    await mockApi(page, "online", { "/claims/CLM-SYN-001/decision": decision });
    await page.goto("/claims/CLM-SYN-001/decision");
    await expect(page.getByText("Your claim is covered. A sentence the interface does not know.")).toBeVisible();
    await expect(page.getByText(/Votre sinistre est couvert\. A sentence/)).toHaveCount(0);
  });
});

test.describe("analyse vocale", () => {
  test("transcription horodatée, faits énoncés cités à leur instant, aucune analyse de la personne", async ({ page }) => {
    const errors = trackPageErrors(page);
    const calls = await mockApi(page);
    await page.goto("/lab/audio");
    await expect(page.getByRole("note")).toContainText("Aucune analyse de la personne");
    await page.locator('input[type="file"]').setInputFiles("../tests/multimodal/fixtures/declaration-vocale-synthetique.wav");
    await expect(page.getByRole("heading", { name: "Faits énoncés" })).toBeVisible();
    const post = calls.find((c) => c.path === "/multimodal/analyze/audio");
    expect(post?.headers["x-filename"]).toBe("declaration-vocale-synthetique.wav");
    await expect(page.getByText("La déclaration vocale énonce la date du 17/11/2026.")).toBeVisible();
    await expect(page.getByText(/La déclaration vocale énonce un montant de 1\s850,00 €\./)).toBeVisible();
    await expect(page.getByRole("button", { name: /écouter 0:07\.0/ })).toBeVisible();
    const segments = page.locator("section").filter({ has: page.getByRole("heading", { name: "Transcription horodatée" }) });
    await expect(segments.getByRole("button")).toHaveCount(4);
    await expect(segments.getByText("cité", { exact: true })).toHaveCount(2);
    await expect(page.locator("main")).not.toContainText(/émotion détectée|stress détecté|mensonge|sincère à|crédibilité de/i);
    await expectNoHorizontalScroll(page);
    expect(errors).toEqual([]);
  });
});

test.describe("graphe des preuves, lisibilité", () => {
  test("preuves non reliées masquées par défaut, affichables d'un clic", async ({ page }) => {
    await mockApi(page);
    await page.goto("/claims/CLM-SYN-001");
    const panel = page.locator("#graphe");
    const toggle = panel.getByRole("button", { name: /Afficher les \d+ preuves non reliées/ });
    await expect(toggle).toBeVisible();
    await expect(panel.getByText(/preuves? non reliées? masquées? : elles restent listées dans l'EvidenceStore/)).toBeVisible();
    const hidden = await panel.locator(".react-flow__node").count();
    await toggle.click();
    await expect(panel.getByRole("button", { name: "Masquer les preuves non reliées" })).toHaveAttribute("aria-pressed", "true");
    await expect(panel.locator(".react-flow__node")).not.toHaveCount(hidden);
    expect(await panel.locator(".react-flow__node").count()).toBeGreaterThan(hidden);
  });
});

test.describe("thème", () => {
  test("bascule sombre / clair, mémorisée après rechargement, sans débordement", async ({ page }) => {
    const errors = trackPageErrors(page);
    await mockApi(page);
    await page.goto("/");
    await page.getByRole("button", { name: "Passer en mode clair" }).first().click();
    await expect(page.locator("html")).toHaveAttribute("data-theme", "light");
    await page.reload();
    await expect(page.locator("html")).toHaveAttribute("data-theme", "light");
    await expectNoHorizontalScroll(page);
    await page.getByRole("button", { name: "Passer en mode sombre" }).first().click();
    await expect(page.locator("html")).not.toHaveAttribute("data-theme", "light");
    expect(errors).toEqual([]);
  });
});
