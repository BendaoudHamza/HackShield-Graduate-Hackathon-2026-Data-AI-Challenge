import re
from collections import defaultdict

from sqlalchemy import func, select, tuple_
from sqlalchemy.orm import Session
from sqlalchemy.dialects.postgresql import insert
from extractors.vision import evidence_id as vision_id, DUPLICATE_MAX_DISTANCE, hamming

from ..db import Attachment, HistoryFact, Snapshot
from ..models import EvidenceStore, Model
from .rules import HistoricalRef, day, facts, finding, identifier


class Link(Model):
    claim_id: str
    kind: str
    current_id: str
    prior_id: str
    similarity: float | None = None


def index_pending(db: Session):
    pending = db.scalars(
        select(Snapshot)
        .where(Snapshot.history_indexed.is_(False))
        .order_by(Snapshot.claim_id)
        .with_for_update()
    )
    for row in pending:
        store = EvidenceStore.model_validate(row.payload)
        keys = {}

        def add(ev, kind, value):
            if value:
                keys[ev.evidence_id, kind] = value

        for kind in ("vehicle_registration", "vehicle_vin"):
            for ev, value in facts(store, {kind}, {"form", "pdf"}):
                key = identifier(value)
                if key and (kind != "vehicle_vin" or re.fullmatch(r"[A-HJ-NPR-Z0-9]{17}", key)):
                    add(ev, kind, key)
        for ev, value in facts(store, {"incident_date"}, {"form"}):
            parsed = day(value)
            if parsed:
                add(ev, "incident_date", parsed.isoformat())
        for ev, value in facts(store, {"image_hash", "duplicate_image_match"}, {"image"}):
            # Consume producer fingerprints only. A boolean match or an unverified claim pointer is insufficient.
            if isinstance(value, dict) and isinstance(value.get("sha256"), str) and re.fullmatch(r"[A-Fa-f0-9]{64}", value["sha256"]):
                add(ev, "image_hash", "sha256:" + value["sha256"].lower())
                continue
            hash_value = value.get("hash") if isinstance(value, dict) else value
            if isinstance(hash_value, str) and re.fullmatch(r"[a-fA-F0-9]{16,128}", hash_value):
                algorithm = (
                    value.get("algorithm", "unspecified")
                    if isinstance(value, dict)
                    else ev.attributes.get("algorithm", "unspecified")
                )
                add(ev, "image_hash", str(algorithm)[:80] + ":" + hash_value.lower())
        for ev, _ in facts(store, {"repair_amount_eur", "amount_eur"}, {"pdf"}):
            asset = ev.source_ref.partition("#")[0]
            hashes = set(
                db.scalars(
                    select(func.encode(func.sha256(Attachment.content), "hex")).where(
                        Attachment.claim_id == store.claim_id,
                        Attachment.filename == asset,
                        Attachment.source_type == "pdf",
                    )
                )
            )
            if len(hashes) == 1:
                add(ev, "estimate_hash", hashes.pop())
            elif not hashes:
                sha = ev.attributes.get("document_sha256")
                if isinstance(sha, str) and re.fullmatch(r"[a-fA-F0-9]{64}", sha):
                    add(ev, "estimate_hash", sha.lower())
        if keys:
            db.execute(insert(HistoryFact).values([
                dict(claim_id=store.claim_id, evidence_id=eid, kind=kind, value=value)
                for (eid, kind), value in keys.items()
            ]).on_conflict_do_nothing())
        row.history_indexed = True
    db.flush()


def unique_day(rows):
    dates = {day(r.value) for r in rows if r.kind == "incident_date"}
    return dates.pop() if len(dates) == 1 else None


