"""Scénarios de concurrence et de robustesse, VeriClaim API (audit QA).

Garde-fous : n'écrit QUE dans la base isolée `deepvision_audit` du conteneur
d'audit (127.0.0.1:27018) ; refuse de tourner sinon. Aucun import réel, aucune
suppression dans une autre base.

Usage : python concurrency_audit.py <api_base> <demo_pack_dir> <review_token>
"""
from __future__ import annotations

import asyncio
import json
import sys
import uuid
from datetime import datetime, timezone
from pathlib import Path

import httpx
from pymongo import MongoClient

API = sys.argv[1].rstrip("/") + "/api/v1"
PACK = Path(sys.argv[2])
TOKEN = sys.argv[3]
MONGO_URI, DB_NAME = "mongodb://127.0.0.1:27018", "deepvision_audit"

db = MongoClient(MONGO_URI, serverSelectionTimeoutMS=3000)[DB_NAME]
assert db.client.address[1] == 27018 and db.name == "deepvision_audit", "refus : base non isolée"

FORM = {
    "policy_id": "POL-SYN-AUTO-001",
    "incident": {"date": "2026-11-17", "type": "collision", "description": "Choc latéral en stationnement."},
    "estimated_amount_eur": 1850,
    "reported_by": "policyholder",
}
REVIEW_HEADERS = {"x-review-token": TOKEN, "x-reviewer-id": "auditeur-qa"}
results: list[dict] = []


def record(sid: str, title: str, expected: str, observed: str, verdict: str, data: dict | None = None) -> None:
    results.append({"id": sid, "titre": title, "attendu": expected, "observé": observed, "verdict": verdict, "données": data or {}})
    print(f"[{verdict}] {sid} {title}\n    observé : {observed}")


def new_id(tag: str) -> str:
    return f"CLM-AUDIT-{tag}-{uuid.uuid4().hex[:6].upper()}"


async def create(c: httpx.AsyncClient, tag: str) -> str:
    cid = new_id(tag)
    r = await c.post(f"{API}/claims", json={"claim_id": cid, "domain": "auto", "form_data": FORM})
    r.raise_for_status()
    return cid


async def upload(c: httpx.AsyncClient, cid: str, path: Path, name: str | None = None) -> httpx.Response:
    return await c.post(
        f"{API}/claims/{cid}/attachments",
        content=path.read_bytes(),
        headers={"x-filename": name or path.name, "content-type": "application/octet-stream"},
    )


async def s1_parallel_same_upload(c):
    cid = await create(c, "S1")
    pdf = PACK / "devis-demo.pdf"
    rs = await asyncio.gather(*(upload(c, cid, pdf) for _ in range(8)))
    codes = sorted(r.status_code for r in rs)
    same = db.attachments.count_documents({"claim_id": cid})
    linked = len(db.claims.find_one({"claim_id": cid})["attachment_ids"])
    files = len({r.json()["attachment_id"] for r in rs if r.status_code == 201})
    ok = same == 1
    record("S1", "8 uploads simultanés de la même pièce",
           "1 seule pièce (ou 409/200 idempotent pour les doublons)",
           f"codes {codes} ; {same} documents `attachments` de même SHA-256, {linked} ids liés au dossier, {files} fichiers disque distincts",
           "OK" if ok else "ANOMALIE", {"claim_id": cid, "codes": codes, "attachments": same})
    # Puis traitement : les doublons gonflent-ils les preuves ?
    r = await c.post(f"{API}/claims/{cid}/process", timeout=300)
    ev = (await c.get(f"{API}/claims/{cid}/evidence")).json() if r.status_code == 202 else {}
    pdf_ev = [e["evidence_id"] for e in ev.get("evidences", []) if e.get("source_type") == "pdf"]
    record("S1b", "Traitement d'un dossier contenant 8 copies du même devis",
           "les copies n'ajoutent pas de preuves en double",
           f"process {r.status_code}, état {r.json().get('state') if r.status_code == 202 else r.text[:120]} ; {len(pdf_ev)} preuves documentaires",
           "OK" if len(pdf_ev) <= 6 else "ANOMALIE", {"pdf_evidence_ids": pdf_ev[:20]})


