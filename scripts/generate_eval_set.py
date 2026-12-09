"""Generateur du jeu d'evaluation synthetique (splits dev / test).

PROTOCOLE ANTI-FUITE (voir docs/EVALUATION_PROTOCOL.md) :
- les labels sont derives du SCENARIO et des regles du contrat (C-01..C-05),
  jamais d'une sortie du pipeline (ce script n'importe pas `vericlaim`) ;
- chaque reservoir de formulations est coupe en deux moitiees disjointes :
  indices pairs -> dev, indices impairs -> test. Corriger le systeme sur le
  vocabulaire de dev n'avantage donc pas le test ;
- graines fixes : la generation est reproductible.

Usage : python scripts/generate_eval_set.py
"""

from __future__ import annotations

import json
import random
import shutil
from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "data" / "eval"
SPLITS = {"dev": (7, 48), "test": (2026, 96), "test-v2": (4242, 96)}  # graine, nombre de dossiers

# --------------------------------------------------------------------------- reservoirs de formulations
# Chaque liste est coupee : elements d'indice pair -> dev, impair -> test.

ZONES = {
    "left": ["portiere avant gauche", "left front door", "aile arriere gauche", "rear left quarter panel",
             "flanc gauche", "left rear door", "retroviseur et portiere gauche", "driver side door (left)"],
    "right": ["portiere avant droite", "right front door", "aile arriere droite", "right rear quarter panel",
              "flanc droit", "right rear door", "bas de caisse droit", "passenger side door (right)"],
    "front": ["pare-chocs avant", "front bumper", "capot et calandre avant", "hood and front grille",
              "phare avant et pare-chocs avant", "front end", "face avant", "front bumper cover"],
    "rear": ["pare-chocs arriere", "rear bumper", "hayon et feux arriere", "rear tailgate",
             "coffre arriere", "rear end", "jupe arriere", "back bumper"],
}

COLLISION_DESC = [  # {zone} = libelle de zone
    "Choc sur {zone} lors d'une manoeuvre de stationnement.",
    "Lateral impact on the {zone} while parking.",
    "Accrochage avec un autre vehicule au carrefour, impact {zone}.",
    "Collision with a pole while reversing, {zone} hit.",
    "Un vehicule a percute ma voiture au niveau de {zone}.",
    "Sideswiped by a truck on the highway, damage to {zone}.",
    "Heurt d'un plot en beton, {zone} touche.",
    "Another car crashed into my {zone} at a red light.",
    "Accident leger en sortie de parking : {zone} abime.",
    "Low speed impact in traffic, {zone} damaged.",
    "Ma voiture a ete emboutie a l'arret, {zone}.",
    "Hit by a reversing van, {zone} dented.",
]
SEVERE_DESC = [
    "Dommages majeurs sur {zone} apres un accident nocturne.",
    "Major damage to the {zone} after an alleged overnight incident.",
    "Degats tres importants sur {zone}, vehicule immobilise.",
    "Severe crash, {zone} completely destroyed.",
]
MECHANICAL_DESC = [
    "Panne moteur sans collision sur autoroute.",
    "Engine failure without a collision.",
    "Casse de la boite de vitesse en roulant.",
    "Mechanical breakdown, the car will not start.",
    "Le moteur a lache, aucun choc.",
    "Gearbox failure on the motorway, no impact.",
]

IMG_DAMAGED = [  # {zone}
    "Dommage visible sur {zone}",
    "Visible damage on {zone}",
    "Enfoncement de la carrosserie : {zone}",
    "Dented panel: {zone}",
    "Rayures profondes et dommage sur {zone}",
    "Impact marks on the {zone}",
    "Zone endommagee : {zone}",
    "Damage detected on {zone}",
]
IMG_CLEAN = [
    "Aucun dommage notable : {zone}",
    "No visible damage on {zone}",
    "{zone} intacte",
    "{zone} in good condition",
    "Sans dommage apparent : {zone}",
    "Undamaged {zone}",
    "Carrosserie en bon etat : {zone}",
    "{zone} : no damage",
]

