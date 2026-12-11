# Démonstration guidée · 6 minutes

Ouvrir `demonstration.html` avant le début. Les sorties intégrées et les six captures fonctionnent hors ligne. Pour une démonstration en direct, démarrer aussi les trois services et ouvrir le portail client et le portail agent dans deux onglets.

| Temps | Action à l’écran | Commentaire pour le jury |
|---|---|---|
| 0:00–0:50 | Déplier « Dossier accepté · Déclaration ». Montrer la police, la date, le montant et le devis du dossier 001. | Le client déclare un choc latéral le 17 novembre. Le devis du lendemain s’élève à 1 850 €. Après dépôt, une référence lui donne accès au suivi. |
| 0:50–1:30 | Afficher la fiche agent puis le suivi client. | Le gestionnaire peut télécharger la pièce et motiver sa décision. Dans cette version, c’est sa saisie qui apparaît dans le portail. Nous allons maintenant examiner les résultats enregistrés par les API sur le cas de référence. |
| 1:30–2:35 | Sélectionner 001, ouvrir les observations, le raisonnement contractuel puis l’EvidenceStore transmis à l’arbitre. | Retrouver la déclaration, le texte du devis et l’observation synthétique de la portière. Repérer les identifiants repris dans C-01 et C-05. La période de validité couvre la date déclarée. La franchise de la police est de 300 €. |
| 2:35–3:15 | Afficher la décision et la lettre de 001. | L’arbitre propose 1 550 €. Montrer la différence entre le montant demandé, le montant éligible et une indemnisation effectivement payée. Le rédacteur produit un brouillon à partir de la décision. |
| 3:15–4:15 | Sélectionner 003, ouvrir « Risque et signaux », puis « Audit » et « Décision ». | Le même devis indique 1 850 €, alors que 9 800 € sont déclarés. L’écart est de 7 950 € et le devis précède le sinistre de sept jours. Le score de règles atteint 0,8 pour un seuil de 0,7. Le système demande une revue fraude. |
| 4:15–5:15 | Sélectionner « Devis retiré du dossier 001 ». Ouvrir l’ingestion, puis la lettre. Montrer ensuite « Date illisible ». | Une pièce retirée produit une erreur localisée et conserve un dossier exploitable en revue humaine. Une date invalide bloque l’ingestion avant toute conclusion. La panne mécanique du dossier 004 illustre séparément l’exclusion C-02. |
| 5:15–6:00 | Ouvrir l’autoévaluation. Montrer le premier passage Docker, sa relance et la matrice de confusion du boosting. | Quatre routes sur quatre sont correctes en local. Avec le LLM, le premier passage réussit trois cas sur quatre et l’arbitre choisit la revue humaine pendant son indisponibilité. Le boosting reste expérimental avec 624 fausses alertes sur son test séparé. La prochaine intégration concerne l’extraction réelle des images et le passage du portail aux agents. |

### Pendant les questions

- **Calcul déterministe.** Les règles vérifient les dates, l’écart de montant et la franchise. Le LLM peut compléter les explications et proposer des sorties structurées.
- **Citation inventée.** Examiner les tests de `backend/tests/test_arbitration.py` et le contrôle de citations dans `backend/app/services/arbitration.py`. Le rapport de validation vérifie aussi que les identifiants cités existent et que les clauses figurent dans le contrat fourni.
- **Revue obligatoire.** Une preuve essentielle absente, une contradiction matérielle ou un arbitrage LLM indisponible dans le mode qui l’utilise conduisent à la revue. Le score élevé ne suffit pas pour conclure à une fraude.
