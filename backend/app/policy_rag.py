from .llm import ask


def select_excerpt(result):
    allowed = {item["evidence_id"] for item in result["matched_clauses"]}
    passages = {item["evidence_id"]: item["claim"] for item in result["evidence_store"]["evidences"]
                if item["evidence_id"] in allowed}
    output = ask(
        'Select one supporting policy passage. Return JSON {"evidence_id": "...", "quote": "..."}. '
        "Return the entire passage verbatim. Use only the supplied IDs and do not rewrite the decision.",
        {"decision": result["decision"], "passages": passages},
        {"type": "object", "properties": {"evidence_id": {"type": "string", "enum": sorted(passages)},
                                         "quote": {"type": "string"}},
         "required": ["evidence_id", "quote"], "additionalProperties": False},
    )
    if not output:
        return None
    ref, quote = output.get("evidence_id"), output.get("quote")
    if isinstance(ref, str) and isinstance(quote, str) and passages.get(ref) == quote:
        return {"text": result["explanation"] + " Policy excerpt: " + quote, "evidence_ids": [ref]}
    return None
