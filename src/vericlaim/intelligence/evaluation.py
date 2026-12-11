from __future__ import annotations
from collections import defaultdict

def retrieval_metrics(results: dict[str,list[dict]], relevant: dict[str,set[str]], k: int=5) -> dict:
    recalls=[]; precisions=[]; reciprocal=[]
    for qid,docs in results.items():
        rel=relevant.get(qid,set()); ranked=[d.get("clause_id") for d in docs[:k]]
        hits=[x for x in ranked if x in rel]
        recalls.append(len(set(hits))/len(rel) if rel else 1.0)
        precisions.append(len(hits)/k)
        ranks=[i+1 for i,x in enumerate(ranked) if x in rel]
        reciprocal.append(1/min(ranks) if ranks else 0.0)
    n=max(len(recalls),1)
    return {f"recall@{k}":sum(recalls)/n,f"precision@{k}":sum(precisions)/n,f"mrr@{k}":sum(reciprocal)/n,"queries":len(recalls)}

def citation_metrics(checks: list[dict]) -> dict:
    total=sum(len(x.get("citations",[])) for x in checks); valid=sum(sum(1 for c in x.get("citations",[]) if c.get("valid")) for x in checks)
    return {"citation_count":total,"valid_citation_count":valid,"citation_validity":valid/total if total else 0.0,"answer_count":len(checks)}