AMOUNT_LINES = [  # {a} = 1850 / {afr} = 1 850,00
    "Montant total TTC: {a} EUR",
    "Total TTC : {afr} EUR",
    "Total HT: {ht} EUR\nTVA 20%: {tva} EUR\nTotal TTC: {a} EUR",
    "TOTAL AMOUNT: {a} EUR",
    "Montant total : {afr} euros",
    "Net a payer : {afr} EUR",
    "Total TTC {a} EUR",
    "Amount due: {a} EUR",
]
DATE_LINES = [  # {iso} {fr} {long}
    "Date du devis: {iso}",
    "Date: {fr}",
    "Date of estimate: {iso}",
    "Emis le {long}",
    "Date : {fr}",
    "Issued: {iso}",
    "Date du devis : {fr}",
    "Estimate date: {iso}",
]
ZONE_LINES = [
    "Zone: {zone}",
    "Pieces: {zone}",
    "Parts: {zone}",
    "Elements remplaces : {zone}",
    "Zone : {zone}",
    "Damaged area: {zone}",
    "Zones : {zone}",
    "Repair area: {zone}",
]
MECH_INVOICE_LINES = [
    "Remplacement du kit embrayage et diagnostic moteur",
    "Engine diagnostics and timing belt replacement",
    "Reparation boite de vitesse",
    "Starter motor replacement",
]
MOIS = ["janvier", "fevrier", "mars", "avril", "mai", "juin", "juillet", "aout", "septembre", "octobre",
        "novembre", "decembre"]


# --------------------------------------------------------------------------- reservoirs test-v2
# Ecrits APRES le passage sur `test` et AVANT toute amelioration de l'extraction (commit dedie).
# Formulations absentes de dev et de test. Utilises en entier par le split test-v2.

V2 = {
    "ZONES": {
        "left": ["aile avant gauche", "left-hand rear door", "porte arriere gauche", "panneau lateral gauche",
                 "LH front wing", "seuil de porte gauche"],
        "right": ["aile avant droite", "right-hand rear door", "porte arriere droite", "panneau lateral droit",
                  "RH front wing", "retroviseur droit"],
        "front": ["bouclier avant", "front fascia", "calandre", "headlight and front bumper", "spoiler avant",
                  "nose of the car"],
        "rear": ["bouclier arriere", "rear fascia", "feux arriere et coffre", "boot lid", "hayon",
                 "back of the vehicle"],
    },
    "COLLISION_DESC": [
        "Un camion de livraison a accroche {zone} en reculant.",
        "Struck by a cyclist at low speed, {zone} affected.",
        "Collision en chaine sur la rocade, {zone} touche.",
        "I misjudged a bollard and scraped the {zone}.",
        "Voiture percutee sur un parking de supermarche ({zone}).",
        "Rear-end shunt in a traffic jam, {zone} damaged.",
        "Choc contre un muret en manoeuvrant, {zone} abime.",
        "A taxi clipped my {zone} while overtaking.",
    ],
    "SEVERE_DESC": [
        "Accident grave de nuit, {zone} detruit.",
        "The {zone} was totally crushed in a late-night crash.",
        "Dommages considerables sur {zone} apres une collision nocturne.",
    ],
    "MECHANICAL_DESC": [
        "Le vehicule ne demarre plus, probleme electrique, sans accident.",
        "Turbo failure while driving, no collision involved.",
        "Fuite d'huile moteur, aucun choc.",
        "Clutch broke down in traffic, no impact.",
    ],
    "IMG_DAMAGED": [
        "Carrosserie deformee : {zone}",
        "Crumpled {zone}",
        "Choc visible sur {zone}",
        "Scratched and dented {zone}",
        "{zone} fissure",
        "Paint damage on the {zone}",
    ],
    "IMG_CLEAN": [
        "{zone} sans defaut",
        "{zone} looks undamaged",
        "Rien a signaler sur {zone}",
        "Clean {zone}, no marks",
        "{zone} : etat normal",
        "No damage observed on {zone}",
    ],
    "AMOUNT_LINES": [
        "TOTAL A PAYER : {afr} EUR",
        "Grand total {a} EUR",
        "Montant TTC = {a} EUR",
        "Sous-total HT : {ht} EUR\nTVA : {tva} EUR\nTotal general TTC : {afr} EUR",
        "Balance due: EUR {a}",
        "Reste a payer : {afr} euros",
    ],
    "DATE_LINES": [
        "Fait le {fr}",
        "Etabli le {long}",
        "Invoice date: {en_long}",
        "Le {fr}",
        "Date d'emission : {iso}",
        "Dated {dmy_en}",
    ],
    "ZONE_LINES": [
        "Designation : {zone}",
        "Travaux : {zone}",
        "Intervention sur : {zone}",
        "Description of work: {zone}",
        "Pieces concernees : {zone}",
        "Affected area: {zone}",
    ],
    "MECH_INVOICE_LINES": [
        "Remplacement du turbo",
        "Battery and alternator replacement",
        "Reparation de la fuite d'huile",
        "Clutch replacement",
    ],
}
MONTHS_EN = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October",
             "November", "December"]

