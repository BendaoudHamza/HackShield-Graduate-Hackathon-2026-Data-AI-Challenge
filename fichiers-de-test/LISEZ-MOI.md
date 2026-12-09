# Fichiers de test pour l'interface VeriClaim

Tous ces fichiers sont **synthétiques** : générés par `python -m tools.make_test_files`. Aucun vrai véhicule, garage ou assuré.

## Comment tester

1. Lancer l'interface : `streamlit run streamlit_app.py`, puis ouvrir http://localhost:8501.
2. Cliquer sur **Nouveau dossier**.
3. Garder les valeurs par défaut du formulaire, sauf indication contraire dans le tableau :
   - date du sinistre : **17/11/2026** ;
   - type : **Collision** ;
   - montant déclaré : **1850** ;
   - police : **POL-SYN-AUTO-001**, avec une franchise de 300 € ;
   - description : **Lateral impact while parking.**
4. Cliquer sur **Upload** et choisir les fichiers indiqués. **Ctrl + clic** permet d'en sélectionner plusieurs.
5. Laisser **« Pièces d'exemple du dépôt » vide**, puis cliquer sur **Analyser le dossier**.

## Les tests

| N° | Fichiers à déposer | À changer dans le formulaire | Résultat attendu |
| --- | --- | --- | --- |
| 1 | `devis-ok.txt` | — | **Couvert**, 1 550 € |
| 2 | `devis-ok.txt` + `photo-voiture.jpg` | — | **Couvert**, 1 550 € ; la photo est jugée exploitable |
| 3 | `devis-ok.txt` + `damage-left-side.svg` | — | **Couvert**, 1 550 € ; l'image confirme la zone |
| 4 | `devis-ok.pdf` | — | **Couvert**, 1 550 € ; le devis est lu dans le PDF |
| 5 | `devis-scanne.pdf` | — | **Couvert**, 1 550 € ; le scan est lu par l'OCR |
| 6 | `devis-centimes.txt` | Montant : **2340** | **Couvert**, **2 040,50 €** |
| 7 | `devis-incomplet.txt` | — | **Revue humaine** : le montant et la date manquent |
| 8 | `devis-avant-accident.txt` | — | **Revue fraude** : le devis date du 01/11, avant l'accident |
| 9 | `devis-autre-zone.txt` | — | **Revue fraude** : le devis répare l'arrière, l'accident est latéral |
| 10 | `devis-ok.txt` | Montant : **6000** | **Revue fraude** : 6 000 € déclarés pour un devis de 1 850 € |
| 11 | `devis-ok.txt` + `photo-sombre.jpg` | — | **Revue humaine** : photo trop sombre, à redemander |
| 12 | `devis-ok.txt` + `photo-trop-petite.jpg` | — | **Revue humaine** : photo trop petite |
| 13 | `devis-ok.txt` + `photo-sans-detail.jpg` | — | **Revue humaine** : photo sans détail |
| 14 | `devis-ok.txt` + `photo-cassee.jpg` | — | **Revue humaine** : fichier illisible |
| 15 | `devis-ok.txt` + `photo-voiture.jpg` + `photo-sombre.jpg` | — | **Couvert**, 1 550 € : la bonne photo suffit, la photo sombre est seulement signalée |
| 16 | `devis-ok.txt` + `devis-ok.pdf` | — | **Revue humaine** : deux devis pour un même dossier |
| 17 | `damage-front-bumper.svg`, sans devis | Description : **Front impact at low speed.** | **Revue humaine** : devis manquant, et le pare-chocs ne montre aucun dommage |
| 18 | `devis-ok.txt` | Type : **Panne mécanique** | **Non couvert**, clause C-02 |
| 19 | `devis-ok.txt` | Police : **POL-INCONNUE** | **Revue humaine** : police introuvable |
| 20 | `devis-ok.txt` | Description : **vide** | **Revue humaine** : la clause C-03 exige une description |

À savoir :
- **La date du sinistre doit précéder celle du devis.** Sinon, le dossier part en revue fraude.
- **Une photo réelle** n'est jugée que sur sa qualité : taille, luminosité, contraste. Le système ne prétend pas voir le dommage dessus.
- **Un score de fraude élevé n'accuse personne** : il envoie le dossier à un gestionnaire, jamais en refus.
