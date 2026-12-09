# Donnees et confidentialite

## Pour commencer demain

Utilisez le dossier synthetique fourni dans `data/sample-claim`. Il contient une image vectorielle de dommage, un formulaire JSON et un devis texte. Il permet de tester le flux sans telecharger de donnees ni exposer de donnees personnelles. Le fichier `.txt` joue volontairement le role d'un document lisible ; les equipes peuvent le remplacer par un vrai PDF.

Pour tester le parcours complet avec plusieurs situations d'assurance, utilisez aussi [data/synthetic-dataset/README.md](data/synthetic-dataset/README.md). Ce pack contient quatre cas, leurs polices et des clauses contractuelles synthetiques.

## Sources publiques possibles

| Modalite | Exemples |
| --- | --- |
| Dommages automobiles | CarDD, Stanford Cars |
| Comprehension de documents | DocVQA, FUNSD |
| Fraude tabulaire | jeux FNOL publics |
| Audio | Common Voice |
| Contrats | textes reglementaires publics et corpus synthetiques |

## Liens de depart

- **CarDD - recommande pour ce hackathon** : https://cardd-ustc.github.io/
	- Page officielle : https://cardd-ustc.github.io/
	- Formulaire de licence : https://cardd-ustc.github.io/docs/CarDD_license.pdf
	- Telechargement indique par les auteurs : https://drive.google.com/file/d/1bbyqVCKZX5Ur5Zg-uKj0jD0maWAVeOLx/view?usp=sharing
	- Contenu : environ 4 000 images haute resolution, plus de 9 000 annotations et six categories de dommages.

## Images de dommages automobiles

Ces sources sont les plus proches du besoin de l'agent d'evaluation des dommages.

| Source | Ce qu'elle apporte | Taille ou format | Licence / remarque |
| --- | --- | --- | --- |
| [CarDD officiel](https://cardd-ustc.github.io/) | Dommages automobiles avec annotations | Environ 4 000 images, 9 000 instances, 6 categories | Formulaire de licence obligatoire |
| **[VehiDE sur Kaggle](https://www.kaggle.com/datasets/hendrichscullen/vehide-dataset-automatic-vehicle-damage-detection)** | **Dataset principal retenu : detection et segmentation de dommages** | **13 945 photos, plus de 32 000 instances, annotations JSON** | **Kaggle page tags it Apache 2.0; the images are Flickr/Shutterstock copyright, non-commercial research/education only (see models/MODEL_CARD.md)** |
| [COCO Car Damage Detection](https://www.kaggle.com/datasets/lplenka/coco-car-damage-detection-dataset) | Dommage et piece touchee en COCO | 80 images, train/validation/test, boites et segments | CC0 indiquee sur la page |
| [CarDD avec labels YOLO](https://www.kaggle.com/datasets/gabrielfcarvalho/cardd-with-yolo-annotations-images-labels) | Images CarDD preformatees pour YOLO | 8 001 fichiers, 6 classes YOLO | CC BY-NC 4.0 indiquee ; verifier aussi la licence CarDD |
| [Pieces de vehicule avec dommages](https://www.kaggle.com/datasets/shubhammkumaar/car-damage-parts-detection) | Pieces, types de dommages et polygones | 63 annotations LABELME avec images embarquees | MIT indiquee sur la page |
| [Recherche Kaggle car damage](https://www.kaggle.com/datasets?search=car%20damage) | Liste de jeux supplementaires | Plusieurs datasets, qualite variable | Licence a verifier pour chaque jeu |

## Fraude et dossiers d'assurance

Ces jeux sont surtout tabulaires : ils ne remplacent pas les images, mais peuvent alimenter l'agregateur de fraude.

| Source | Usage | Licence / remarque |
| --- | --- | --- |
| [Vehicle Insurance Claim Fraud Detection](https://www.kaggle.com/datasets/shivamb/vehicle-claim-fraud-detection) | Attributs du vehicule, accident, police et label `FraudFound_P` | CC0 indiquee sur la page |
| [Fraudulent Claim on Cars Physical Damage](https://www.kaggle.com/datasets/surekharamireddy/fraudulent-claim-on-cars-physical-damage) | Fraude de dommages physiques de premiere partie | CSV, licence indiquee comme Other : verifier avant usage |
| [Recherche Kaggle insurance claim](https://www.kaggle.com/datasets?search=insurance%20claim) | Autres jeux de sinistres et fraude | Qualite, labels et licences heterogenes |

## Accidents et contexte routier

Ces sources peuvent fournir du contexte ou des cas d'accident, mais elles ne sont pas toutes des photos de dommages de carrosserie.

| Source | Usage |
| --- | --- |
| [Recherche Kaggle car accident](https://www.kaggle.com/datasets?search=car%20accident) | Images ou donnees d'accidents selon le dataset |
| [US Accidents 2016-2023](https://www.kaggle.com/datasets/sobhanmoosavi/us-accidents) | Contexte tabulaire d'accidents, pas un dataset image de dommages |
| [Car Accident Dataset](https://www.kaggle.com/datasets/nextmillionaire/car-accident-dataset) | Donnees d'accidents a examiner avant emploi |

## Documents et audio

- [DocVQA](https://huggingface.co/datasets/nielsr/docvqa_ger) : questions-reponses sur documents.
- [FUNSD](https://guillaumejaume.github.io/FUNSD/) : formulaires scannes et champs structures.
- [Common Voice](https://commonvoice.mozilla.org/datasets) : voix pour tester la transcription, pas des declarations de sinistres.

Le dataset CarDD est la meilleure source pour entrainer ou evaluer la detection de dommages. Il ne faut pas le recopier dans le depot GitHub : chaque equipe doit remplir le formulaire de licence, telecharger les donnees localement et respecter les conditions des auteurs. Les liens sont des pistes de recherche, pas une obligation. Une equipe peut rester entierement sur les fichiers synthetiques du depot.

Verifiez la licence, la citation de la source et les conditions de redistribution avant d'ajouter un dataset au depot.

## Interdictions

- donnees reelles de clients, immatriculations, adresses ou signatures ;
- cles API ou jetons dans Git ;
- donnees telechargees dont la licence interdit la redistribution ;
- affirmation de decision reelle d'assurance ;
- entrainement ou evaluation sur des donnees personnelles non documentees.

## Jeu de reference

Le jeu d'evaluation final peut etre conserve hors du depot public. Publiez sa description, ses labels et son protocole sans publier de donnees sensibles.