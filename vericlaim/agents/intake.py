"""Etape 1 - Reception et validation du dossier (F1).

Entree : un dossier brut (claims.json) et sa police (policies.json).
Sortie : un objet Claim valide, ou l'etat d'erreur `invalid_input`
(champ manquant, piece absente, type de fichier non supporte).
"""
SUPPORTED_EXTENSIONS = {".svg", ".png", ".jpg", ".jpeg", ".txt", ".pdf"}

# A implementer : validate_claim(raw: dict, base_dir: Path) -> tuple[Claim | None, list[ErrorState]]