# --------------------------------------------------------------------------- scenarios et labels
# label = ce qu'un gestionnaire appliquant le contrat devrait decider.

SCENARIOS = {
    # nom: (poids, decision, route, fraude, clauses requises)
    "covered_clean":          (0.24, "covered", "automatic", False, ["C-01", "C-05"]),
    "covered_minor_gap":      (0.06, "covered", "automatic", False, ["C-01", "C-05"]),
    "covered_new_policy":     (0.05, "covered", "automatic", False, ["C-01", "C-05"]),
    "covered_late_declared":  (0.04, "covered", "automatic", False, ["C-01", "C-05"]),
    "covered_raster_photo":   (0.05, "covered", "automatic", False, ["C-01", "C-05"]),
    "missing_estimate":       (0.07, "undetermined", "human_review", False, ["C-03"]),
    "missing_photo":          (0.05, "undetermined", "human_review", False, ["C-03"]),
    "unreadable_photo":       (0.04, "undetermined", "human_review", False, ["C-03"]),
    "photo_shows_no_damage":  (0.04, "undetermined", "human_review", False, ["C-03"]),
    "fraud_estimate_before":  (0.06, "undetermined", "fraud_review", True, ["C-01", "C-04"]),
    "fraud_inflated_amount":  (0.07, "undetermined", "fraud_review", True, ["C-01", "C-04"]),
    "fraud_zone_mismatch":    (0.05, "undetermined", "fraud_review", True, ["C-01", "C-04"]),
    "fraud_combined":         (0.04, "undetermined", "fraud_review", True, ["C-01", "C-04"]),
    "fraud_subtle":           (0.03, "undetermined", "fraud_review", True, ["C-04"]),
    "mechanical_exclusion":   (0.07, "not_covered", "automatic", False, ["C-02"]),
    "outside_policy_period":  (0.04, "not_covered", "automatic", False, ["C-01"]),
    "no_collision_coverage":  (0.04, "not_covered", "automatic", False, ["C-01"]),
}
OTHER_ZONE = {"left": "rear", "right": "front", "front": "rear", "rear": "front"}


def half(pool: list, split: str) -> list:
    return pool[0::2] if split == "dev" else pool[1::2]


def P(name: str, split: str):
    """Reservoir de formulations pour un split (V2 entier pour test-v2, moitie sinon)."""
    if split == "test-v2":
        return V2[name]
    return globals()[name]


def fmt_fr(x: float) -> str:
    whole, dec = f"{x:.2f}".split(".")
    groups = []
    while whole:
        groups.insert(0, whole[-3:])
        whole = whole[:-3]
    return " ".join(groups) + "," + dec


# --------------------------------------------------------------------------- fichiers

def svg(title: str, desc: str, zone_key: str, damaged: bool) -> str:
    red = ('<path d="M465 280 L620 280 L620 395 L465 395 Z" fill="#dc4b4b" fill-opacity=".72" '
           'stroke="#a82222" stroke-width="10"/>') if damaged else ""
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="1200" height="700" viewBox="0 0 1200 700">\n'
            f'  <title>{title}</title>\n  <desc>{desc}</desc>\n'
            f'  <rect width="1200" height="700" fill="#eef2f5"/>\n'
            f'  <path d="M170 460 L260 300 Q290 250 370 245 L790 245 Q875 250 935 325 L1030 460 Z" '
            f'fill="#f7f8f9" stroke="#243746" stroke-width="12"/>\n  {red}\n'
            f'  <text x="55" y="80" font-size="34">DONNEE SYNTHETIQUE - VUE {zone_key.upper()}</text>\n'
            f'  <text x="55" y="125" font-size="24">{desc}</text>\n</svg>\n')