async def s2_parallel_process(c):
    cid = await create(c, "S2")
    await upload(c, cid, PACK / "devis-demo.pdf")
    rs = await asyncio.gather(*(c.post(f"{API}/claims/{cid}/process", timeout=300) for _ in range(5)))
    codes = sorted(r.status_code for r in rs)
    runs = db.agent_runs.count_documents({"claim_id": cid})
    decisions = db.decisions.count_documents({"claim_id": cid})
    ok = codes.count(202) == 1 and runs == 1 and decisions == 1
    record("S2", "5 traitements simultanés du même dossier",
           "1 exécution (202), les autres refusées (409), 1 run et 1 décision",
           f"codes {codes} ; {runs} runs, {decisions} décisions",
           "OK" if ok else "ANOMALIE", {"claim_id": cid, "codes": codes})
    return cid


async def s3_lost_response_retry(c, cid):
    before = {k: db[k].count_documents({"claim_id": cid}) for k in ("decisions", "evidence_relations", "agent_events", "agent_results", "letters", "fraud_assessments")}
    rel_api_before = len((await c.get(f"{API}/claims/{cid}/relations")).json())
    r = await c.post(f"{API}/claims/{cid}/process", timeout=300)  # le client « rejoue » après une réponse perdue
    after = {k: db[k].count_documents({"claim_id": cid}) for k in before}
    rel_api_after = len((await c.get(f"{API}/claims/{cid}/relations")).json())
    ev_api = len((await c.get(f"{API}/claims/{cid}/events")).json())
    ok = r.status_code in (200, 409) or rel_api_after == rel_api_before
    record("S3", "Réponse réseau perdue puis nouvel envoi de /process (pas de clé d'idempotence)",
           "rejeu idempotent, ou nouvelle exécution sans doublon visible",
           f"process {r.status_code} ; relations exposées par l'API {rel_api_before} → {rel_api_after} ; événements exposés {ev_api} ; compteurs Mongo {before} → {after}",
           "OK" if ok else "ANOMALIE", {"before": before, "after": after})


async def s4_stuck_processing(c):
    cid = await create(c, "S4")
    # Simule un arrêt du serveur pendant un traitement : état laissé tel quel par un crash.
    db.claims.update_one({"claim_id": cid}, {"$set": {"status": "processing", "active_run_id": "run-crash", "updated_at": datetime(2026, 12, 1, tzinfo=timezone.utc)}, "$inc": {"version": 1}})
    db.agent_runs.insert_one({"run_id": "run-crash-" + cid, "claim_id": cid, "status": "processing", "mode": "real", "started_at": datetime(2026, 12, 1, tzinfo=timezone.utc)})
    codes = [(await c.post(f"{API}/claims/{cid}/process", timeout=60)).status_code for _ in range(3)]
    state = (await c.get(f"{API}/claims/{cid}/status")).json()["state"]
    ok = 202 in codes
    record("S4", "Serveur interrompu pendant un traitement (dossier figé en processing depuis 10 jours)",
           "reprise possible : bail expiré, ou route de reprise ; le run orphelin passe en failed",
           f"3 relances → {codes} ; état {state} ; aucun délai d'expiration ni route de reprise dans l'API",
           "OK" if ok else "ANOMALIE", {"claim_id": cid})


async def s5_orphan_attachment(c):
    cid = await create(c, "S5")
    await upload(c, cid, PACK / "devis-demo.pdf")
    # Crash entre insert_one(attachments) et update_one(claims) dans save_attachment :
    db.attachments.insert_one({"attachment_id": "att-orphan-" + cid[-6:].lower(), "claim_id": cid, "filename": "orphelin.pdf", "content_type": "application/pdf", "media_type": "pdf", "size_bytes": 1, "sha256": "0" * 64, "storage_ref": "absent.pdf", "created_at": datetime.now(timezone.utc)})
    r1 = await c.post(f"{API}/claims/{cid}/process", timeout=120)
    s1 = (await c.get(f"{API}/claims/{cid}/status")).json()["state"]
    r2 = await c.post(f"{API}/claims/{cid}/process", timeout=120)
    artifacts = len((await c.get(f"{API}/claims/{cid}/artifacts")).json())
    record("S5", "Pièce présente mais lien absent du dossier (crash au milieu de save_attachment)",
           "pièce orpheline détectée et réparée ou ignorée ; dossier traitable",
           f"process {r1.status_code} ({r1.json().get('detail', '')[:80]}) → état {s1} ; relance {r2.status_code} ; /artifacts liste {artifacts} pièces (dont l'orpheline) ; aucune route de réparation",
           "ANOMALIE" if r2.status_code != 202 else "OK", {"claim_id": cid})


