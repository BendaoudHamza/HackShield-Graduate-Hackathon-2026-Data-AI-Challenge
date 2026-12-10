"""Point d'entree en ligne de commande.

Exemples :
    python -m vericlaim data/sample-claim/claim.json
    python -m vericlaim data/synthetic-dataset/claims.json --policies data/synthetic-dataset/policies.json
    python -m vericlaim data/synthetic-dataset/claims.json --claim-id CLM-SYN-003 --show-store
"""

import argparse
import json
import sys
from pathlib import Path

from vericlaim.pipeline import process_claim


def _load_json(path: Path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as erreur:
        sys.exit(f"Impossible de lire {path} : {erreur}")


def main() -> None:
    parser = argparse.ArgumentParser(prog="vericlaim", description="Traite un dossier de sinistre auto.")
    parser.add_argument("fichier", help="dossier JSON (un objet ou une liste de dossiers)")
    parser.add_argument("--policies", help="fichier policies.json (par defaut : celui du meme dossier s'il existe)")
    parser.add_argument("--claim-id", help="ne traiter que ce dossier")
    parser.add_argument("--show-store", action="store_true", help="afficher aussi l'EvidenceStore")
    args = parser.parse_args()

    # Affichage des accents sous Windows
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")

    fichier = Path(args.fichier)
    contenu = _load_json(fichier)
    base_dir = fichier.resolve().parent

    policies = None
    if args.policies:
        policies = _load_json(Path(args.policies))
    elif (base_dir / "policies.json").is_file():
        policies = _load_json(base_dir / "policies.json")

    dossiers = contenu if isinstance(contenu, list) else [contenu]
    if args.claim_id:
        dossiers = [d for d in dossiers if isinstance(d, dict) and d.get("claim_id") == args.claim_id]
        if not dossiers:
            sys.exit(f"Dossier introuvable : {args.claim_id}")

    sorties = []
    for dossier in dossiers:
        decision, store = process_claim(dossier, base_dir, policies)
        if args.show_store:
            sorties.append({
                "decision": decision.model_dump(mode="json"),
                "evidence_store": store.model_dump(mode="json"),
            })
        else:
            sorties.append(decision.model_dump(mode="json"))

    resultat = sorties[0] if len(sorties) == 1 else sorties
    print(json.dumps(resultat, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
