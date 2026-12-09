"""Dossiers de sinistre construits a partir de VRAIES photos VehiDE.

But : mesurer la chaine complete (vision comprise) sur de vraies photos de vehicules
accidentes, et non sur des dessins. Le formulaire, la police et le devis sont generes ;
la photo est reelle. Les photos VehiDE restent locales : data/vehide-claims/ est ignore
par Git (seul ce script est publie).

Splits :
- dev  : photos du split TRAIN VehiDE, partie "tune" (meme coupe que le modele, graine 0) ;
         sert a verifier/corriger la chaine. Jamais utilisees pour apprendre les poids.
- test : photos du split officiel de VALIDATION VehiDE. Passage unique apres gel du code.

Scenarios et labels (derives du scenario et du contrat, jamais du pipeline) :
- covered_view        : photo endommagee, vue declaree coherente avec le devis
                        -> couvert, automatique (C-01, C-05)
- covered_no_view     : memes conditions, mais aucune vue declaree -> resultat ideal couvert /
                        automatique ; mesure ce que la vue declaree apporte
- fraud_zone_mismatch : vue declaree incompatible avec la zone du devis -> revue fraude (C-01, C-04)
- photo_no_damage     : zone saine de vehicule (decoupe sans dommage), vue coherente
                        -> revue humaine (C-03) ; la vue ne doit jamais "sauver" une photo sans dommage

La vue declaree est une information de l'assure (prise de vue guidee) : VehiDE ne fournit pas
le point de vue reel des photos, la vue est donc attribuee par le generateur.

Usage : python scripts/generate_vehide_claims.py
"""

from __future__ import annotations

import json
import random
import sys
from datetime import date, timedelta
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from vericlaim.vision_vehide import damage_mask, load_resized  # noqa: E402

VEHIDE = ROOT / "data" / "vehide"
OUT = ROOT / "data" / "vehide-claims"
SPLITS = {"dev": (11, 40), "test": (2027, 100)}
MIX = {"covered_view": 0.4, "covered_no_view": 0.2, "fraud_zone_mismatch": 0.2, "photo_no_damage": 0.2}

# vue declaree -> libelle de zone du devis compatible
VIEW_TO_ESTIMATE = {
    "front_left": "aile avant gauche", "front_right": "aile avant droite",
    "rear_left": "aile arriere gauche", "rear_right": "portiere arriere droite",
    "front": "pare-chocs avant", "rear": "pare-chocs arriere",
}
# vue declaree -> vue incompatible (aucune face ni aucun cote en commun avec la zone du devis)
CONTRADICTING_VIEW = {
    "front_left": "rear_right", "front_right": "rear_left", "rear_left": "front_right",
    "rear_right": "front_left", "front": "rear_left", "rear": "front_right",
}
DESCRIPTIONS = [
    "Choc sur {z} lors d'une manoeuvre de stationnement.",
    "Collision avec un autre vehicule a faible vitesse, dommage sur {z}.",
    "Un vehicule a heurte {z} au feu rouge.",
    "Accrochage dans un parking souterrain ({z}).",
]
ESTIMATE = """GARAGE FICTIF - DEVIS DE REPARATION
Reference : {ref}
Vehicule : modele fictif
Zone reparee : {zone}
Main d'oeuvre et pieces
Montant total TTC : {amount} EUR
Date du devis : {date}
"""


def photo_pool(split: str) -> tuple[list[str], dict, Path]:
    if split == "dev":
        annos = json.loads((VEHIDE / "0Train_via_annos.json").read_text("utf-8"))
        names = sorted(annos)
        random.Random(0).shuffle(names)
        names = names[:11621][int(0.85 * 11621):]          # partie "tune" de la coupe du modele
        return names, annos, VEHIDE / "image" / "image"
    annos = json.loads((VEHIDE / "0Val_via_annos.json").read_text("utf-8"))
    return sorted(annos), annos, VEHIDE / "validation" / "validation"


def clean_crop(img, scale, regions, rng):
    """Grande zone du vehicule sans dommage (moins de 2 % de pixels endommages)."""
    w, h = img.size
    mask = np.asarray(damage_mask(regions, (w, h), scale)) > 0
    for _ in range(60):
        bw, bh = int(w * rng.uniform(0.45, 0.6)), int(h * rng.uniform(0.45, 0.6))
        if min(bw, bh) < 256:
            return None
        x, y = rng.randint(0, w - bw), rng.randint(0, h - bh)
        if mask[y:y + bh, x:x + bw].mean() < 0.02:
            return img.crop((x, y, x + bw, y + bh))
    return None


