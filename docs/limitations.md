# Limitations

Known limits of the prototype. This list is updated as modules are delivered.

- **Synthetic data**: the 4 reference cases and the 62 generated cases (dev 22, hidden 40) follow the authors' assumptions. Performance on real claims is unknown.
- **Evaluation labels and rules share one reading of the contract**: the evaluation shows that the documented rules are applied consistently on unseen variations, not that the rules are right. The hidden split is reported blind (92.5 % exact match) and after one fix (100 %).
- **LLM-on evaluation run on demand**: the reported runs are in deterministic mode; the LLM run costs API calls and its quality is not part of the frozen results.
- **Auto domain only**, French-language contract and documents.
- **Image model**: trained on VehiDE photos. Accuracy can drop on other camera angles, lighting or vehicle types. The SVG pictures of the sample claim are illustrations, not real photos.
- **No OCR**: scanned PDFs are not read.
- **Contract retrieval in BM25-only mode**: small margins on plain collisions, no understanding of negation, and almost no match between French claims and the English contract. Hybrid mode (`ml` extra) reduces these issues; a multilingual bge model is needed for French.
- **LLM dependence**: quality and cost depend on the OpenRouter model chosen. The deterministic fallback is more conservative (more human reviews).
- **Cost figures** are estimates from LiteLLM's pricing table.
- **Single-machine deployment**: SQLite, in-process asyncio, no authentication. Not production-ready. Claims are processed inside the HTTP request (no job queue), and uploaded files in `var/uploads/` are never cleaned up automatically.
- **Rule-based arbiter tied to the kit's contract**: it knows clauses C-01 to C-05. With another contract the LLM arbiter adapts, but its disagreements with the rules go to human review.
- **Fraud score** is rule-based and explainable but not calibrated on real fraud data. Weights and thresholds are expert choices, fixed before the hidden evaluation.
- **Consistency checks** cover amounts, dates, document relevance (bodywork vs mechanical, keyword-based) and images without damage. They do not compare damage locations semantically (for example "front impact" vs a rear-bumper estimate).
