const form = document.getElementById("coverage-form");
const submit = document.getElementById("submit");
const example = document.getElementById("example");
const status = document.getElementById("status");
const result = document.getElementById("result");
const amount = document.getElementById("amount");
const details = document.getElementById("details");
const evidence = document.getElementById("evidence");
const currency = new Intl.NumberFormat("en-IE", { style: "currency", currency: "EUR" });

function showStatus(message) {
  status.textContent = message;
  status.hidden = !message;
}

function setBusy(busy) {
  submit.disabled = busy;
  example.disabled = busy;
}

example.addEventListener("click", async () => {
  setBusy(true);
  result.hidden = true;
  showStatus("Loading example…");
  try {
    const response = await fetch("/api/health", { cache: "no-store", signal: AbortSignal.timeout(4000) });
    if (!response.ok) throw new Error("Start the VeriClaim server to load the example.");
    const health = await response.json();
    const samples = [
      ["claim_file", ["claim.json"]],
      ["estimate", ["repair-estimate.txt"]],
      ["photos", health.gemini_configured ? ["vehicle-left-side.png", "vehicle-damage-closeup.png"] : []],
    ];
    const inputs = await Promise.all(samples.map(async ([name, filenames]) => {
      const files = new DataTransfer();
      for (const filename of filenames) {
        const attachment = await fetch(new URL(`../data/upload-demo/${filename}`, import.meta.url));
        if (!attachment.ok) throw new Error(`Could not load ${filename}.`);
        const blob = await attachment.blob();
        files.items.add(new File([blob], filename, { type: blob.type }));
      }
      return [name, files.files];
    }));
    for (const [name, files] of inputs) form.elements[name].files = files;
    showStatus(health.gemini_configured ?
      "Example loaded with two photos. Select Check coverage." :
      "Example form and estimate loaded. Configure Gemini to include photos.");
  } catch (error) {
    showStatus(error.message);
  } finally {
    setBusy(false);
  }
});

form.addEventListener("change", () => {
  result.hidden = true;
  showStatus("");
});

form.addEventListener("submit", async (event) => {
  event.preventDefault();
  result.hidden = true;
  if (form.elements.photos.files.length > 3) {
    showStatus("Choose up to three vehicle photos.");
    return;
  }

  const files = new FormData(form);
  for (const field of ["estimate", "photos"]) {
    if (!files.get(field)?.name) files.delete(field);
  }

  setBusy(true);
  showStatus("Checking coverage…");
  try {
    const response = await fetch("/api/claims/analyze", { method: "POST", body: files });
    const payload = await response.json().catch(() => null);
    if (!response.ok || !payload?.result) {
      throw new Error(typeof payload?.detail === "string" ? payload.detail :
        "Coverage could not be checked. Make sure the VeriClaim server is running and try again.");
    }
    const decision = payload.result;
    const outcome = decision.route === "automatic" ? decision.coverage_decision : "review";
    result.dataset.outcome = outcome;
    document.getElementById("outcome").textContent = {
      covered: "Covered", not_covered: "Not covered", review: "Needs review",
    }[outcome];
    document.getElementById("explanation").textContent = decision.explanation;
    amount.hidden = decision.eligible_amount_eur == null;
    amount.textContent = amount.hidden ? "" :
      `Eligible amount after deductible: ${currency.format(decision.eligible_amount_eur)}`;

    const store = payload.evidence_store;
    const notes = [...new Set([
      ...(store?.consistency?.issues ?? []),
      ...(store?.evidences ?? []).map((item) => item.claim),
      ...(decision.required_citations ?? []).map((id) => `Policy clause ${id}`),
    ])];
    evidence.replaceChildren(...notes.map((note) => {
      const item = document.createElement("li");
      item.textContent = note;
      return item;
    }));
    details.open = false;
    details.hidden = !notes.length;
    showStatus("");
    result.hidden = false;
    result.focus();
  } catch (error) {
    showStatus(error.message);
  } finally {
    setBusy(false);
  }
});