def history(db: Session, store, cfg):
    index_pending(db)
    current = db.get(Snapshot, store.claim_id)
    keys = db.scalars(select(HistoryFact).where(HistoryFact.claim_id == store.claim_id)).all()
    lookup = defaultdict(list)
    for key in keys:
        if key.kind != "incident_date":
            lookup[key.kind, key.value].append(key.evidence_id)
    producer_links = []
    for ev, value in facts(store, {"duplicate_image_match"}, {"image"}):
        if not isinstance(value, dict):
            continue
        cid, eid, confidence = value.get("claim_id"), value.get("evidence_id"), value.get("similarity")
        native = "matched_asset_id" in value or "asset_id" in value
        if native:
            asset_id = value.get("matched_asset_id", value.get("asset_id"))
            asset = db.get(Attachment, asset_id) if isinstance(asset_id, str) else None
            distance = value.get("hamming_distance")
            if (asset is None or asset.claim_id != value.get("matched_claim_id", cid) or asset.source_type != "image"
                    or type(distance) is not int or not 0 <= distance <= DUPLICATE_MAX_DISTANCE):
                continue
            expected_id = vision_id(asset.asset_id, "image_hash")
            if "asset_id" in value and (eid != expected_id or cid != asset.claim_id):
                continue
            cid, eid, confidence = asset.claim_id, expected_id, 1 - distance / 64
        if (
            not isinstance(cid, str)
            or not isinstance(eid, str)
            or type(confidence) not in (int, float)
            or not 0 <= confidence <= 1
        ):
            continue
        prior = db.get(Snapshot, cid)
        if (
            prior is None
            or current.publication_order is None
            or prior.publication_order is None
            or prior.publication_order >= current.publication_order
        ):
            continue
        earlier = EvidenceStore.model_validate(prior.payload)
        try:
            (matched,) = earlier.resolve([eid])
        except ValueError:
            continue
        if native:
            current_asset = ev.attributes.get("asset_id")
            if not isinstance(current_asset,str):
                continue
            hashes = [v for e,v in facts(store,{"image_hash"},{"image"}) if e.evidence_id==vision_id(current_asset,"image_hash")]
            other = matched.attributes.get("value")
            if len(hashes)!=1 or not isinstance(hashes[0],dict) or not isinstance(other,dict):
                continue
            left,right = hashes[0],other
            equal = bool(left.get("sha256")) and left["sha256"] == right.get("sha256")
            pair = [left.get("dhash"),right.get("dhash")]
            actual = 0 if equal else hamming(*pair) if all(isinstance(x,str) and re.fullmatch(r"[a-fA-F0-9]{16}",x) for x in pair) else None
            if actual != distance or value.get("exact") is not equal:
                continue
        if matched.source_type == "image" and matched.source_ref and (not native or matched.source_ref == asset.filename):
            producer_links.append(
                Link(
                    claim_id=cid,
                    kind="reported_image_match",
                    current_id=ev.evidence_id,
                    prior_id=eid,
                    similarity=confidence,
                )
            )
    if not lookup:
        return producer_links, [], len(producer_links)
    matches = db.execute(
        select(HistoryFact, Snapshot.publication_order)
        .join(Snapshot)
        .where(
            HistoryFact.claim_id != store.claim_id,
            tuple_(HistoryFact.kind, HistoryFact.value).in_(list(lookup)),
        )
        .order_by(HistoryFact.claim_id, HistoryFact.kind, HistoryFact.evidence_id)
    ).all()
    by_claim = defaultdict(list)
    today = unique_day(keys)
    candidates = {m.claim_id for m, _ in matches}
    dates = defaultdict(list)
    if candidates:
        for d in db.scalars(
            select(HistoryFact).where(
                HistoryFact.kind == "incident_date", HistoryFact.claim_id.in_(candidates)
            )
        ):
            dates[d.claim_id].append(d)
    for m, order in matches:
        prior = unique_day(dates[m.claim_id])
        if today and prior and prior > today:
            continue
        if order is None or current.publication_order is None:
            if not today or not prior or prior >= today:
                continue
        elif order >= current.publication_order:
            continue
        for eid in lookup[m.kind, m.value]:
            by_claim[m.claim_id].append(
                Link(claim_id=m.claim_id, kind=m.kind, current_id=eid, prior_id=m.evidence_id)
            )
    findings = []
    frequent = defaultdict(list)
    links = list(producer_links)
    for cid, group in by_claim.items():
        prior = unique_day(dates[cid])
        vehicle = [l for l in group if l.kind in {"vehicle_vin", "vehicle_registration"}]
        if vehicle and prior and today:
            same_event = prior == today
            date_links = [
                Link(claim_id=cid, kind="incident_date", current_id=k.evidence_id, prior_id=d.evidence_id)
                for k in keys
                if k.kind == "incident_date"
                for d in dates[cid]
            ]
            if 0 <= (today - prior).days <= cfg.window_days:
                for link in vehicle:
                    frequent[link.current_id].extend([link, *date_links])
            reused = [l for l in group if l.kind == "estimate_hash"]
            if same_event and reused:
                support = [*vehicle, *reused, *date_links]
                findings.append(
                    historical_finding(
                        store,
                        "potential_duplicate",
                        support,
                        "Another claim cites the same vehicle, incident date and estimate contents. Check whether this is a resubmission.",
                    )
                )
            group = [*group, *date_links]
        links.extend(group)
    for support in frequent.values():
        n = len({l.claim_id for l in support})
        if n >= cfg.frequency_prior:
            findings.append(
                historical_finding(
                    store,
                    "unusual_frequency",
                    support,
                    f"{n} prior claims with the same vehicle identifier fall within {cfg.window_days} days.",
                )
            )
    return links, findings, len(lookup) + len(producer_links)


def historical_finding(store, kind, links, description):
    refs = sorted({(l.claim_id, l.prior_id) for l in links})
    return finding(
        store,
        kind,
        [l.current_id for l in links],
        description,
        [HistoricalRef(claim_id=c, evidence_id=e) for c, e in refs],
    )
