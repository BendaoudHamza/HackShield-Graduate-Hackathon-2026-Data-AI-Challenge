# Kit de test VeriClaim (donnees fictives)

Photos fournies (licence MIT, dataset HuggingFace DrBimmer/comprehensive-car-damage) :
- photo_avant.jpg   -> case "Photo du dommage" (pare-chocs avant fissure)
- photo_avant_2.jpg -> optionnel, case "Avant"
(Ce ne sont pas des Toyota : le systeme ne verifie pas la marque sur la photo.)

## Dossier 1 - CORRECT  (attendu : VERIFIE)
Police : POL-SYN-AUTO-001 | Date du sinistre : 2026-08-02 | Type : collision
Montant des degats : 4080 | Devise : EUR | Remboursement demande : 3780
Immatriculation : 12345-A-6 | Marque / modele : Toyota Corolla
Zone endommagee : pare-choc avant, calandre, phare avant gauche
Date du devis : 2026-08-05 | Vehicule assure : A | [x] Accident avec un autre vehicule
Description : Choc avant contre le vehicule B qui n'a pas respecte la priorite, Avenue Hassan II, Rabat.
Fichiers : photo_avant.jpg -> Photo du dommage ; devis.pdf (ou devis.png) -> Devis de reparation ;
constat.png -> Constat amiable ; contrat.txt -> Contrat ; carte_grise.png -> Carte grise (specimen fictif)

## Dossier 2 - FAUX  (attendu : RISQUE ELEVE)
Memes valeurs que le dossier 1, SAUF :
Montant des degats : 7000 | Remboursement demande : 5940 | Date du devis : 2026-07-28
Fichiers : les memes noms, mais ceux du dossier 2_dossier_faux

Pieges caches dans le dossier 2 :
- devis date du 28/07/2026, AVANT l'accident du 02/08/2026
- devis pour pare-chocs ARRIERE, feu arriere, hayon alors que le choc est a l'AVANT
- immatriculation du devis 98765-B-2 et carte grise 55555-C-9 (Dacia) au lieu de 12345-A-6 (Toyota)
- somme des lignes 4550 mais total HT ecrit 4950
- montant reclame 7000 > devis 5940
- remboursement demande 5940 = franchise de 300 EUR oubliee

Note : le message orange "Document incertain" sous le devis n'est qu'un controle rapide ; il ne bloque pas l'envoi.
Le constat est lu SANS NuExtract3 : OCR local RapidOCR + lecture de la mise en page du formulaire
(date, heure, lieu, vehicules A/B, immatriculations, assureurs, polices, conducteurs, cases cochees A=2 / B=21,
signatures). Verification en ligne de commande : python eval/run_test_kit.py

Piece d'identite : retiree du formulaire (non necessaire).

## Declaration audio (v4)

Chaque dossier contient `declaration_audio.txt` : la transcription d'une declaration orale (a joindre dans le champ
« Declaration audio », ou a remplacer par un enregistrement wav/mp3 si faster-whisper est installe).
* Dossier 1 : coherent (2 aout 2026, choc avant) -> aucune contradiction.
* Dossier 2 : l'assure dit « le 28 juillet » et « a l'arriere » -> `audio_date_mismatch` + `audio_zone_mismatch`.