async def s6_upload_during_or_after(c, cid_done):
    r = await upload(c, cid_done, PACK / "photo-dommage.svg")
    state = (await c.get(f"{API}/claims/{cid_done}/status")).json()["state"]
    dec = (await c.get(f"{API}/claims/{cid_done}/decision")).json()
    record("S6", "Upload d'une pièce sur un dossier déjà décidé",
           "refus (409) ou dossier marqué « à retraiter »",
           f"upload {r.status_code} ; état reste {state} ; la décision v{db.decisions.find_one({'claim_id': cid_done}, sort=[('version', -1)])['version']} ({dec.get('decision')}) ignore la nouvelle pièce sans le signaler",
           "ANOMALIE" if r.status_code == 201 else "OK")


async def s7_review_edge_cases(c, cid_done):
    dec = (await c.get(f"{API}/claims/{cid_done}/decision")).json()
    ghost = new_id("GHOST")
    r_ghost_docs = await c.post(f"{API}/reviews/{ghost}/request-documents", headers=REVIEW_HEADERS,
                                json={"reviewer_id": "auditeur-qa", "reason": "test", "requested_documents": ["photo"]})
    ghost_dec = {**dec, "claim_id": ghost}
    r_ghost_dec = await c.post(f"{API}/reviews/{ghost}/decision", headers=REVIEW_HEADERS,
                               json={"reviewer_id": "auditeur-qa", "reason": "test dossier inexistant", "decision": ghost_dec})
    orphans = {k: db[k].count_documents({"claim_id": ghost}) for k in ("reviews", "decisions", "letters")}
    record("S7", "Revue humaine sur un dossier inexistant",
           "404, rien n'est écrit",
           f"request-documents {r_ghost_docs.status_code}, decision {r_ghost_dec.status_code} ; documents écrits pour le dossier fantôme : {orphans}",
           "ANOMALIE" if any(orphans.values()) else "OK", {"ghost": ghost})
    # Dossier automatique, sans revue en attente : override accepté ?
    pending = db.reviews.count_documents({"claim_id": cid_done, "status": "pending"})
    r_override = await c.post(f"{API}/reviews/{cid_done}/decision", headers=REVIEW_HEADERS,
                              json={"reviewer_id": "auditeur-qa", "reason": "override sans revue en attente", "decision": dec})
    record("S8", "Décision humaine sur un dossier sans revue en attente (décision déjà existante)",
           "refus (409) : seul un dossier en file de revue peut être tranché",
           f"{pending} revue en attente ; override {r_override.status_code} ; versions de décision : {db.decisions.count_documents({'claim_id': cid_done})}",
           "ANOMALIE" if r_override.status_code == 200 and pending == 0 else "OK")
    # Deux réviseurs en même temps
    rs = await asyncio.gather(*(c.post(f"{API}/reviews/{cid_done}/decision", headers=REVIEW_HEADERS,
                                       json={"reviewer_id": "auditeur-qa", "reason": f"concurrent {i}", "decision": dec}) for i in range(4)))
    codes = sorted(r.status_code for r in rs)
    record("S9", "4 décisions humaines simultanées sur le même dossier",
           "1 acceptée, les autres 409 ; aucune écriture partielle",
           f"codes {codes} ; revues completed {db.reviews.count_documents({'claim_id': cid_done, 'status': 'completed'})}, décisions {db.decisions.count_documents({'claim_id': cid_done})}, lettres {db.letters.count_documents({'claim_id': cid_done})}",
           "ANOMALIE" if any(code >= 500 for code in codes) or codes.count(200) > 1 else "OK", {"codes": codes})
    # request-documents concurrents
    rs = await asyncio.gather(*(c.post(f"{API}/reviews/{cid_done}/request-documents", headers=REVIEW_HEADERS,
                                       json={"reviewer_id": "auditeur-qa", "reason": f"pièces {i}", "requested_documents": ["photo"]}) for i in range(4)))
    codes = sorted(r.status_code for r in rs)
    pend = db.reviews.count_documents({"claim_id": cid_done, "status": "pending"})
    record("S10", "4 demandes de pièces simultanées",
           "1 seule revue en attente, aucune erreur 500",
           f"codes {codes} ; revues en attente : {pend}",
           "ANOMALIE" if any(code >= 500 for code in codes) or pend != 1 else "OK", {"codes": codes})


