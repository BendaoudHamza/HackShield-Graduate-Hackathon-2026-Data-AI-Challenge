"""Bareme de responsabilite - Convention d'Indemnisation Directe (CID), Maroc.

Source of the 19 cases: https://expertiz.ma/bareme-responsabilite.php (consulted 2026-12-09).
The constat circumstance boxes are first converted to semantic keys (two numberings exist:
the Moroccan bilingual form with 23 boxes, and the European form with 17 boxes used by the
Qwen3-VL constat LoRA). Then deterministic rules propose a CID case and a split.

The output is a PROPOSAL for the claims handler: boxes can be mis-read by a model, the
barème excludes speed/lighting, and unforeseen circumstances are settled "par analogie"
by a human. Conflicting or unmatched boxes always go to human review.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, field

# --- numbering -> semantic key
MA23 = {
    1: "rear_end", 2: "same_dir_other_lane", 3: "opposite_dir", 4: "other_road", 5: "from_right",
    6: "entering_roundabout", 7: "in_roundabout", 8: "parked", 9: "leaving_parking", 10: "taking_parking",
    11: "reversing", 12: "overtaking", 13: "irregular_overtaking", 14: "changing_lane", 15: "turning_right",
    16: "turning_left", 17: "entering_private", 18: "exiting_private", 19: "encroaching_opposite",
    20: "wrong_way", 21: "ignored_priority_signal", 22: "u_turn", 23: "opening_door",
}
EU17 = {
    1: "parked", 2: "leaving_parking", 3: "taking_parking", 4: "exiting_private", 5: "entering_private",
    6: "entering_roundabout", 7: "in_roundabout", 8: "rear_end", 9: "same_dir_other_lane", 10: "changing_lane",
    11: "overtaking", 12: "turning_right", 13: "turning_left", 14: "reversing", 15: "encroaching_opposite",
    16: "from_right", 17: "ignored_priority_signal",
}
LABEL_FR = {
    "rear_end": "heurtait a l'arriere (meme sens, meme file)", "same_dir_other_lane": "meme sens, file differente",
    "opposite_dir": "roulait en sens inverse", "other_road": "provenait d'une chaussee differente",
    "from_right": "venait de droite", "entering_roundabout": "s'engageait sur un giratoire",
    "in_roundabout": "roulait sur un giratoire", "parked": "en stationnement", "leaving_parking": "quittait un stationnement",
    "taking_parking": "prenait un stationnement", "reversing": "reculait", "overtaking": "doublait",
    "irregular_overtaking": "depassement irregulier", "changing_lane": "changeait de file", "turning_right": "virait a droite",
    "turning_left": "virait a gauche", "entering_private": "s'engageait dans un parking / lieu prive",
    "exiting_private": "sortait d'un parking / lieu prive", "encroaching_opposite": "empietait sur la voie inverse",
    "wrong_way": "roulait en sens interdit", "ignored_priority_signal": "n'a pas respecte un signal de priorite",
    "u_turn": "faisait un demi-tour", "opening_door": "ouvrait une portiere",
}
CID_CASES = {
    1: "Collision par l'arriere sur la meme file", 2: "Collision laterale sans changement de file (ou changements croises)",
    3: "Un seul vehicule change de file", 4: "Y tout droit empiete a gauche pendant que X tourne a gauche",
    5: "Y chevauche l'axe median", 6: "Sens inverse : empietement mutuel ou indetermine",
    7: "Non-respect de la priorite a droite", 8: "X prioritaire mais empiete sur l'axe median",
    9: "X stationne regulierement", 10: "X stationne irregulierement", 11: "Objet tombant de X",
    12: "Y recule, fait demi-tour ou se met en travers", 13: "Y quitte un stationnement", 14: "Y ouvre sa portiere",
    15: "Y ne respecte pas la signalisation", 16: "Entree / sortie de parking", 17: "Accident en chaine",
    18: "Carambolage", 19: "Feu tricolore, versions contradictoires",
}
# keys that put the whole responsibility on the vehicle that has them: key -> CID case
SOLE_FAULT = {"rear_end": 1, "encroaching_opposite": 5, "reversing": 12, "u_turn": 12, "leaving_parking": 13,
              "opening_door": 14, "wrong_way": 15, "ignored_priority_signal": 15, "irregular_overtaking": 15}


def boxes_to_keys(boxes: list[int] | set[int], numbering: str) -> list[str]:
    table = MA23 if numbering == "MA23" else EU17
    return sorted({table[b] for b in boxes if b in table})


@dataclass
class BaremeResult:
    status: str  # proposed | conflict | not_covered_by_bareme | insufficient
    cid_case: int | None
    cid_title: str | None
    share_A: int | None  # % responsibility of vehicle A
    share_B: int | None
    reasons: list[str] = field(default_factory=list)
    keys_A: list[str] = field(default_factory=list)
    keys_B: list[str] = field(default_factory=list)
    needs_human: bool = True
    source: str = "https://expertiz.ma/bareme-responsabilite.php"

    def to_dict(self) -> dict:
        return asdict(self)


def _res(status, case, a, b, reasons, ka, kb, human):
    return BaremeResult(status, case, CID_CASES.get(case) if case else None, a, b, reasons, ka, kb, human)


def resolve(keys_A: list[str], keys_B: list[str], boxes_reliable: bool = True) -> BaremeResult:
    r = _resolve(keys_A, keys_B)
    if not boxes_reliable:
        r.needs_human = True
        r.reasons.append("Cases lues automatiquement (lecture des croix peu fiable) : verifier sur l'original.")
    return r


def _resolve(keys_A: list[str], keys_B: list[str]) -> BaremeResult:
    A, B = set(keys_A), set(keys_B)
    la = [LABEL_FR[k] for k in sorted(A)]
    lb = [LABEL_FR[k] for k in sorted(B)]
    why = [f"A : {', '.join(la) or 'aucune case'}", f"B : {', '.join(lb) or 'aucune case'}"]
    if not A and not B:
        return _res("insufficient", None, None, None, why + ["Aucune case de circonstance lue : partage impossible."],
                    keys_A, keys_B, True)

    fa = {k: SOLE_FAULT[k] for k in A if k in SOLE_FAULT}
    fb = {k: SOLE_FAULT[k] for k in B if k in SOLE_FAULT}
    if fa and fb:
        return _res("conflict", None, 50, 50, why + [
            "Les deux vehicules ont une circonstance de faute exclusive (" + ", ".join(LABEL_FR[k] for k in {**fa, **fb})
            + ") : partage 50/50 propose, a arbitrer par un gestionnaire."], keys_A, keys_B, True)
    if fa or fb:
        faulty, fk = ("A", fa) if fa else ("B", fb)
        k, case = sorted(fk.items(), key=lambda x: x[1])[0]
        a, b = (100, 0) if faulty == "A" else (0, 100)
        return _res("proposed", case, a, b, why + [f"Cas CID {case} : le vehicule {faulty} '{LABEL_FR[k]}' "
                                                   f"supporte 100 % de la responsabilite."], keys_A, keys_B, False)
    # parked vehicle
    if ("parked" in A) != ("parked" in B):
        parked = "A" if "parked" in A else "B"
        a, b = (0, 100) if parked == "A" else (100, 0)
        return _res("proposed", 9, a, b, why + [
            f"Cas CID 9 : {parked} en stationnement (suppose regulier). S'il etait en double file ou hors trottoir "
            "en agglomeration, c'est le cas 10 (50/50) : a confirmer."], keys_A, keys_B, True)
    # lane changes
    if "changing_lane" in A and "changing_lane" in B:
        return _res("proposed", 2, 50, 50, why + ["Cas CID 2 : changements de file croises."], keys_A, keys_B, False)
    if ("changing_lane" in A) != ("changing_lane" in B):
        ch = "A" if "changing_lane" in A else "B"
        a, b = (100, 0) if ch == "A" else (0, 100)
        return _res("proposed", 3, a, b, why + [f"Cas CID 3 : seul {ch} change de file."], keys_A, keys_B, False)
    # priority to the right
    if ("from_right" in A) != ("from_right" in B):
        pr = "A" if "from_right" in A else "B"
        a, b = (0, 100) if pr == "A" else (100, 0)
        return _res("proposed", 7, a, b, why + [f"Cas CID 7 : {pr} venait de droite et etait prioritaire."],
                    keys_A, keys_B, False)
    # parking entry/exit
    if {"entering_private", "exiting_private", "taking_parking"} & (A | B):
        return _res("proposed", 16, 50, 50, why + ["Cas CID 16 : collision a l'entree / sortie d'un parking."],
                    keys_A, keys_B, False)
    if "same_dir_other_lane" in A and "same_dir_other_lane" in B:
        return _res("proposed", 2, 50, 50, why + ["Cas CID 2 : collision laterale sans changement de file."],
                    keys_A, keys_B, False)
    if "opposite_dir" in A and "opposite_dir" in B:
        return _res("proposed", 6, 50, 50, why + ["Cas CID 6 : sens inverse, empietement indetermine."],
                    keys_A, keys_B, True)
    return _res("not_covered_by_bareme", None, None, None, why + [
        "Combinaison non prevue explicitement par le bareme : application par analogie par un gestionnaire."],
        keys_A, keys_B, True)
