# Conducteur de démonstration — VeriClaim (7 minutes)

Démonstration **en direct dans l'interface Streamlit**, avec `demo.html` comme plan B. Texte à dire à l'oral devant le jury, étape par étape, avec le minutage et les gestes. Le texte prononcé est entre guillemets. Vise un débit calme d'environ 130 mots par minute, pauses comprises.

**Notation des pauses**

- `/` : pause courte, une seconde. On respire.
- `//` : pause longue, deux secondes. On laisse le jury lire l'écran.
- *Italique* : geste ou action, rien n'est dit.

---

## Avant d'entrer en salle (hors chrono)

1. Régénérer les mesures, puis la page de secours, dans cet ordre : l'écran Évaluation de `demo.html` lit les fichiers de `results/`.

   ```bash
   python -m tools.evaluate_claims
   ```

   ```bash
   python -m tools.fraud_benchmark
   ```

   ```bash
   python -m tools.demo --output demo-results
   ```

2. Lancer l'interface, puis ouvrir http://localhost:8501 en plein écran, zoom à 125 %.

   ```bash
   streamlit run streamlit_app.py
   ```

3. **Chauffer l'interface** : en mode **Dossier officiel**, afficher une fois 001, 002, 003 et 004. Les analyses officielles sont mises en cache ; en direct, chaque dossier s'affiche alors sans attente. Revenir sur 003.
4. Préparer l'explorateur de fichiers sur deux pièces, prêtes à glisser dans la zone de dépôt :
   - `fichiers-de-test/devis-scanne.pdf` (devis scanné synthétique, il passe par l'OCR) ;
   - `data/raw/demo-photos/portiere-enfoncee.jpg` (vraie photo VehiDE, plaque et incrustations floutées, **non versionnée**). Elle n'est pas sur GitHub : si la soutenance se fait sur une autre machine, la copier avant avec une clé USB. Si elle manque quand même, faire la démo avec le devis seul (même résultat, 1 550 €) et sauter l'onglet Images. Ne jamais montrer `photo-voiture.jpg`, un dessin fait pour les tests.
5. Second onglet : `demo-results/demo.html`, ouvert sur l'écran **Évaluation**. C'est la page des chiffres, et le plan B complet.
6. Chronomètre visible, posé à côté du clavier.

**Valeurs à dire, tirées des données et des mesures du dépôt**

| Sujet | Ce qu'on annonce |
| --- | --- |
| Nouveau dossier (en direct) | Devis scanné `devis-scanne.pdf` et vraie photo de portière enfoncée. Collision couverte, traitement automatique. Devis de 1 850 €, franchise de 300 €, montant éligible de 1 550 €. Clauses C-01 et C-05. Risque faible. |
| CLM-SYN-002 | Revue humaine. Pas de devis, et un choc avant déclaré alors que la vue du pare-chocs avant n'indique aucun dommage notable. Clauses C-03 et C-01. |
| CLM-SYN-003 | Montant déclaré de 9 800 € contre un devis de 1 850 €. Devis daté du 18 novembre, sinistre déclaré le 25 novembre. Score de fraude de 0,9, revue fraude. Clauses C-01 et C-04. |
| Tests | 56 tests automatiques, dont 13 sur l'interface ; 4 cas officiels sur 4, 9 perturbations sur 9. |
| Fraude | 240 dossiers de test générés : précision 0,70, rappel 0,68 au seuil 0,5 ; 14 % des dossiers honnêtes envoyés en revue. |
| VehiDE | 40 photos tenues à part, 117 dommages annotés. Détecteur classique : 149 zones, 1 juste. YOLOv8n affiné : 47 zones, 31 justes à IoU 0,50 (66 % de précision), 31 dommages trouvés sur 117 (26 %). |

Si `python -m tools.fraud_benchmark` affiche d'autres chiffres, dire ceux de l'écran.

---

## 0:00 – 0:40 · Accueil (40 s)

*Se placer face au jury, pas face à l'écran. Interface ouverte sur **Nouveau dossier**, formulaire vide.*

> « Bonjour. / Un gestionnaire de sinistres auto croise des photos, une déclaration, un devis et un contrat. / C'est long, et chaque conclusion doit pouvoir être vérifiée. //
>
> VeriClaim transforme un dossier de sinistre en dossier de décision. / Chaque pièce devient une preuve numérotée, dans un registre de preuves. / Un arbitre décide à partir de ce registre seulement, sans jamais voir les pièces brutes. / Et chaque décision cite ses preuves et ses clauses de contrat. //
>
> Tout tourne en local : / aucune pièce ne quitte la machine. / Je vais traiter un dossier devant vous. »

---

## 0:40 – 2:10 · Nouveau dossier en direct (90 s)

*Montrer le formulaire : collision du 17/11/2026, 1 850 € déclarés, police POL-SYN-AUTO-001.*

> « Un assuré déclare une collision le dix-sept novembre, / mille huit cent cinquante euros. / Il envoie deux pièces : / un devis scanné, / et une vraie photo de sa portière. »

*Glisser `devis-scanne.pdf` et `portiere-enfoncee.jpg` dans la zone de dépôt, puis cliquer sur **Analyser le dossier**. Faire défiler jusqu'à « Nouveau dossier · résultat de ton analyse ».*

> « Le devis est une image : / il n'y a aucun texte à copier. / L'O-C-R le lit en local, avec Tesseract. / Le montant et la date doivent avoir chacun une valeur unique, / sinon le dossier part chez un humain. //
>
> La décision : / collision couverte, / traitement automatique. / Mille huit cent cinquante euros de devis, / moins trois cents euros de franchise : / mille cinq cent cinquante euros pris en charge. »

*Pointer le bloc « Pourquoi cette décision », puis les badges C-01 et C-05.*

> « Chaque raison cite ses preuves, / et les clauses C-01 pour la garantie, C-05 pour la franchise. / Avant d'afficher la décision, le code vérifie que chaque identifiant cité existe dans le registre. / Une citation inventée fait rejeter la décision. »

*Ouvrir l'onglet **Images**. Laisser la photo à l'écran deux secondes.*

> « La photo est analysée, / et nous sommes honnêtes sur ce qu'on en tire : / elle est jugée exploitable, / mais la zone du dommage reste indéterminée. / Notre détecteur n'est pas assez fiable pour décider, / j'y reviens dans le bilan. »

---

## 2:10 – 3:30 · Dossier suspect : officiel 003 (80 s)

*Cliquer sur **Dossier officiel**, choisir **CLM-SYN-003**. Marquer un temps avant de parler : le bandeau prune s'affiche.*

> « Dossier 003. / Il est officiel, nous ne l'avons pas modifié. //
>
> Premier signal : / le client déclare neuf mille huit cents euros, / alors que le devis dit mille huit cent cinquante. //
>
> Deuxième signal : / le devis est daté du dix-huit novembre, / mais le sinistre est déclaré le vingt-cinq. / Le devis existe donc avant l'accident. //
>
> Score de fraude : / zéro virgule neuf. »

*Pointer le bandeau « Revue fraude », puis la phrase sous les raisons.*

> « Le système ne refuse pas le dossier, / et il ne l'accepte pas non plus. / Il l'envoie en revue fraude, / en citant C-04. //
>
> La clause C-04 dit qu'un signal de fraude n'est pas, à lui seul, une preuve. / Un score élevé n'accuse personne. / Il dit seulement : / un humain doit regarder ce dossier. »

*Ouvrir l'onglet **Fraude 2/4**.*

> « Le score additionne quatre règles lisibles. / Deux se déclenchent ici, / chacune avec sa phrase et ses preuves. »

---

## 3:30 – 4:15 · Dossier incomplet : officiel 002 (45 s)

*Choisir **CLM-SYN-002**, puis ouvrir l'onglet **Images**.*

> « Dossier 002 : / pas de devis, / et un choc avant déclaré, / alors que la vue du pare-chocs avant n'indique aucun dommage notable. //
>
> Le système ne tranche pas. / Il passe la main à un gestionnaire, / avec les deux motifs et les clauses C-03 et C-01. »

---

## 4:15 – 4:50 · Courrier (35 s)

*Revenir sur **CLM-SYN-003**, ouvrir l'onglet **Lettre**. Laisser cinq secondes de lecture.*

> « Nous produisons aussi un projet de courrier, / depuis la décision et ses preuves. / Pour le dossier 003, / il annonce des vérifications complémentaires, / sans jamais parler de fraude. / Un test le vérifie. / Un gestionnaire valide le courrier avant envoi. »

---

## 4:50 – 6:30 · Évaluation (100 s)

*Passer sur l'onglet `demo.html`, écran **Évaluation**. Pointer d'abord les quatre cas officiels.*

> « Le bilan. / Sur les quatre cas officiels, / le dossier normal est accepté, / le dossier incomplet part en revue humaine, / le dossier suspect part en revue fraude, / et la panne mécanique est refusée avec la clause C-02. //
>
> Cinquante-six tests automatiques passent, / dont treize qui pilotent l'interface elle-même, / et neuf dossiers volontairement abîmés / donnent le comportement attendu. »

*Pointer la ligne Fraude.*

> « Nous avons mesuré les règles de fraude / sur deux cent quarante dossiers de test générés. / Soixante-dix pour cent de précision, / soixante-huit pour cent de rappel. / Ces dossiers sont construits par nous : / ils montrent où le système se trompe, / pas sa performance réelle. //
>
> Maintenant, ce qui ne marche pas encore. »

*Pointer le bloc VehiDE. Ralentir.*

> « Pour les photos réelles, / nous avons mesuré deux détecteurs de dommages sur quarante photos du jeu VehiDE, / tenues à part de l'entraînement, / avec cent dix-sept dommages annotés. //
>
> Le premier, un détecteur classique, / a proposé cent quarante-neuf zones. / Une seule était juste. //
>
> Alors nous avons affiné un modèle préentraîné, YOLO, / sur mille deux cents photos, / en moins de deux heures, sur un simple processeur. / Deux zones proposées sur trois sont justes. / Mais il ne trouve qu'un dommage sur quatre. //
>
> C'est un vrai progrès, / mais pas assez pour décider. / C'est pour ça que la photo de tout à l'heure reste en zone indéterminée : / le détecteur ne participe à aucune décision. »

---

## 6:30 – 7:00 · Conclusion (30 s)

*Revenir face au jury. Ne plus toucher au clavier.*

> « Pour conclure. / VeriClaim décide seulement quand les preuves le permettent, / il cite chaque preuve, / et il passe la main à un humain dès qu'il y a un doute ou un risque. //
>
> La prochaine étape : / entraîner ce détecteur plus longtemps, sur toutes les photos VehiDE et sur carte graphique, / et ne le brancher sur la décision que quand il trouvera la plupart des dommages. //
>
> Merci. / Nous répondons à vos questions. »

*Fin du chrono : 7:00.*

---

## Repères de minutage

| Repère | Si tu es en retard | Si tu es en avance |
| --- | --- | --- |
| 0:40, nouveau dossier | Glisser les deux pièces pendant la phrase d'introduction | Ouvrir l'onglet Preuves et pointer la page OCR du devis |
| 2:10, dossier 003 | Sauter l'onglet Fraude 2/4 | Pointer les deux preuves citées sous chaque raison |
| 3:30, dossier 002 | Sauter ce dossier : le dire en une phrase pendant le bilan | Montrer l'onglet Preuves du 002 |
| 4:15, courrier | Sauter le courrier | Lire la phrase d'ouverture du courrier |
| 4:50, évaluation | Sauter le passage sur les cinquante-six tests | Rien à ajouter, garder les pauses |
| 6:30, conclusion | Garder uniquement la première et la dernière phrase | Rien à ajouter |

**Ne jamais couper** : le passage VehiDE avec ses chiffres, la phrase « un score élevé n'accuse personne », et « ces dossiers sont construits par nous ».

## Plan B

- **L'interface ne démarre pas ou se fige** : passer sur `demo-results/demo.html` et dérouler ses écrans dans le même ordre (Scan OCR, Arbitrage 001, Fraude 003, Courriers, Évaluation). Le texte reste le même, sauf la photo réelle : dire « le dossier de l'interface ajoute une vraie photo, montrée dans le rapport, section 2 ».
- **L'OCR échoue en direct** : retirer `devis-scanne.pdf`, déposer `fichiers-de-test/devis-ok.txt` à la place et relancer l'analyse. Dire « l'O-C-R a besoin des données de langue Tesseract en local ; le résultat de la répétition est dans demo-results ». Même décision, 1 550 €.
- **L'analyse est lente** : pendant l'attente, dire la phrase sur le registre de preuves. Les dossiers officiels, eux, sont déjà en cache.
- **`demo.html` ne s'ouvre pas** : dire les chiffres du tableau « Valeurs à dire » ci-dessus, et montrer `results/` dans l'explorateur.

## Réponses courtes si le jury demande

- **Qu'est-ce qui est déterministe ?** L'extraction du formulaire et du devis, les règles de fraude, la cohérence des images, l'arbitre, la vérification des citations et les lettres. L'OCR et le détecteur utilisent des modèles appris.
- **Comment l'arbitre est-il aveugle ?** Il reçoit uniquement le registre de preuves, jamais les fichiers. Toutes ses citations doivent exister dans ce registre.
- **Pourquoi un seuil de fraude à 0,5 ?** Le réglage par F1 choisissait 0,3 : 83 % des fraudes repérées, mais un assuré honnête sur quatre envoyé en revue fraude. À 0,5, c'est un sur sept. Pour une accusation, même provisoire, nous préférons la précision.
- **Une image contradictoire augmente-t-elle le score de fraude ?** Non. Une contradiction d'image ou une photo inexploitable mène à une revue humaine, jamais à une revue fraude.
- **Pourquoi le détecteur ne décide-t-il pas ?** Le YOLOv8n affiné a 66 % de précision mais 26 % de rappel sur 40 photos : il rate trois dommages sur quatre. Le seuil de confiance (0,25, la valeur par défaut) a été fixé avant le test.
- **Pourquoi garder le détecteur classique dans le rapport ?** C'est notre point de départ mesuré : il montre le gain réel du modèle préentraîné, avec le même protocole.
- **Les données de démonstration et de test sont-elles les mêmes ?** Les quatre cas officiels servent aux deux. Le PDF scanné est une variante ajoutée. Les règles de fraude sont mesurées sur 240 dossiers générés, séparés des 120 qui ont servi à choisir le seuil. VehiDE est évalué sur 40 photos tenues à part de l'entraînement.
