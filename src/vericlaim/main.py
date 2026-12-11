import argparse, json
from .core.orchestrator import Orchestrator
def main():
    p=argparse.ArgumentParser(description="VeriClaim document pipeline")
    p.add_argument("--claim",required=True); p.add_argument("--contract"); p.add_argument("--question"); p.add_argument("--out",default="outputs/demo")
    a=p.parse_args(); print(json.dumps(Orchestrator().run(a.claim,a.contract,a.question,a.out),ensure_ascii=False,indent=2))
if __name__=="__main__": main()


def create_app():
    from fastapi import FastAPI
    from vericlaim.api.routes import router
    app=FastAPI(title="VeriClaim API")
    app.include_router(router)
    return app
