"""Prepare and rehearse the live demo of DEMO.md through the running API: the same calls the portal and the
workspace make.

    cd backend
    uv run python scripts/demo.py prepare     # just before going on stage
    uv run python scripts/demo.py rehearse    # once beforehand, to check every value DEMO.md quotes; then prepare

prepare: reset the demo data (every claim in the API's database is deleted; the 4 sample claims are loaded again
and decided), then send the French claim whose refusal letter the claims handler signs on stage.

rehearse: prepare, then play the live part through the API. That covers the files checked as the portal adds
them, the live claim, its decision and letter, 'Track my claim', and the signing of the refusal letter. Run prepare
again afterwards: the live claim's photos must not be in the database when they are sent on stage, or they count
as reused.

Both ask before deleting anything (--yes skips the question). --api picks the backend (default
http://localhost:8000). Point it at the demo database, never at one you want to keep.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import time
from pathlib import Path

import httpx

REPO = Path(__file__).resolve().parents[2]
PHOTOS = REPO / "data" / "car-damage-photos"
DOCS = REPO / "data" / "test-documents" / "generated"
EMAIL = "camille.demo@example.com"  # the customer's email: with the reference, it opens 'Track my claim'
HANDLER_NAME = "Claire Martin"  # the demo claims handler (auth.DEMO_USERS)
ADMIN, HANDLER, ANALYST = {"X-Role": "admin"}, {"X-Role": "claims_handler"}, {"X-Role": "fraud_analyst"}
FORBIDDEN = re.compile(r"fraud|suspicion|soupçon|score|signal", re.IGNORECASE)  # never in a letter (clause C-04)
MIME = {".jpg": "image/jpeg", ".png": "image/png", ".pdf": "application/pdf"}

# The claim sent live from the portal (DEMO.md step 1), typed and added in this order.
LIVE_FORM = {
    "policy_id": "POL-SYN-AUTO-001", "incident_date": "2026-10-30",
    "incident_location": "Lille, parking du centre commercial", "incident_type": "collision",
    "contact_email": EMAIL, "locale": "fr", "estimated_amount_eur": "2684.83",
    "description": "En reculant sur un parking, j'ai heurté un poteau avec l'arrière gauche de ma voiture.",
}
WRONG_PHOTO = PHOTOS / "F_Normal_FN_1.jpg"  # added first as the damage close-up: an undamaged car, to be replaced
LIVE_FILES = {
    "damage_closeup": PHOTOS / "R_Breakage_RB_154.jpg",
    "whole_car": PHOTOS / "R_Crushed_RC_240.jpg",
    "number_plate": PHOTOS / "R_Crushed_RC_182.jpg",
    "repair_estimate": DOCS / "fr-estimate-pdf__devis-garage.pdf",
}
LIVE_PAID = 2384.83  # min(2,684.83 claimed, 2,684.83 estimate) - 300 deductible (rule 7, clause C-05)
LIVE_LETTER = ["Nous acceptons votre sinistre {ref} et vous verserons 2 384,83 €",
               "du 1er janvier 2026 au 31 décembre 2026", "- Devis de réparation : 2 684,83 €",
               "- Moins votre franchise : 300,00 €", "- Nous versons : 2 384,83 €", "- C-05 ",
               "(envoyé automatiquement)", "demander qu'une personne réexamine votre dossier"]

# Sent by prepare: refused by the rules (a mechanical failure, clause C-02); its letter waits for the claims handler.
REFUSAL_FORM = {
    "policy_id": "POL-SYN-AUTO-001", "incident_date": "2026-11-16", "incident_location": "Lyon, autoroute A6",
    "incident_type": "mechanical_failure", "contact_email": EMAIL, "locale": "fr", "estimated_amount_eur": "7887.23",
    "description": "Le moteur est tombé en panne sur l'autoroute, sans aucun choc.",
}
REFUSAL_FILES = {"whole_car": PHOTOS / "F_Normal_FN_1.jpg",
                 "repair_estimate": DOCS / "fr-estimate-2-pages__devis-long.pdf"}
REFUSAL_LETTER = ["Nous ne pouvons pas prendre en charge votre sinistre {ref}",
                  "votre contrat ne couvre pas une panne mécanique sans collision", "- C-02 ",
                  "Si vous n'êtes pas d'accord", "Médiation de l'Assurance", "article L114-1 du Code des assurances",
                  f"{HANDLER_NAME}, gestionnaire sinistres"]

failures = 0


def check(name: str, ok: bool, detail: str = "") -> bool:
    global failures
    failures += not ok
    print(f"  {'ok  ' if ok else 'FAIL'}  {name}{'  (' + detail + ')' if detail else ''}", flush=True)
    return ok


class Api:
    def __init__(self, url: str) -> None:
        self.http = httpx.Client(base_url=url, timeout=120)

    def decision(self, claim_id: str) -> dict | None:
        answer = self.http.get(f"/admin/claims/{claim_id}/decision", headers=ADMIN)
        return answer.json() if answer.status_code == 200 else None

    def wait_decision(self, claim_id: str, timeout: float = 600) -> dict | None:
        started = time.time()
        while time.time() - started < timeout:
            if (body := self.decision(claim_id)) is not None:
                return body
            time.sleep(2)
        return None

    def letters(self, claim_id: str) -> list[dict]:
        return self.http.get(f"/admin/claims/{claim_id}/letters", headers=ADMIN).json()

    def track(self, claim_id: str) -> dict:
        return self.http.post("/claims/track", json={"reference": claim_id, "email": EMAIL}).json()

    def decision_mails(self, claim_id: str) -> list[dict]:
        return [m for m in self.http.get(f"/admin/claims/{claim_id}/messages", headers=ADMIN).json()
                if m["subject"].endswith(("our decision", "notre décision"))]

    def file_check(self, slot: str, path: Path) -> dict:
        answer = self.http.post("/files/check", data={"slot": slot},
                                files={"file": (path.name, path.read_bytes(), MIME[path.suffix])})
        return answer.json() if answer.status_code == 200 else {"quality": f"HTTP {answer.status_code}"}

    def send(self, form: dict, files: dict[str, Path]) -> str:
        upload = {slot: (p.name, p.read_bytes(), MIME[p.suffix]) for slot, p in files.items()}
        answer = self.http.post("/claims", data=form, files=upload)
        answer.raise_for_status()
        return answer.json()["claim_id"]


def has_lines(text: str, lines: list[str], ref: str) -> list[str]:
    """The expected lines the letter is missing."""
    return [line.format(ref=ref) for line in lines if line.format(ref=ref) not in text]


def prepare(api: Api) -> str:
    """Reset the demo data, check the 4 sample claims, send the refusal claim. Returns its reference."""
    print("1. Reset the demo data and decide the 4 sample claims")
    answer = api.http.post("/admin/reset-demo", headers=ADMIN)
    if not check("reset", answer.status_code == 202, f"HTTP {answer.status_code} {answer.text[:120]}"):
        sys.exit(1)
    time.sleep(2)
    expected = json.loads((REPO / "data" / "synthetic-dataset" / "expected-results.json").read_text())
    for want in expected:
        claim_id = want["claim_id"]
        body = api.wait_decision(claim_id)
        if not check(f"{claim_id} decided", body is not None):
            continue
        r = body["record"]
        check(f"{claim_id} {r['decision']}, {r['route']}, rule {r['rule']}, fraud {r['fraud_score']} {r['fraud_risk']}",
              (r["decision"], r["route"], r["fraud_risk"]) == (want["coverage_decision"], want["route"],
                                                              want["fraud_risk"]),
              f"expected {want['coverage_decision']}, {want['route']}, {want['fraud_risk']}")
    syn = {c: api.letters(c) for c in ("CLM-SYN-001", "CLM-SYN-004")}
    check("CLM-SYN-001 letter sent by the system", [x["status"] for x in syn["CLM-SYN-001"]] == ["signed"])
    check("CLM-SYN-004 refusal letter waits for a claims handler",
          [x["status"] for x in syn["CLM-SYN-004"]] == ["draft"])

    print("2. Send the French refusal claim (mechanical failure)")
    claim_id = api.send(REFUSAL_FORM, REFUSAL_FILES)
    body = api.wait_decision(claim_id)
    if check(f"{claim_id} decided", body is not None):
        r = body["record"]
        check(f"{claim_id} not covered by the rules (rule 3, C-02)",
              (r["decision"], r["route"], r["rule"]) == ("not_covered", "automatic", 3) and "C-02" in r["citations"],
              f"{r['decision']}, {r['route']}, rule {r['rule']}")
    rows = api.letters(claim_id)
    check(f"{claim_id} letter is a draft", [x["status"] for x in rows] == ["draft"])
    seen = api.track(claim_id)
    check(f"{claim_id} the customer sees 'being reviewed', no letter yet",
          (seen["stage"], seen["by_person"], seen["outcome"], seen.get("letter")) == ("reviewing", True, None, None),
          f"{seen['stage']}, by a person {seen['by_person']}")
    return claim_id


def rehearse_live(api: Api) -> str | None:
    """Play DEMO.md steps 1 to 4 through the API: the files checked as the portal adds them, then the live claim."""
    print("3. The live claim (steps 1 to 4)")
    wrong = api.file_check("damage_closeup", WRONG_PHOTO)
    check(f"{WRONG_PHOTO.name} as the damage close-up needs fixing", (wrong.get("quality"), wrong.get("code")) == (
        "low", "no_damage"), f"{wrong.get('quality')} {wrong.get('code')}")
    for slot, path in LIVE_FILES.items():
        got = api.file_check(slot, path)
        check(f"{path.name} as {slot} is accepted", got.get("quality") == "ok",
              f"{got.get('detected_type')} {got.get('quality')} {got.get('code') or ''}".strip())
    sent = time.time()
    claim_id = api.send(LIVE_FORM, LIVE_FILES)
    body = api.wait_decision(claim_id)
    if not check(f"{claim_id} decided", body is not None, f"{time.time() - sent:.0f} s after sending"):
        return None
    r = body["record"]
    check(f"{claim_id} covered, settled automatically (rule 7), pays {LIVE_PAID}",
          (r["decision"], r["route"], r["rule"]) == ("covered", "automatic", 7)
          and abs((r["eligible_amount_eur"] or 0) - LIVE_PAID) < 0.01,
          f"{r['decision']}, {r['route']}, rule {r['rule']}, {r['eligible_amount_eur']}")
    check(f"{claim_id} fraud score 0, no signal", r["fraud_score"] == 0 and not r["fraud_signals"],
          f"{r['fraud_score']} {r['fraud_signals']}")
    known = {e["evidence_id"] for e in body["store"]["evidences"]}
    unknown = [c for c in r["citations"] if c not in known and not c.startswith("C-")]
    check(f"{claim_id} {len(r['citations'])} citations, every one exists, C-01 and C-05 among them",
          not unknown and {"C-01", "C-05"} <= set(r["citations"]), str(unknown or ""))
    runs = api.http.get(f"/claims/{claim_id}/evidences", headers=ADMIN).json()["runs"]
    check(f"{claim_id} every agent ran without error", all(x["status"] == "ok" for x in runs),
          ", ".join(f"{x['agent']} {x['status']}" for x in runs))
    print(f"       {len(body['store']['evidences'])} records in the EvidenceStore, "
          f"consistency {body['store']['consistency']['status']}")

    rows = api.letters(claim_id)
    letter = rows[0] if rows else {}
    check(f"{claim_id} letter sent by the system at once",
          (len(rows), letter.get("status"), letter.get("signed_by"), letter.get("locale")) == (1, "signed", None, "fr"))
    missing = has_lines(letter.get("body", ""), LIVE_LETTER, claim_id)
    check(f"{claim_id} letter says what DEMO.md quotes", not missing, "; ".join(missing))
    check(f"{claim_id} letter never mentions fraud", not FORBIDDEN.search(letter.get("body", "")))
    check(f"{claim_id} letter emailed once", len(api.decision_mails(claim_id)) == 1)
    seen = api.track(claim_id)
    check(f"{claim_id} 'Track my claim' shows the decision and the letter",
          (seen["stage"], seen["outcome"], seen["amount_eur"]) == ("decided", "covered", LIVE_PAID)
          and (seen.get("letter") or {}).get("body") == letter.get("body"), f"{seen['stage']} {seen['outcome']}")
    return claim_id


def rehearse_signing(api: Api, claim_id: str) -> None:
    """DEMO.md step 5: the claims handler signs the refusal letter, and the customer sees it."""
    print("4. The refusal letter signed on stage (step 5)")
    draft = next((x for x in api.letters(claim_id) if x["current"]), None)
    if not check(f"{claim_id} has a current draft", draft is not None and draft["status"] == "draft"):
        return
    url = f"/admin/claims/{claim_id}/letters/{draft['letter_id']}/sign"
    check("the fraud analyst cannot sign", api.http.post(url, headers=ANALYST).status_code == 403)
    answer = api.http.post(url, headers=HANDLER)
    if not check(f"{HANDLER_NAME} signs", answer.status_code == 200, f"HTTP {answer.status_code}"):
        return
    letter = answer.json()
    missing = has_lines(letter["body"], REFUSAL_LETTER, claim_id)
    check(f"{claim_id} letter says what DEMO.md quotes", not missing, "; ".join(missing))
    check(f"{claim_id} letter never mentions fraud", not FORBIDDEN.search(letter["body"]))
    seen = api.track(claim_id)
    check(f"{claim_id} 'Track my claim' now shows the refusal and its letter",
          (seen["stage"], seen["outcome"]) == ("decided", "not_covered")
          and (seen.get("letter") or {}).get("body") == letter["body"], f"{seen['stage']} {seen['outcome']}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("mode", choices=["prepare", "rehearse"])
    parser.add_argument("--api", default="http://localhost:8000", help="the VeriClaim backend")
    parser.add_argument("--yes", action="store_true", help="do not ask before deleting the claims")
    args = parser.parse_args()
    api = Api(args.api)
    if not args.yes:
        print(f"This deletes every claim in the database of the API at {args.api} and loads the demo data again.")
        if input("Type yes to go on: ").strip().lower() != "yes":
            sys.exit("Nothing was changed.")
    refusal = prepare(api)
    live = None
    if args.mode == "rehearse":
        live = rehearse_live(api)
        rehearse_signing(api, refusal)
    print(f"\n{'All checks passed' if not failures else f'{failures} check(s) failed'}.")
    print(f"Refusal claim to sign on stage: {refusal}  (customer email {EMAIL})")
    if live:
        print(f"Live claim of this rehearsal: {live}. Run prepare again before the demo.")
    sys.exit(1 if failures else 0)


if __name__ == "__main__":
    main()
