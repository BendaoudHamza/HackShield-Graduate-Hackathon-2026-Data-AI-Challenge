"""Point d'entree : python -m vericlaim [--no-dense] [--no-write]

Execute les 4 dossiers synthetiques de bout en bout et ecrit les resultats dans results/.
"""
from evaluation.run_synthetic import main

if __name__ == "__main__":
    raise SystemExit(main())
