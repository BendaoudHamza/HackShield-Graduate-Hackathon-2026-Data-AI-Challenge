# Conducteur de démonstration — VeriClaim (7 minutes)

Texte à dire à l'oral devant le jury, écran par écran, avec le minutage et les gestes. Le texte prononcé est entre guillemets. Vise un débit calme d'environ 130 mots par minute, pauses comprises.

**Notation des pauses**

- `/` : pause courte, une seconde. On respire.
- `//` : pause longue, deux secondes. On laisse le jury lire l'écran.
- *Italique* : geste ou action, rien n'est dit.

---

## Avant d'entrer en salle (hors chrono)

1. Régénérer les mesures, puis la démonstration, dans cet ordre : l'écran Évaluation lit les fichiers de `results/`.

   ```bash
   python -m tools.evaluate_claims
   ```

   ```bash
   python -m tools.fraud_benchmark
   ```

   ```bash
   python -m tools.demo --output demo-results
   ```

2. Ouvrir `demo-results/demo.html` dans le navigateur, en plein écran, sur l'écran **Accueil**. Zoom à 125 % pour que le fond de salle lise les chiffres. Les flèches du clavier changent d'écran.
3. Garder un second onglet ouvert sur le dossier `demo-results/` : c'est le plan B si la page ne s'affiche pas.
4. Chronomètre visible, posé à côté du clavier.

**Valeurs à dire, tirées des données et des mesures du dépôt**

| Sujet | Ce qu'on annonce |
| --- | --- |
| CLM-SYN-001 | Collision couverte, traitement automatique. Devis de 1 850 €, franchise de 300 €, montant éligible de 1 550 €. Clauses C-01 et C-05. Risque faible. |
| CLM-SYN-002 | Revue humaine. Pas de devis, et un choc avant déclaré alors que la vue du pare-chocs avant n'indique aucun dommage notable. Clauses C-03 et C-01. |
| CLM-SYN-003 | Montant déclaré de 9 800 € contre un devis de 1 850 €. Devis daté du 18 novembre, sinistre déclaré le 25 novembre. Score de fraude de 0,9, revue fraude. Clauses C-01 et C-04. |
| Tests | 54 tests automatiques, dont 11 sur l'interface ; 4 cas officiels sur 4, 9 perturbations sur 9. |
| Fraude | 240 dossiers de test générés : précision 0,70, rappel 0,68 au seuil 0,5 ; 14 % des dossiers honnêtes envoyés en revue. |
| VehiDE | 40 photos, 117 annotations, 149 prédictions. 1 correspondance à IoU 0,30, zéro à IoU 0,50. |

Si `python -m tools.fraud_benchmark` affiche d'autres chiffres, dire ceux de l'écran.

---

## 0:00 – 0:40 · Écran 1 : Accueil (40 s)

*Se placer face au jury, pas face à l'écran. Écran Accueil affiché.*

> « Bonjour. / Un gestionnaire de sinistres auto croise des photos, une déclaration, un devis et un contrat. / C'est long, et chaque conclusion doit pouvoir être vérifiée. //
>
> VeriClaim transforme un dossier de sinistre en dossier de décision. / Chaque pièce devient une preuve numérotée, dans un registre de preuves. / Un arbitre décide à partir de ce registre seulement, sans jamais voir les pièces brutes. / Et chaque décision cite ses preuves et ses clauses de contrat. //
>
> Je vais vous montrer trois choses : / la lecture d'un devis scanné, / un dossier normal, / et un dossier suspect. »

*Montrer de la main les deux dossiers de l'écran Accueil, puis cliquer sur « Suivant ».*

---

## 0:40 – 1:30 · Écran 2 : Scan OCR (50 s)

*Écran Scan OCR. Pointer d'abord le document scanné, puis le texte reconnu.*

> « Premier cas : / le devis arrive sous forme de PDF scanné. / C'est une image, il n'y a aucun texte à copier. //
>
> Ce scan est une variante du dossier 001. / Il a été ajouté pour la démonstration : / il ne fait pas partie des quatre cas officiels. //
>
> L'O-C-R tourne en local, avec Tesseract. / Aucune pièce ne quitte la machine. / »

*Pointer, dans le texte reconnu, le montant puis la date.*