def minimal_pdf(lines: list[str]) -> bytes:
    """PDF 1.4 minimal (Helvetica, texte ASCII) lisible par pypdf."""
    def esc(s: str) -> str:
        return s.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
    content = "BT /F1 12 Tf 50 780 Td 16 TL\n" + "\n".join(f"({esc(l)}) Tj T*" for l in lines) + "\nET"
    objs = [
        "<< /Type /Catalog /Pages 2 0 R >>",
        "<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        "<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Contents 4 0 R "
        "/Resources << /Font << /F1 5 0 R >> >> >>",
        f"<< /Length {len(content)} >>\nstream\n{content}\nendstream",
        "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    out, offsets = b"%PDF-1.4\n", []
    for i, o in enumerate(objs, 1):
        offsets.append(len(out))
        out += f"{i} 0 obj\n{o}\nendobj\n".encode("latin-1")
    xref = len(out)
    out += f"xref\n0 {len(objs) + 1}\n0000000000 65535 f \n".encode()
    out += "".join(f"{o:010d} 00000 n \n" for o in offsets).encode()
    out += f"trailer\n<< /Size {len(objs) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode()
    return out


def raster_photo(path: Path, rng: random.Random, damaged: bool) -> None:
    """Photo raster synthetique (pas de vraie voiture) : sert a tester le chemin 'photo'."""
    import numpy as np
    from PIL import Image, ImageDraw

    img = Image.new("RGB", (800, 600), (200, 205, 210))
    d = ImageDraw.Draw(img)
    d.rectangle([0, 450, 800, 600], fill=(120, 120, 125))
    d.rounded_rectangle([120, 220, 680, 440], radius=40, fill=(40, 70, 140), outline=(10, 10, 10), width=6)
    d.ellipse([170, 400, 290, 520], fill=(20, 20, 20))
    d.ellipse([510, 400, 630, 520], fill=(20, 20, 20))
    if damaged:
        d.polygon([(330, 260), (420, 300), (380, 380), (300, 340)], fill=(90, 90, 95), outline=(0, 0, 0))
    arr = np.asarray(img).astype(np.int16)
    noise = np.random.default_rng(rng.randint(0, 10**6)).integers(-12, 12, arr.shape)
    Image.fromarray(np.clip(arr + noise, 0, 255).astype("uint8")).save(path, quality=90)


# --------------------------------------------------------------------------- generation d'un dossier

@dataclass
class Ctx:
    split: str
    rng: random.Random
    dir: Path


def pick(ctx: Ctx, pool):
    """`pool` : nom d'un reservoir (str) ou liste deja resolue."""
    if isinstance(pool, str):
        pool = P(pool, ctx.split)
        return ctx.rng.choice(pool if ctx.split == "test-v2" else half(pool, ctx.split))
    return ctx.rng.choice(half(pool, ctx.split))


def pick_zone(ctx: Ctx, key: str) -> str:
    zones = V2["ZONES"] if ctx.split == "test-v2" else ZONES
    pool = zones[key]
    return ctx.rng.choice(pool if ctx.split == "test-v2" else half(pool, ctx.split))


def write_estimate(ctx: Ctx, name: str, amount: float, est_date: date, zone_label: str,
                   as_pdf: bool, mechanical: bool = False) -> tuple[str, dict]:
    ht = round(amount / 1.2, 2)
    a_line = pick(ctx, "AMOUNT_LINES").format(a=f"{amount:g}" if ctx.rng.random() < .5 else f"{amount:.2f}",
                                            afr=fmt_fr(amount), ht=f"{ht:.2f}", tva=f"{amount - ht:.2f}")
    d_line = pick(ctx, "DATE_LINES").format(iso=est_date.isoformat(), fr=est_date.strftime("%d/%m/%Y"),
                                          long=f"{est_date.day} {MOIS[est_date.month - 1]} {est_date.year}",
                                          en_long=f"{MONTHS_EN[est_date.month - 1]} {est_date.day}, {est_date.year}",
                                          dmy_en=f"{est_date.day} {MONTHS_EN[est_date.month - 1][:3]} {est_date.year}")
    header = "FACTURE DE REPARATION" if mechanical else ctx.rng.choice(["DEVIS DE REPARATION", "REPAIR ESTIMATE"])
    body = (pick(ctx, "MECH_INVOICE_LINES") if mechanical else pick(ctx, "ZONE_LINES").format(zone=zone_label))
    lines = [f"DOCUMENT SYNTHETIQUE - {header}", f"Reference: DEV-{ctx.rng.randint(100, 999)}",
             "Vehicule: modele fictif VC-01", *body.split("\n"), *a_line.split("\n"), d_line]
    fname = f"{name}.pdf" if as_pdf else f"{name}.txt"
    if as_pdf:
        (ctx.dir / fname).write_bytes(minimal_pdf(lines))
    else:
        (ctx.dir / fname).write_text("\n".join(lines) + "\n", encoding="utf-8")
    return fname, {"amount_eur": amount, "date": est_date.isoformat()}


def write_image(ctx: Ctx, name: str, zone_key: str, zone_label: str, damaged: bool) -> str:
    text = pick(ctx, "IMG_DAMAGED" if damaged else "IMG_CLEAN").format(zone=zone_label)
    (ctx.dir / f"{name}.svg").write_text(svg(text, text, zone_key, damaged), encoding="utf-8")
    return f"{name}.svg"


def make_case(ctx: Ctx, idx: int, scenario: str) -> tuple[dict, dict, dict]:
    rng = ctx.rng
    weight, exp_dec, exp_route, fraud, clauses = SCENARIOS[scenario]
    cid = f"CLM-{ctx.split.upper()}-{idx:03d}"
    pid = f"POL-{ctx.split.upper()}-{idx:03d}"
    cdir = ctx.dir / cid
    cdir.mkdir(parents=True, exist_ok=True)
    c = Ctx(ctx.split, rng, cdir)

    eff_from = date(2026, 1, 1) if rng.random() < .7 else date(2026, rng.randint(2, 6), 1)
    eff_to = date(2026, 12, 31)
    incident = eff_from + timedelta(days=rng.randint(40, (date(2026, 11, 30) - eff_from).days))
    deductible = rng.choice([0, 150, 300, 500, 750])
    amount = round(rng.uniform(450, 7500) / 10) * 10
    zone_key = rng.choice(list(ZONES))
    zone_label = pick_zone(c, zone_key)
    coverage = ["collision_damage"] + rng.sample(["theft", "glass"], rng.randint(0, 2))
    declared_amount = amount
    est_date = incident + timedelta(days=rng.randint(0, 6))
    declared_at = incident + timedelta(days=rng.randint(0, 5))
    as_pdf = rng.random() < .4
    give_type = rng.random() < .7
    desc = pick(c, "COLLISION_DESC").format(zone=zone_label)
    itype = "collision"
    attachments: list[str] = []
    truth_images: dict[str, bool] = {}
    truth_estimate: dict | None = None
    extra_view = rng.random() < .4  # vue additionnelle non endommagee d'une autre zone

    def add_damage_photo():
        f = write_image(c, "photo-dommage", zone_key, zone_label, True)
        attachments.append(f)
        truth_images[f] = True

    def add_extra_view():
        other = OTHER_ZONE[zone_key]
        f = write_image(c, "photo-vue-" + other, other, pick_zone(c, other), False)
        attachments.append(f)
        truth_images[f] = False

    def add_estimate(amt=None, d=None, zlabel=None, mechanical=False):
        nonlocal truth_estimate
        f, truth_estimate = write_estimate(c, "devis", amt or amount, d or est_date, zlabel or zone_label,
                                           as_pdf, mechanical)
        attachments.append(f)

    # ------------------------------------------------ scenarios
    if scenario in ("covered_clean", "covered_new_policy", "covered_late_declared", "covered_minor_gap"):
        add_damage_photo()
        if extra_view:
            add_extra_view()
        add_estimate()
        if scenario == "covered_minor_gap":
            declared_amount = round(amount * rng.choice([0.9, 0.93, 1.05, 1.08, 1.12]) / 10) * 10
        if scenario == "covered_new_policy":
            eff_from = incident - timedelta(days=rng.randint(3, 25))
            amount = declared_amount = round(rng.uniform(8000, 12000) / 10) * 10
            attachments.remove("devis.pdf" if as_pdf else "devis.txt")
            add_estimate(amt=amount)
        if scenario == "covered_late_declared":
            declared_at = incident + timedelta(days=rng.randint(35, 70))
            est_date = declared_at - timedelta(days=1)
            attachments.remove("devis.pdf" if as_pdf else "devis.txt")
            add_estimate(d=est_date)
    elif scenario == "covered_raster_photo":
        raster_photo(cdir / "photo-dommage.jpg", rng, damaged=True)
        attachments.append("photo-dommage.jpg")
        truth_images["photo-dommage.jpg"] = True
        add_estimate()
    elif scenario == "missing_estimate":
        add_damage_photo()
        declared_amount = round(rng.uniform(1500, 6000) / 10) * 10
    elif scenario == "missing_photo":
        add_estimate()
    elif scenario == "unreadable_photo":
        (cdir / "photo-dommage.jpg").write_bytes(b"\xff\xd8\xff\xe0" + bytes(rng.randint(0, 255) for _ in range(64)))
        attachments.append("photo-dommage.jpg")
        add_estimate()
    elif scenario == "photo_shows_no_damage":
        f = write_image(c, "photo-zone-declaree", zone_key, zone_label, False)
        attachments.append(f)
        truth_images[f] = False
        add_estimate()
    elif scenario == "fraud_estimate_before":
        add_damage_photo()
        add_estimate(d=incident - timedelta(days=rng.randint(3, 20)))
    elif scenario == "fraud_inflated_amount":
        add_damage_photo()
        add_estimate()
        declared_amount = round(amount * rng.uniform(1.8, 6.0) / 10) * 10
    elif scenario == "fraud_zone_mismatch":
        add_damage_photo()
        other = OTHER_ZONE[zone_key]
        add_estimate(zlabel=pick_zone(c, other))
    elif scenario == "fraud_combined":
        desc = pick(c, "SEVERE_DESC").format(zone=zone_label)
        add_damage_photo()
        add_estimate(d=incident - timedelta(days=rng.randint(2, 10)))
        declared_amount = round(amount * rng.uniform(2.5, 5.0) / 10) * 10
    elif scenario == "fraud_subtle":
        # police souscrite quelques jours avant, montant eleve, declaration 0 jour, dossier "parfait"
        eff_from = incident - timedelta(days=rng.randint(2, 9))
        amount = declared_amount = round(rng.uniform(7000, 9500) / 10) * 10
        desc = pick(c, "SEVERE_DESC").format(zone=zone_label)
        add_damage_photo()
        add_estimate()
    elif scenario == "mechanical_exclusion":
        itype = "mechanical_failure"
        desc = pick(c, "MECHANICAL_DESC")
        add_estimate(mechanical=True)
    elif scenario == "outside_policy_period":
        eff_from, eff_to = date(2025, 1, 1), date(2025, 12, 31)
        incident = date(2026, rng.randint(1, 10), rng.randint(1, 28))
        est_date = incident + timedelta(days=2)
        declared_at = incident + timedelta(days=1)
        add_damage_photo()
        add_estimate(d=est_date)
    elif scenario == "no_collision_coverage":
        coverage = ["third_party_liability"]
        add_damage_photo()
        add_estimate()

    claim = {
        "claim_id": cid,
        "policy_id": pid,
        "declared_at": declared_at.isoformat() + "T10:00:00Z",
        "incident": {"date": incident.isoformat(), "description": desc,
                     **({"type": itype} if give_type else {})},
        "estimated_amount_eur": declared_amount,
        "attachments": [f"{cid}/{a}" for a in attachments],
        "reported_by": "policyholder",
    }
    policy = {"policy_id": pid, "product": "auto-synthetic", "effective_from": eff_from.isoformat(),
              "effective_to": eff_to.isoformat(), "coverage": coverage, "deductible_eur": deductible}
    eligible = None
    if exp_dec == "covered" and truth_estimate:
        eligible = round(max(0.0, truth_estimate["amount_eur"] - deductible), 2)
    label = {
        "claim_id": cid, "scenario": scenario, "expected_decision": exp_dec, "expected_route": exp_route,
        "fraud_label": fraud, "required_citations": clauses, "expected_eligible_eur": eligible,
        "truth": {"incident_type": itype, "incident_type_given": give_type, "estimate": truth_estimate,
                  "images_damaged": truth_images, "document_format": "pdf" if as_pdf else "txt"},
    }
    return claim, policy, label


def allocate(n: int, rng: random.Random) -> list[str]:
    names = list(SCENARIOS)
    counts = {s: max(1, round(SCENARIOS[s][0] * n)) for s in names}
    while sum(counts.values()) > n:
        counts[max(counts, key=counts.get)] -= 1
    while sum(counts.values()) < n:
        counts["covered_clean"] += 1
    order = [s for s in names for _ in range(counts[s])]
    rng.shuffle(order)
    return order


def main() -> None:
    for split, (seed, n) in SPLITS.items():
        rng = random.Random(seed)
        sdir = OUT / split
        if sdir.exists():
            shutil.rmtree(sdir)
        sdir.mkdir(parents=True)
        claims, policies, labels = [], [], []
        for i, scen in enumerate(allocate(n, rng), 1):
            c, p, l = make_case(Ctx(split, rng, sdir), i, scen)
            claims.append(c), policies.append(p), labels.append(l)
        for name, obj in (("claims.json", claims), ("policies.json", policies), ("labels.json", labels)):
            (sdir / name).write_text(json.dumps(obj, indent=2, ensure_ascii=False), encoding="utf-8")
        print(f"{split}: {n} dossiers -> {sdir.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
