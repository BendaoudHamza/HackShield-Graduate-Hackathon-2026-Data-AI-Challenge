"""Client chat assistant: fills the same claim draft as the web form, one question at a time.

Deterministic first: rule-based parsers (`parse`), a slot-filling conversation (`flow`) and, only
when the LLM setting is on and Ollama answers, an optional extraction helper (`extract`). The chat
never decides anything and never submits: the client checks the draft and sends it through the
same submission endpoint and pipeline as the form.
"""
