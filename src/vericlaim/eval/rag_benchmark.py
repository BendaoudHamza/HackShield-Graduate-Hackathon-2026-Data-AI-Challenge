"""Scaled 25-clause automobile policy RAG benchmark evaluating Recall@4 and Precision@4."""

from __future__ import annotations

import tempfile
from pathlib import Path
from typing import Any

from vericlaim.llm.client import LiteLLMClient
from vericlaim.rag import HybridContractRAG

POLICY_25_CLAUSES_MD = """# Contrat Auto Etendu VeriClaim (25 Clauses)

## Clause C-01 — Garantie Dommages Collision et Fenetre d'Effet
La garantie dommages collision couvre les chocs directs subis par le vehicule assure
pendant la periode comprise entre effective_from et effective_to inclus.

## Clause C-02 — Exclusion des Pannes Mecaniques et Usure
Les pannes mecaniques, pannes d'alternateur, rupture de courroie, defaillances moteur
et l'usure normale sans impact exterieur sont exclues de la garantie collision.

## Clause C-03 — Dossier Incomplet et Revue Humaine Obligatoire
En l'absence de devis detaille, de photo lisible ou de piece exploitable, aucune
decision automatique d'indemnisation ne peut etre rendue ; le dossier est oriente en revue humaine.

## Clause C-04 — Signaux d'Incoherence et Verification Fraude
Toute contradiction entre formulaire, devis, EXIF photo ou declaration vocale constitue
un signal indicatif devant etre examine par un gestionnaire fraude ; un signal ne vaut pas preuve.

## Clause C-05 — Calcul de la Franchise Contractuelle
La franchise contractuelle deductible_eur s'applique sur chaque sinistre collision couvert :
indemnite eligible = max(0, devis valide - franchise).

## Clause C-06 — Garantie Bris de Glace
Le remplacement ou la reparation du pare-brise, des vitres laterales et de la lunette
arriere est pris en charge sous reserve de souscription de l'option glass.

## Clause C-07 — Vol et Tentative d'Effraction
Le vol total du vehicule ou les dommages lies a une effraction exigent le depot
d'une plainte sous 48 heures aupres des forces de l'ordre avec remise des cles.

## Clause C-08 — Grele, Tempete et Evenements Climatiques
Les impacts de grele, chutes de branches et inondations reconnues par arrete sont
indemnises apres expertise carrosserie dediee aux dommages climatiques.

## Clause C-09 — Assistance Depannage 0 km
En cas d'immobilisation du vehicule suite a un accident ou crevaison, le remorquage
vers le garage agree le plus proche est pris en charge dans la limite de 300 EUR.

## Clause C-10 — Vehicule de Remplacement Categorie Equivalente
Un vehicule de pret de categorie A ou B est mis a disposition pendant 7 jours maximum
lorsque la duree d'immobilisation estimee depasse 24 heures en atelier.

## Clause C-11 — Majoration Jeune Conducteur Non Declare
La conduite habituelle par un conducteur titulaire du permis depuis moins de 3 ans non
declare au contrat entraine l'application d'une franchise supplementaire specifique.

## Clause C-12 — Exclusion Transport Commercial et VTC
Les sinistres survenant lors d'une activite de transport remunere de personnes (VTC, taxi)
ou de livraison commerciale non declaree sont exclus de la garantie standard.

## Clause C-13 — Exclusion Conduite sous Emprise d'Alcool ou Stupefiants
Tout accident survenu alors que le conducteur presente un taux d'alcoolemie superieur
au seuil legal ou sous l'emprise de stupefiants entraine la decheance de garantie collision.

## Clause C-14 — Resiliation, Echeance et Sinistres Hors Periode
Tout evenement declare apres la date d'expiration effective_to ou avant la prise d'effet
effective_from ne peut ouvrir droit a prise en charge au titre du contrat resilit ou non actif.

## Clause C-15 — Recours Subrogatoire Contre Tiers Responsable
Apres indemnisation de l'assure, l'assureur est subroge dans ses droits et actions pour
recuperer le montant verse ainsi que la franchise aupres du tiers responsable identifie.

## Clause C-16 — Coefficient de Vetuste et Pieces d'Usure
Sur les pneumatiques, batteries et lignes d'echappement, un abattement proportionnel
a l'usure mesuree (vetuste) est deduit du montant de remplacement facture.

## Clause C-17 — Reseau de Garages Partenaires Agrees
Le recours a un reparateur du reseau agree dispense l'assure de l'avance de frais
et garantit la validite directe du devis chiffre transmis par voie numerique.

## Clause C-18 — Calibration des Capteurs ADAS et Pare-Brise
Tout remplacement de pare-brise ou bouclier equipe de camera frontale ou radar ADAS
inclut le recalibrage electronique obligatoire certifie par facture atelier.

## Clause C-19 — Batterie Haute Tension des Vehicules Electriques
Les dommages subis par le pack batterie de traction lithium-ion suite a un choc inferieur
ou collision route sont couverts jusqu'a la valeur de remplacement a dire d'expert.

## Clause C-20 — Remplacement et Reprogrammation des Cles Electroniques
En cas de perte ou vol de carte mains-libres ou cle transpondeur, la reprogrammation du
boitier antidemarrage est couverte dans la limite d'un sinistre par annee d'assurance.

## Clause C-21 — Protection Tiers Non Assure ou Delit de Fuite
Lorsqu'un tiers impliquant un dommage materiel prend la fuite sans identification,
l'indemnisation reste soumise au depot de plainte et temoignage corrobore.

## Clause C-22 — Extension Remorque et Attelage
Les remorques dont le poids total autorise en charge n'excede pas 750 kg sont
couvertes en responsabilite civile sans avenant ni cotisation complementaire.

## Clause C-23 — Exclusion Circuit Automobile et Competition
Les dommages occasionnes sur circuit ferme, piste d'essai ou lors d'epreuves
sportives chronometrees sont formellement exclus quelle que soit la formule souscrite.

## Clause C-24 — Delai de Declaration des Sinistres (5 Jours Ouvres)
L'assure doit declarer tout sinistre par formulaire dans un delai de cinq jours ouvres
sauf cas de force majeure dument justifie.

## Clause C-25 — Mediation Assurance et Clause d'Arbitrage
En cas de desaccord persistant sur la decision ou l'evaluation des dommages apres
revue interne, l'assure peut saisir gratuitement le mediateur independant de l'assurance.
"""