> « Le système retrouve le montant total, / mille huit cent cinquante euros, / et la date du dix-huit novembre deux mille vingt-six. //
>
> Le montant et la date doivent avoir chacun une valeur unique. / Sinon, le dossier part chez un humain au lieu d'être décidé. »

*Cliquer sur « Suivant ».*

---

## 1:30 – 2:45 · Écran 3 : Arbitrage du dossier 001 (75 s)

*Écran Arbitrage 001. Pointer d'abord les identifiants de preuve en bas de l'écran.*

> « Dossier 001, / la variante scannée du premier dossier officiel. / Une collision le dix-sept novembre, / avec une photo et un devis. //
>
> Voici le registre de preuves. / Chaque ligne a un identifiant : / la déclaration, / le devis, / les termes de la police, / l'image, / et chaque clause du contrat. //
>
> Pour l'image, nous sommes prudents. / C'est une illustration synthétique, / et nous ne lisons que ses annotations. / Ici, elles confirment la zone du devis : / la portière avant gauche. »

*Pointer la décision, puis les citations.*

> « La décision : / collision couverte, / traitement automatique. //
>
> Le devis est de mille huit cent cinquante euros. / La franchise de la police est de trois cents euros. / Le montant éligible est donc de mille cinq cent cinquante euros. //
>
> L'arbitre cite la clause C-01 pour la garantie collision, / et la clause C-05 pour la franchise. / Avant d'afficher la décision, le code vérifie que chaque identifiant cité existe vraiment dans le registre. / Une citation inventée fait rejeter la décision. //
>
> Risque de fraude : / faible. »

*Cliquer sur « Suivant ».*

---

## 2:45 – 4:05 · Écran 4 : Fraude, dossier 003 (80 s)

*Écran Fraude 003. Marquer un temps avant de parler.*

> « Dossier 003. / Il est officiel, nous ne l'avons pas modifié. //
>
> Il contient la même photo et le même devis que le 001. / La date de sinistre, la police et le montant déclaré changent. »

*Pointer les deux signaux, l'un après l'autre.*

> « Premier signal : / le client déclare neuf mille huit cents euros, / alors que le devis dit mille huit cent cinquante. //
>
> Deuxième signal : / le devis est daté du dix-huit novembre, / mais le sinistre est déclaré le vingt-cinq. / Le devis existe donc avant l'accident. //
>
> Score de fraude : / zéro virgule neuf. »

*Pointer la route « revue fraude » et les citations.*

> « Le système ne refuse pas le dossier, / et il ne l'accepte pas non plus. / Il l'envoie en revue fraude, / en citant C-01 et C-04. //
>
> La clause C-04 dit précisément qu'un signal de fraude n'est pas, à lui seul, une preuve de fraude. / Un score élevé n'accuse personne. / Il dit seulement : / un humain doit regarder ce dossier. //
>
> Le score additionne quatre règles lisibles. / Chacune donne une phrase et les preuves qui la justifient. »

*Cliquer sur « Suivant ».*

---

## 4:05 – 4:50 · Écran 5 : Courriers (45 s)

*Ouvrir le projet 001. Pointer la référence, le montant et le statut de projet.*

> « Nous produisons aussi un projet de courrier, / depuis la décision et ses preuves. / Pour le dossier 001, / il reprend le devis, la franchise / et les mille cinq cent cinquante euros pris en charge. / Un gestionnaire le valide avant envoi. »

*Replier le courrier 001, ouvrir le courrier 003 et laisser cinq secondes de lecture.*

> « Pour le dossier 003, / le courrier annonce des vérifications complémentaires, / sans jamais parler de fraude. / Un test le vérifie. »

*Cliquer sur « Suivant ».*

---

## 4:50 – 6:30 · Écran 6 : Évaluation (100 s)

*Écran Évaluation. Pointer d'abord les quatre cas officiels.*

> « Le bilan. / Sur les quatre cas officiels, / le dossier normal est accepté, / le dossier incomplet part en revue humaine, / le dossier suspect part en revue fraude, / et la panne mécanique est refusée avec la clause C-02. //
>
> Le dossier incomplet est aussi recoupé avec son image : / le client déclare un choc avant, / mais la vue du pare-chocs avant n'indique aucun dommage. / Le gestionnaire reçoit les deux motifs. //
>
> Cinquante-quatre tests automatiques passent, / et neuf dossiers volontairement abîmés / donnent le comportement attendu. »

*Pointer la ligne Fraude.*

