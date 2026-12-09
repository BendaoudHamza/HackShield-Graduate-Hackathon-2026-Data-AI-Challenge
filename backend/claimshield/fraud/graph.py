from typing import Literal

from pydantic import JsonValue

from ..models import Model
from .rules import digest, facts, identifier


class Position(Model):
    x: int
    y: int


class Node(Model):
    id: str
    type: Literal["default"]
    position: Position
    data: dict[str, JsonValue]


class Edge(Model):
    id: str
    source: str
    target: str
    label: Literal["supports", "contradicts", "references", "matches", "potential_duplicate"]
    data: dict[str, str]


class InvestigationGraph(Model):
    claim_id: str
    nodes: list[Node]
    edges: list[Edge]


def investigation_graph(store, signals, links, prior_stores, clause):
    nodes, edges = {}, {}

    def node(kind, key, label, **data):
        nid = kind + "-" + digest(*key)[:24]
        if nid not in nodes:
            nodes[nid] = {
                "id": nid,
                "type": "default",
                "position": {"x": 0, "y": 0},
                "data": {"kind": kind, "label": label, **data},
            }
        return nid

    def edge(source, target, kind, basis):
        eid = digest(source, target, kind)[:24]
        edges[eid] = {
            "id": eid,
            "source": source,
            "target": target,
            "label": kind,
            "data": {"kind": kind, "basis": basis},
        }

    main = node("claim", [store.claim_id], store.claim_id, claim_id=store.claim_id)

    def evidence(cid, e):
        return node(
            "evidence",
            [cid, e.evidence_id],
            e.claim,
            claim_id=cid,
            evidence_id=e.evidence_id,
            source_ref=e.source_ref,
        )

    for e in store.evidences:
        n = evidence(store.claim_id, e)
        edge(main, n, "references", "Observation belongs to this published claim snapshot.")
        if e.source_type == "contract" and e.attributes.get("field") == "policy_clause":
            # policy_for has checked the clause text, policy version and source locator against PostgreSQL.
            v = e.attributes["value"]
            c = node(
                "policy_clause",
                [v["contract_version"], v["clause_id"]],
                v["clause_id"],
                source_ref=e.source_ref,
                text=v["text"],
            )
            edge(n, c, "references", "Clause citation validated against the indexed policy.")
        if e.source_ref:
            asset = e.source_ref.partition("#")[0]
            doc = node("document", [store.claim_id, e.source_type, asset], asset, modality=e.source_type)
            edge(n, doc, "references", e.source_ref)
    for ev, value in facts(store, {"vehicle_registration", "vehicle_vin"}, {"pdf", "form"}):
        normalized = identifier(value)
        if normalized:
            field = ev.attributes.get("field") or next(
                k for k in ("vehicle_vin", "vehicle_registration") if k in ev.attributes
            )
            vehicle = node("vehicle_identifier", [field, normalized], f"{field} …{normalized[-4:]}")
            edge(
                evidence(store.claim_id, ev),
                vehicle,
                "references",
                "Normalized identifier in the source observation.",
            )
    history_nodes = {}
    for link in links:
        prior = prior_stores[link.claim_id]
        old = prior.resolve([link.prior_id])[0]
        new = store.resolve([link.current_id])[0]
        h = node("historical_claim", [prior.claim_id], prior.claim_id, claim_id=prior.claim_id)
        history_nodes[prior.claim_id] = h
        old_node = evidence(prior.claim_id, old)
        edge(h, old_node, "references", "Observation belongs to the linked historical claim.")
        relation = "matches" if link.kind != "incident_date" else "references"
        if link.kind == "reported_image_match":
            basis = f"Producer-reported fingerprint similarity {link.similarity:.4f}; both image references resolved."
        elif link.similarity is not None:
            basis = f"Model-scoped narrative cosine similarity {link.similarity:.4f}; contextual lead only."
        elif relation == "matches":
            basis = f"Matching normalized {link.kind}."
        else:
            basis = "Incident dates used to compare the two losses."
        edge(evidence(store.claim_id, new), old_node, relation, basis)
    clause_node = None
    if clause:
        clause_node = node(
            "policy_clause",
            [clause.contract_version, clause.clause_id],
            clause.clause_id,
            source_ref=clause.source_ref,
            text=clause.content,
        )
        edge(main, clause_node, "references", "Review clause from the policy identified by form evidence.")
    for f in signals:
        n = node(
            "fraud_indicator",
            [store.claim_id, f.signal_id],
            f.type,
            signal_id=f.signal_id,
            description=f.description,
            recommended_action=f.recommended_action,
        )
        edge(n, main, "references", "Review indicator for this claim.")
        supporting = store.resolve(f.evidence_ids)
        for e in supporting:
            edge(evidence(store.claim_id, e), n, "supports", f.description)
        if f.group != "history" and len(supporting) == 2:
            edge(
                evidence(store.claim_id, supporting[0]),
                evidence(store.claim_id, supporting[1]),
                "contradicts",
                f.description,
            )
        for ref in f.historical_evidence:
            old = prior_stores[ref.claim_id].resolve([ref.evidence_id])[0]
            edge(evidence(ref.claim_id, old), n, "supports", f.description)
            if f.type == "potential_duplicate":
                edge(main, history_nodes[ref.claim_id], "potential_duplicate", f.description)
        if clause_node:
            edge(n, clause_node, "references", "Applicable contract review provision.")
    columns = {}
    for n in nodes.values():
        kind = n["data"]["kind"]
        column = [
            "claim",
            "evidence",
            "document",
            "vehicle_identifier",
            "fraud_indicator",
            "historical_claim",
            "policy_clause",
        ].index(kind)
        n["position"] = {"x": column * 280, "y": columns.get(column, 0) * 100}
        columns[column] = columns.get(column, 0) + 1
    return {"claim_id": store.claim_id, "nodes": list(nodes.values()), "edges": list(edges.values())}