BENCHMARK_QUERIES: list[dict[str, Any]] = [
    {
        "query": "collision impact lateral portiere franchise deduction eligible_amount_eur",
        "relevant_ids": ["C-01", "C-05"],
    },
    {
        "query": "panne mecanique alternateur moteur courroie sans impact exclusion",
        "relevant_ids": ["C-02"],
    },
    {
        "query": "devis manquant photo floue dossier incomplet revue humaine",
        "relevant_ids": ["C-03"],
    },
    {
        "query": "contradiction exif horodatage devis antidate signal fraude revue",
        "relevant_ids": ["C-04"],
    },
    {
        "query": "pare-brise fissure bris de glace recalibrage camera radar adas",
        "relevant_ids": ["C-06", "C-18"],
    },
    {
        "query": "vol vehicule effraction depot de plainte cles 48 heures",
        "relevant_ids": ["C-07", "C-20"],
    },
    {
        "query": "grele tempete inondation arrete catastrophe climatique carrosserie",
        "relevant_ids": ["C-08"],
    },
    {
        "query": "depannage remorquage vehicule immobilise pret voiture remplacement",
        "relevant_ids": ["C-09", "C-10"],
    },
    {
        "query": "accident conducteur VTC transport commercial alcool stupefiants exclusion",
        "relevant_ids": ["C-12", "C-13"],
    },
    {
        "query": "sinistre hors periode expiration contrat effective_to resiliation",
        "relevant_ids": ["C-14", "C-01"],
    },
    {
        "query": "batterie lithium electrique choc inferieur vetuste pneumatiques",
        "relevant_ids": ["C-19", "C-16"],
    },
    {
        "query": "accident sur circuit piste chronometree competition exclusion",
        "relevant_ids": ["C-23"],
    },
    {
        "query": "delit de fuite tiers non identifie recours subrogatoire tiers responsable",
        "relevant_ids": ["C-21", "C-15"],
    },
    {
        "query": "delai cinq jours ouvres declaration desaccord mediateur arbitrage",
        "relevant_ids": ["C-24", "C-25"],
    },
]


async def run_scaled_rag_benchmark(
    *,
    llm_client: LiteLLMClient | None = None,
    top_k: int = 4,
) -> dict[str, Any]:
    """Benchmark HybridContractRAG on 25 auto policy clauses and report Recall@4 & Precision@4."""
    with tempfile.TemporaryDirectory() as td:
        contract_file = Path(td) / "auto-policy-25.md"
        contract_file.write_text(POLICY_25_CLAUSES_MD, encoding="utf-8")
        rag = HybridContractRAG(contract_file)

        recalls: list[float] = []
        precisions: list[float] = []
        reciprocal_ranks: list[float] = []
        hits = 0
        used_dense_any = False
        query_rows: list[dict[str, Any]] = []

        for item in BENCHMARK_QUERIES:
            query = str(item["query"])
            relevant = set(item["relevant_ids"])
            clauses, used_dense = await rag.retrieve_async(
                query,
                llm_client=llm_client,
                top_k=top_k,
            )
            used_dense_any = used_dense_any or used_dense
            retrieved_ids = [c.clause_id for c in clauses]
            matched = [cid for cid in retrieved_ids if cid in relevant]

            recall_k = len(set(matched)) / len(relevant) if relevant else 0.0
            precision_k = len(set(matched)) / float(top_k)
            recalls.append(recall_k)
            precisions.append(precision_k)
            if matched:
                hits += 1
                first_rank = retrieved_ids.index(matched[0]) + 1
                reciprocal_ranks.append(1.0 / first_rank)
            else:
                reciprocal_ranks.append(0.0)

            query_rows.append(
                {
                    "query": query,
                    "expected_clauses": sorted(relevant),
                    "retrieved_clauses": retrieved_ids,
                    "recall_at_k": round(recall_k, 4),
                    "precision_at_k": round(precision_k, 4),
                }
            )

        q_count = len(query_rows)
        return {
            "total_clauses": len(rag.clauses),
            "top_k": top_k,
            "queries_evaluated": q_count,
            "used_dense_embeddings": used_dense_any,
            f"recall_at_{top_k}": round(sum(recalls) / q_count, 4) if q_count else 0.0,
            f"precision_at_{top_k}": round(sum(precisions) / q_count, 4) if q_count else 0.0,
            f"hit_rate_at_{top_k}": round(hits / q_count, 4) if q_count else 0.0,
            "mrr": round(sum(reciprocal_ranks) / q_count, 4) if q_count else 0.0,
            "queries": query_rows,
        }
