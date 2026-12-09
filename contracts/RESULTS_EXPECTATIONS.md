# Resultats attendus des equipes

Chaque equipe doit produire une sortie lisible et mesurable. Le modele ou le fournisseur LLM peut changer, mais le format et les controles suivants doivent rester observables.

## Fichier de sortie minimum

Le depot de chaque equipe doit contenir un exemple `results/example-decision.json` ou afficher une sortie equivalente dans sa demonstration :

```json
{
  "claim_id": "CLM-SYN-001",
  "decision": "covered",
  "route": "automatic",
  "fraud_score": 0.12,
  "fraud_signals": [],
  "eligible_amount_eur": 1550,
  "citations": ["ev-form-incident-date", "ev-pdf-estimate-amount", "C-01", "C-05"],
  "confidence": 0.91,
  "needs_human_review": false,
  "explanation": "Collision couverte. Le montant eligible est le devis de 1850 EUR moins la franchise de 300 EUR."
}
```

Les noms peuvent differer si l'equipe documente son schema. Les champs indispensables sont l'identifiant du dossier, la decision, le routage, le risque de fraude, les preuves citees et la confiance.

## Tests minimaux

Chaque equipe doit executer les quatre cas de `data/synthetic-dataset/` et presenter au minimum :

| Cas | Resultat attendu |
| --- | --- |
| `CLM-SYN-001` | `covered`, route automatique, risque faible, franchise appliquee |
| `CLM-SYN-002` | revue humaine, car une piece importante manque |
| `CLM-SYN-003` | revue fraude, contradictions signalees, pas d'accusation automatique |
| `CLM-SYN-004` | `not_covered`, avec citation de la clause d'exclusion |

## Metriques a demander

### Decision et routage

- exactitude des decisions sur le jeu de test ;
- precision du routage automatique et de la revue humaine ;
- taux de decisions abstention/revue humaine ;
- taux de decisions sans citation valide, qui doit etre nul.

### Fraude

- precision, rappel et F1 si des labels sont disponibles ;
- matrice de confusion ;
- distribution des scores et seuil de revue ;
- exemples de faux positifs et faux negatifs.

### Extraction et preuves

- exact match ou precision/rappel des champs extraits ;
- taux de citations existantes dans l'EvidenceStore ;
- taux de citations qui soutiennent effectivement la conclusion ;
- nombre d'erreurs de schema et de sorties regenerees.

### Exploitation

- latence moyenne et p95 par dossier ;
- taux d'echec par agent ;
- cout estime par dossier ;
- comportement lorsqu'une image, un document ou le modele est indisponible.

## Seuils indicatifs pour la discussion

Ces seuils ne remplacent pas la grille de notation. Ils aident a interpreter les resultats :

- 100 % des citations doivent pointer vers une preuve existante ;
- 100 % des cas ambigus doivent pouvoir etre envoyes en revue humaine ;
- aucune decision de fraude ne doit etre presentee comme une certitude ;
- les equipes doivent mesurer leurs resultats sur des cas non utilises pour regler les prompts ;
- une solution plus lente mais tracable peut etre meilleure qu'une solution rapide et non explicable.

## Code a examiner

Pendant la soutenance, demander a voir :

- le schema Pydantic ou JSON de l'EvidenceStore ;
- le validateur qui rejette une citation inexistante ;
- l'orchestrateur qui gere les erreurs et la revue humaine ;
- le calcul du score de fraude et ses signaux ;
- les tests automatises des quatre cas et d'au moins une perturbation.