def build(split: str) -> None:
    seed, n = SPLITS[split]
    rng = random.Random(seed)
    names, annos, img_dir = photo_pool(split)
    rng.shuffle(names)
    out = OUT / split
    out.mkdir(parents=True, exist_ok=True)
    tag = "VHD" if split == "dev" else "VHT"

    scenarios = [s for s, f in MIX.items() for _ in range(round(f * n))]
    rng.shuffle(scenarios)
    claims, policies, labels = [], [], []
    k = 0
    for i, scen in enumerate(scenarios, 1):
        cid = f"CLM-{tag}-{i:03d}"
        folder = out / cid
        folder.mkdir(exist_ok=True)
        # photo
        while True:
            name = names[k]
            k += 1
            try:
                img, scale = load_resized(img_dir / name)
            except Exception:
                continue
            if min(img.size) < 256:
                continue
            if scen == "photo_no_damage":
                crop = clean_crop(img, scale, annos[name]["regions"], rng)
                if crop is None:
                    continue
                crop.save(folder / "photo.jpg", quality=92)
            else:
                img.save(folder / "photo.jpg", quality=92)
            break

        view = rng.choice(list(VIEW_TO_ESTIMATE))
        zone_txt = VIEW_TO_ESTIMATE[view]
        declared_view = {"covered_view": view, "covered_no_view": None, "photo_no_damage": view,
                         "fraud_zone_mismatch": CONTRADICTING_VIEW[view]}[scen]
        inc = date(2026, 3, 1) + timedelta(days=rng.randint(0, 200))
        est_date = inc + timedelta(days=rng.randint(1, 5))
        amount = rng.randrange(600, 6000, 10)
        deductible = rng.choice([150, 300, 500, 750])
        (folder / "devis.txt").write_text(ESTIMATE.format(ref=f"DV-{tag}-{i:03d}", zone=zone_txt, amount=amount,
                                                          date=est_date.isoformat()), encoding="utf-8")
        photo = {"path": f"{cid}/photo.jpg", "type": "image/jpeg"}
        if declared_view:
            photo["view"] = declared_view
        claims.append({
            "claim_id": cid, "policy_id": f"POL-{tag}-{i:03d}",
            "declared_at": f"{(inc + timedelta(days=rng.randint(1, 3))).isoformat()}T10:00:00Z",
            "incident": {"date": inc.isoformat(), "type": "collision",
                         "description": rng.choice(DESCRIPTIONS).format(z=zone_txt)},
            "estimated_amount_eur": amount,
            "attachments": [photo, f"{cid}/devis.txt"], "reported_by": "policyholder",
            "photo_source": f"VehiDE {'train/tune' if split == 'dev' else 'validation'} : {name}",
        })
        policies.append({"policy_id": f"POL-{tag}-{i:03d}", "product": "auto-synthetic",
                         "effective_from": "2026-01-01", "effective_to": "2026-12-31",
                         "coverage": ["collision_damage"], "deductible_eur": deductible})
        exp = {"covered_view": ("covered", "automatic", ["C-01", "C-05"]),
               "covered_no_view": ("covered", "automatic", ["C-01", "C-05"]),
               "fraud_zone_mismatch": ("undetermined", "fraud_review", ["C-01", "C-04"]),
               "photo_no_damage": ("undetermined", "human_review", ["C-03"])}[scen]
        labels.append({
            "claim_id": cid, "scenario": scen, "expected_decision": exp[0], "expected_route": exp[1],
            "fraud_label": scen == "fraud_zone_mismatch", "required_citations": exp[2],
            "expected_eligible_eur": amount - deductible if exp[0] == "covered" else None,
            "truth": {"incident_type": "collision", "incident_type_given": True,
                      "estimate": {"amount_eur": amount, "date": est_date.isoformat()},
                      "images_damaged": {"photo.jpg": scen != "photo_no_damage"}, "document_format": "txt",
                      "declared_view": declared_view, "estimate_zone": zone_txt},
        })
    for fname, obj in (("claims.json", claims), ("policies.json", policies), ("labels.json", labels)):
        (out / fname).write_text(json.dumps(obj, indent=1, ensure_ascii=False), encoding="utf-8")
    print(f"{split} : {len(claims)} dossiers -> {out.relative_to(ROOT)}")


if __name__ == "__main__":
    for s in sys.argv[1:] or list(SPLITS):
        build(s)