> « Nous avons mesuré les règles de fraude / sur deux cent quarante dossiers de test générés. / Soixante-dix pour cent de précision, / soixante-huit pour cent de rappel. / Ces dossiers sont construits par nous : / ils montrent où le système se trompe, / pas sa performance réelle. //
>
> Maintenant, ce qui ne marche pas encore. »

*Pointer le bloc VehiDE. Ralentir.*

> « Nous avons entraîné un petit détecteur de dommages sur des photos réelles du jeu VehiDE. / Nous l'avons testé sur quarante photos, / qui contiennent cent dix-sept dommages annotés. //
>
> Le détecteur a proposé cent quarante-neuf zones. / Une seule correspond à un vrai dommage. / Ce détecteur n'est pas utilisable aujourd'hui, / et il ne participe à aucune décision. »

---

## 6:30 – 7:00 · Conclusion (30 s)

*Revenir face au jury. Ne plus toucher au clavier.*

> « Pour conclure. / VeriClaim décide seulement quand les preuves le permettent, / il cite chaque preuve, / et il passe la main à un humain dès qu'il y a un doute ou un risque. //
>
> La prochaine étape est un détecteur préentraîné à affiner, / mesuré sur VehiDE avec le même protocole, / avant de lui confier la moindre décision. //
>
> Merci. / Nous répondons à vos questions. »

*Fin du chrono : 7:00.*

---

## Repères de minutage

| Repère | Si tu es en retard | Si tu es en avance |
| --- | --- | --- |
| 1:30, entrée dans Arbitrage 001 | Sauter la phrase sur les annotations de l'image | Laisser le jury lire le registre, deux secondes de plus |
| 2:45, entrée dans Fraude 003 | Sauter « Le score additionne quatre règles lisibles » | Rien à ajouter, garder les pauses |
| 4:05, entrée dans Courriers | Montrer seulement le courrier 003 | Lire la phrase d'ouverture du courrier 003 |
| 4:50, entrée dans Évaluation | Sauter le passage sur les cinquante-quatre tests | Pointer un `evidence_id` cité et son texte |
| 6:30, conclusion | Garder uniquement la première et la dernière phrase | Rien à ajouter |

**Ne jamais couper** : le passage VehiDE avec ses chiffres, la phrase « un score élevé n'accuse personne », et « ces dossiers sont construits par nous ».

## Plan B

- **`demo.html` ne s'ouvre pas** : passer sur l'onglet `demo-results/` et montrer `scan.json`, `fraude.json` et les deux lettres. Le texte ne change pas : on lit la décision, les citations et le score dans le JSON.
- **L'O-C-R échoue en direct** : dire « l'O-C-R a besoin des données de langue Tesseract en local ; le résultat de la répétition est dans demo-results », puis passer directement à l'écran 3. On gagne 30 secondes, à garder pour l'évaluation.

## Réponses courtes si le jury demande

- **Qu'est-ce qui est déterministe ?** L'extraction du formulaire et du devis, les règles de fraude, la cohérence des images, l'arbitre, la vérification des citations et les lettres. L'OCR et le détecteur utilisent des modèles appris.
- **Comment l'arbitre est-il aveugle ?** Il reçoit uniquement le registre de preuves, jamais les fichiers. Toutes ses citations doivent exister dans ce registre.
- **Pourquoi un seuil de fraude à 0,5 ?** Le réglage par F1 choisissait 0,3 : 83 % des fraudes repérées, mais un assuré honnête sur quatre envoyé en revue fraude. À 0,5, c'est un sur sept. Pour une accusation, même provisoire, nous préférons la précision.
- **Une image contradictoire augmente-t-elle le score de fraude ?** Non. Une contradiction d'image ou une photo inexploitable mène à une revue humaine, jamais à une revue fraude.
- **Pourquoi présenter un détecteur qui ne marche pas ?** Parce que nous l'avons mesuré et que nous ne l'utilisons pas. Annoncer ce chiffre vaut mieux que de cacher la modalité.
- **Les données de démonstration et de test sont-elles les mêmes ?** Les quatre cas officiels servent aux deux. Le PDF scanné est une variante ajoutée. Les règles de fraude sont mesurées sur 240 dossiers générés, séparés des 120 qui ont servi à choisir le seuil. VehiDE est évalué sur 40 photos tenues à part de l'entraînement.
