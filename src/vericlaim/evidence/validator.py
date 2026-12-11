from __future__ import annotations
import re

def validate_citations(answer: dict, chunks: list[dict]) -> dict:
    by_clause={c.get("clause_id"):c for c in chunks if c.get("clause_id")}
    checked=[]; errors=[]
    for citation in answer.get("citations",[]):
        cid=citation.get("clause_id"); quote=(citation.get("quote") or "").strip()
        source=by_clause.get(cid)
        valid=bool(source and quote and quote.casefold() in source["text"].casefold())
        checked.append({**citation,"valid":valid,"source_ref":source["source_ref"] if source else None})
        if not valid: errors.append(f"Invalid citation: clause={cid!r}; quote must be an exact substring of the source clause")
    if answer.get("decision") not in {"covered","not_covered","undetermined"}: errors.append("Invalid decision enum")
    if answer.get("decision")!="undetermined" and not checked: errors.append("A non-abstaining decision requires at least one citation")
    return {"valid":not errors,"citations":checked,"errors":errors}
