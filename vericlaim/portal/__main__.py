"""Lance le portail : python -m vericlaim.portal [--port 8000] [--no-dense]"""
import argparse
import os

import uvicorn

if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=8000)
    ap.add_argument("--no-dense", action="store_true", help="recherche contrat en BM25 seul")
    args = ap.parse_args()
    if args.no_dense:
        os.environ["VERICLAIM_DENSE"] = "0"
    print(f"Portail : http://127.0.0.1:{args.port}   |   Tableau de bord : http://127.0.0.1:{args.port}/dashboard")
    uvicorn.run("vericlaim.portal.app:app", host="127.0.0.1", port=args.port)