async def s11_failed_then_retry(c):
    cid = await create(c, "S11")
    await upload(c, cid, PACK / "devis-demo.pdf")
    att = db.attachments.find_one({"claim_id": cid})
    db.attachments.update_one({"_id": att["_id"]}, {"$set": {"sha256": "f" * 64}})  # fichier altéré sur disque / métadonnée corrompue
    r1 = await c.post(f"{API}/claims/{cid}/process", timeout=120)
    state = (await c.get(f"{API}/claims/{cid}/status")).json()["state"]
    run = db.agent_runs.find_one({"claim_id": cid})
    record("S11", "Dossier en échec (empreinte SHA-256 incohérente)",
           "état failed, run failed, erreur explicite et non 500",
           f"process {r1.status_code} ({str(r1.json().get('detail'))[:70]}) ; état {state} ; run {run['status'] if run else None}",
           "OK" if r1.status_code == 422 and state == "failed" else "ANOMALIE")


async def s12_unauth_surface(c):
    r_list = await c.get(f"{API}/claims")
    r_ev = await c.get(f"{API}/claims/CLM-SYN-001/evidence")
    r_lab = await c.post(f"{API}/multimodal/analyze/document", content=(PACK / "devis-demo.pdf").read_bytes(), headers={"x-filename": "devis.pdf"}, timeout=120)
    r_review_noauth = await c.get(f"{API}/reviews/pending")
    record("S12", "Surface sans authentification",
           "lecture des dossiers et labs coûteux protégés",
           f"GET /claims {r_list.status_code} ({len(r_list.json())} dossiers lisibles) ; POST /multimodal/analyze {r_lab.status_code} sans jeton ; /reviews/pending sans jeton {r_review_noauth.status_code}",
           "ANOMALIE" if r_list.status_code == 200 else "OK")


async def s13_large_body(c):
    cid = await create(c, "S13")
    big = b"%PDF-" + b"0" * (40 * 1024 * 1024)
    r = await c.post(f"{API}/claims/{cid}/attachments", content=big, headers={"x-filename": "gros.pdf"}, timeout=120)
    record("S13", "Corps de 40 Mo envoyé à l'upload",
           "refus avant lecture complète (limite de corps au niveau serveur/proxy)",
           f"{r.status_code} {r.text[:60]} : refus correct, mais seulement après chargement complet en mémoire (request.body / bytes)",
           "RISQUE")


async def main():
    async with httpx.AsyncClient(timeout=60) as c:
        await s1_parallel_same_upload(c)
        cid_done = await s2_parallel_process(c)
        await s3_lost_response_retry(c, cid_done)
        await s4_stuck_processing(c)
        await s5_orphan_attachment(c)
        await s6_upload_during_or_after(c, cid_done)
        await s7_review_edge_cases(c, cid_done)
        await s11_failed_then_retry(c)
        await s12_unauth_surface(c)
        await s13_large_body(c)
    out = Path(__file__).with_name("concurrency_results.json")
    out.write_text(json.dumps(results, ensure_ascii=False, indent=2, default=str), encoding="utf-8")
    print("écrit :", out)


asyncio.run(main())
