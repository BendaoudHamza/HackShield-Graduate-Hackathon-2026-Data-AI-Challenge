# Results

`evaluation.json` contains the current key-free synthetic results.
`example-decision.json` captures CLM-SYN-001 and its evidence, citations
and payout. Reproduce both with `python -m backend.evaluate` from the root
after installing `backend/requirements-eval.txt`. Timing is backend
processing time, excluding browser and multipart decoding overhead.
`legacy-provider-evaluation.json` describes the earlier Gemini/Groq demo
and is a separate protocol. Its reported costs do not apply to Compose.

`qwen-evaluation.json` records five live optional-model cases, including
suggestions rejected by Python. Reproduce with
`VERICLAIM_OLLAMA_MODEL=qwen2.5:1.5b python -m backend.evaluate_qwen`
after starting local Ollama and pulling the model.
