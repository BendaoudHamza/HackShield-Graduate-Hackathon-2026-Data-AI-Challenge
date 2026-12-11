from __future__ import annotations
from pathlib import Path
import re, hashlib

CLAUSE_RE=re.compile(r"(?m)^##\s+Clause\s+(C-\d+)\s+-\s+(.+?)\s*$")

def chunk_contract(path: str|Path) -> list[dict]:
    p=Path(path); text=p.read_text(encoding="utf-8")
    matches=list(CLAUSE_RE.finditer(text)); chunks=[]
    for i,m in enumerate(matches):
        start=m.start(); end=matches[i+1].start() if i+1<len(matches) else len(text)
        body=text[start:end].strip(); clause_id=m.group(1); title=m.group(2).strip()
        digest=hashlib.sha256(body.encode()).hexdigest()[:12]
        chunks.append({"chunk_id":f"{clause_id.lower()}-{digest}","document":p.name,"document_ref":str(p).replace('\\','/'),"clause_id":clause_id,"title":title,"text":body,"start_char":start,"end_char":end,"source_ref":f"{p.name}#{clause_id}","metadata":{"domain":"auto","section":"contract_clause","synthetic":True}})
    if not chunks and text.strip():
        chunks=[{"chunk_id":"contract-intro","document":p.name,"document_ref":str(p),"clause_id":None,"title":"Unstructured contract text","text":text,"start_char":0,"end_char":len(text),"source_ref":f"{p.name}#document","metadata":{"domain":"auto","section":"document","synthetic":True}}]
    return chunks


class ContractReasoner:
    def run(self, question: str, chunks: list[dict], policy_facts=None, use_llm=True):
        from vericlaim.intelligence.embeddings import HybridRetriever
        from vericlaim.intelligence.rag import generate_answer
        hits=HybridRetriever(chunks).search(question, k=5)
        return generate_answer(question,hits,policy_facts=policy_facts,use_llm=use_llm), hits
