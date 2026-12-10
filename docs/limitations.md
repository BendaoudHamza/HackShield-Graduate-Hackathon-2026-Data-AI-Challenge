# Limitations

Known limits of the prototype. This list is updated as modules are delivered.

- **Synthetic data**: the 4 reference cases and ~40 generated cases follow the authors' assumptions. Performance on real claims is unknown.
- **Auto domain only**, French-language contract and documents.
- **Image model**: trained on VehiDE photos. Accuracy can drop on other camera angles, lighting or vehicle types. The SVG pictures of the sample claim are illustrations, not real photos.
- **No OCR**: scanned PDFs are not read.
- **Contract retrieval in BM25-only mode**: small margins on plain collisions, no understanding of negation, and almost no match between French claims and the English contract. Hybrid mode (`ml` extra) reduces these issues; a multilingual bge model is needed for French.
- **LLM dependence**: quality and cost depend on the OpenRouter model chosen. The deterministic fallback is more conservative (more human reviews).
- **Cost figures** are estimates from LiteLLM's pricing table.
- **Single-machine deployment**: SQLite, in-process asyncio, no authentication. Not production-ready.
- **Fraud score** is rule-based and explainable but not calibrated on real fraud data. Weights and thresholds are expert choices, fixed before the hidden evaluation.
- **Consistency checks** cover amounts, dates, document relevance (bodywork vs mechanical, keyword-based) and images without damage. They do not compare damage locations semantically (for example "front impact" vs a rear-bumper estimate).
