from .workflow import run_document_workflow


class Orchestrator:
    """Deterministic orchestration; specialist agents do not call each other."""

    def run(self, claim_path, contract_path=None, question=None, output_dir=None, *,
            policies_path=None, use_llm=True):
        return run_document_workflow(claim_path, contract_path, question, output_dir,
                                     policies_path=policies_path, use_llm=use_llm)
