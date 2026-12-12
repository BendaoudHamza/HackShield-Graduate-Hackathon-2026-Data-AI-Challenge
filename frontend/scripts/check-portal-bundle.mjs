// Checks the built customer pages ("/", "/claim" and "/track") ship no insurer workspace code or data.
// Run after `npm run build`: `npm run check:portal`. Exits 1 and names the string and the file on a failure.
//
// What "/" loads is read from the build itself: the scripts named in its HTML, and the chunks it loads on demand
// (react-loadable-manifest.json, the wizard). Every one must be free of workspace strings, and the portal's own
// strings must be found (so the check cannot pass by reading the wrong files).
import { existsSync, readFileSync } from "node:fs";
import { join } from "node:path";

const NEXT = join(import.meta.dirname, "..", ".next");
const FORBIDDEN = [
  "Insurer workspace", "Claims handler", "Fraud analyst", "Add a policy", "reset-demo", "/admin/claims",
  "fraud_risk", "decision_route", "evidences", "vericlaim.role", "X-Role", "Sam Admin", "CLM-SYN", "POL-SYN-AUTO-002",
];
// Text each page must contain, so the check cannot pass by reading the wrong files.
const REQUIRED = {
  index: ["Report a car claim in about five minutes.", "Déclarez un sinistre auto"],
  claim: ["Your policy and the incident", "Votre contrat et le sinistre"],
  track: ["Track my claim"],
};

function chunksOf(route) {
  const html = readFileSync(join(NEXT, "server", "app", `${route}.html`), "utf8");
  const files = new Set([...html.matchAll(/static\/chunks\/[\w.-]+\.js/g)].map((m) => m[0]));
  const loadable = join(NEXT, "server", "app", route === "index" ? "page" : `${route}/page`, "react-loadable-manifest.json");
  if (existsSync(loadable)) {
    for (const entry of Object.values(JSON.parse(readFileSync(loadable, "utf8")))) entry.files.forEach((f) => files.add(f));
  }
  return [...files];
}

let failed = false;
for (const route of ["index", "claim", "track"]) {
  const before = failed;
  failed = false;
  const files = chunksOf(route);
  const text = files.map((f) => readFileSync(join(NEXT, f), "utf8")).join("\n")
    + readFileSync(join(NEXT, "server", "app", `${route}.html`), "utf8");
  for (const word of FORBIDDEN) {
    const file = files.find((f) => readFileSync(join(NEXT, f), "utf8").includes(word));
    if (text.includes(word)) { failed = true; console.error(`✗ /${route === "index" ? "" : route} ships "${word}"${file ? ` (${file})` : ""}`); }
  }
  for (const word of REQUIRED[route]) {
    if (!text.includes(word)) { failed = true; console.error(`✗ /${route === "index" ? "" : route} does not contain the portal text "${word}": wrong files read?`); }
  }
  const name = `/${route === "index" ? "" : route}`;
  console.log(failed ? `✗ ${name}: workspace code or data found` : `✓ ${name}: ${files.length} scripts, no workspace code or data`);
  failed = failed || before;
}
process.exit(failed ? 1 : 0);
