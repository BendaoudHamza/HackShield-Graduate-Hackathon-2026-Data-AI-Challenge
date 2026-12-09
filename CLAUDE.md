# Extraction and UI handoff

Read AGENTS.md for ownership and docs/INTERFACES.md for the shared contract. Develop each adapter against the ExtractionRequest → ExtractionResult protocol. Use fixtures/ to exercise success and degraded states before a Gemini key or attachment pipeline is available. Adapter tests belong beside backend/extractors/. Coordinate backend changes with its owner.

Start the UI against the evidence endpoint or load the same synthetic snapshot locally. Distinguish a missing observation from a negative observation. Display source references and confidence alongside findings. Present fraud signals as reasons for review. The foundation has no decision approval action yet.
