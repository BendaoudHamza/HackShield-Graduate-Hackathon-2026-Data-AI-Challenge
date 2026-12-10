# Verification documentaire (constat, devis, contrat, photos)

Tout tourne **en local**. Aucune API externe : `vericlaim/docai.py` refuse toute adresse qui n'est ni `127.0.0.1` ni une IP privee (`assert_local`, teste).

## Chaine

```
constat  ─┐  Qwen3-VL-8B + LoRA constat (GPU)  ->  NuExtract3 (CPU/GPU)  ->  OCR : detection du formulaire seulement
devis    ─┤  NuExtract3  ->  OCR / regex (lignes non utilisees pour les calculs)
contrat  ─┤  NuExtract3  ->  texte + regex (franchise, dates, n° de police, exclusions)
carte grise / piece d'identite ─┘  NuExtract3 -> regex
photos   ─── YOLO11m (CarDD) + YOLOv8s-seg (VehiDE, best.pt) + YOLO11n-seg (23 pieces)
                     │
                     ▼
   vericlaim/verification.py : moteur de controles croises (regles DAT, CON, DEV, VIS, IDN, CTR, FIN)
   vericlaim/bareme.py       : bareme CID Maroc (19 cas, source expertiz.ma) -> proposition A/B
   config/scoring.json       : poids, penalites, seuils (modifiables sans code)
                     │
                     ▼
   score 0-100 + statut VERIFIED / NEEDS_REVIEW / HIGH_RISK / INCOMPLETE
   + alertes (document, page, valeur, confiance, regle, action) + EvidenceStore -> arbitre aveugle
```

Chaque champ extrait : `{"value", "confidence", "page", "method"}`. La confiance est **heuristique** (a priori du modele x validite du format), pas une probabilite calibree. Un champ vide ou illisible vaut `null` ; rien n'est devine, et une saisie manuelle ne remplace jamais un document absent (`DOC-01`).

## Modeles

| Role | Modele | Licence | Materiel | Statut dans ce depot |
|---|---|---|---|---|
| Devis, contrat, constat (repli) | `numind/NuExtract3` GGUF Q4_K_M + mmproj (llama.cpp) | Apache-2.0 | CPU ; 8 Go RAM minimum (serveur ~3,7 Go au repos, ~5 Go en pic) | **teste** |
| Constat (prioritaire si GPU) | `Qwen/Qwen3-VL-8B-Instruct` + `hasanbasbunar/qwen3-vl-8b-constat-amiable-lora` | Apache-2.0 | GPU NVIDIA ~8 Go VRAM (4-bit) | **code ecrit, non execute ici (pas de GPU)** |
| Dommages | `ReverendBayes/YOLO11m-Car-Damage-Detector` (CarDD) | MIT | CPU | teste |
| Dommages | `best.pt` de l'equipe (YOLOv8s-seg, VehiDE) | equipe | CPU | teste |
| Pieces | `konst22/yolo11n-carparts-seg` | AGPL-3.0 (donnees Ultralytics) | CPU | teste |
| OCR de secours | Tesseract `fra+ara` | Apache-2.0 | CPU | teste |

`ATH-MaaS/OvisOCR3` n'est pas integre : NuExtract3 fait deja l'OCR et l'extraction structuree ; un second VLM aurait double la RAM.

Le zip `YOLO11m-Car-Damage-Detector` ne contient qu'un **pointeur Git LFS** de 133 octets ; `scripts/download_models.py` telecharge le vrai fichier (40,5 Mo, sha256 `40d324e8…`) et verifie l'empreinte.

## Mesures (2 vCPU, 8 Go RAM, sans GPU)

Detail : `results/eval/DOCAI_REPORT.md`.

| Document | Resultat |
|---|---|
| Devis synthetiques (2) | 14/14 champs (date, immatriculation, HT, TVA, TTC, devise, tous les montants de lignes) |
| Devis reel fourni (garage marocain, image 332x444) | 10/10 montants de lignes, HT/TVA/TTC justes, 8/10 designations exactes. **Sans agrandissement de l'image : TVA 1420 et TTC 8520 inventes** -> les petites images sont agrandies a 1200 px avant envoi |
| Constat synthetique marocain | 6/10 : textes justes (date, immatriculations A/B, police, marque, degats) ; **cases cochees 0/2** (decalage d'une ligne) ; **signatures 0/2** |
| Constat reel manuscrit (424x578) | date et type de formulaire justes ; marque, assureur, nom approximatifs ou faux |
| Latence | 250 a 315 s par document sur CPU (cache par empreinte de fichier ensuite) |
| Scenarios de bout en bout | coherent -> VERIFIED ; devis arriere + date avant accident -> HIGH_RISK ; constat absent -> INCOMPLETE (3/3) |
| Photos : accord des deux detecteurs | 30/119 detections confirmees par les deux modeles (25 %) sur 50 photos reelles ; **pas de verite terrain : precision non mesuree** |

Consequences dans les regles :
- signature non detectee = point **mineur** « verification visuelle » (configurable : `signature_check_severity`) ;
- le bareme CID tire des cases est toujours marque « a confirmer » ;
- un nombre de cases egal au total imprime (17 ou 23) est ignore (lecture du formulaire, pas du conducteur) ;
- une detection photo vue par un seul modele n'est retenue qu'au-dessus de 0,50 ; confirmee par deux : 0,35 ;
- les lignes de devis lues par OCR de secours ne servent jamais aux controles de calcul.

## Regles de verification

| Regle | Gravite | Controle |
|---|---|---|
| DOC-01/02/03 | critique / critique / majeur | constat obligatoire (accident avec tiers), devis obligatoire, au moins une photo |
| CON-01..06 | critique..mineur | vrai constat ? lisible ? vehicule assure A/B ; champs obligatoires ; signatures ; nombre de cases incoherent |
| DAT-01..09 | | date accident absente ; constat vs declaration ; date future ; date devis absente ; **devis avant accident (critique)** ; devis tardif ; date saisie avant accident ; saisie vs document ; hors periode du contrat |
| IDN-01..05 | | immatriculations, marque/modele, conducteur vs piece d'identite, n° de police, assureur |
| DEV-01..08 | | pas un devis ; lignes illisibles ; **zone opposee (critique)** ; mauvais cote ; reparation mecanique sans lien ; piece voisine (mineur, pas de fraude) ; dommage declare non chiffre |
| VIS-01..03 | | pas de preuve visuelle suffisante ; photos vs declaration ; photos vs devis |
| CTR-01..03 | | type non couvert, exclusion du contrat, delai de carence |
| FIN-01..07 | | quantite x prix, somme des lignes, HT+TVA=TTC, reclame > devis, devises differentes, **franchise non deduite**, franchise du devis differente |

Franchise : `required_missing` (une demande de remboursement explicite oublie la franchise), `correctly_declared`, `not_applicable` (franchise 0 : aucune penalite), `unverifiable` (pas de contrat, pas de demande explicite, ou **devises differentes : aucune conversion inventee**).

Statut : `INCOMPLETE` si une piece obligatoire manque ; sinon `HIGH_RISK` si une alerte critique ou score < 40 ; `NEEDS_REVIEW` si une alerte majeure ou score < 80 ; sinon `VERIFIED`. HIGH_RISK n'est jamais une accusation de fraude.

## Lancer sous Windows

```powershell
# 1. environnement
py -3.11 -m venv venv ; venv\Scripts\activate
pip install -r requirements.txt
#    Tesseract : https://github.com/UB-Mannheim/tesseract/wiki (cocher French + Arabic)
# 2. modeles (une seule fois, en ligne)
python scripts\download_models.py --nuextract
copy best.pt models\damage\best.pt
# 3. llama.cpp pour Windows : https://github.com/ggml-org/llama.cpp/releases
#    llama-<version>-bin-win-cpu-x64.zip (ou win-cuda si GPU NVIDIA) -> dezipper dans tools\llama\
# 4. terminal 1 : NuExtract3 local
powershell -ExecutionPolicy Bypass -File scripts\start_nuextract.ps1
# 5. terminal 2 : application
python scripts\serve.py        # https://localhost:8443
```

Sans l'etape 4, l'application fonctionne avec l'OCR de secours (signale dans l'interface et dans chaque rapport). Avec un GPU NVIDIA : `python scripts\download_models.py --constat-vlm` puis `pip install peft bitsandbytes` pour activer le LoRA constat.

Tests : `set VERICLAIM_DOCAI=off` puis `python -m pytest` (103 tests, sans serveur). Evaluation IA documentaire : `python eval\build_docai_fixtures.py chemin\constat_vierge.png` puis `python eval\run_docai_eval.py` (serveur NuExtract lance).

## Mise a jour : classifieur de devis

Regle ajoutee : contexte automobile tres fort (score >= 12, sans signe contraire) -> devis accepte meme si le modele
generaliste XLM-R predit une autre classe. Sur les 21 documents de test : 10/10 devis auto acceptes (avant : 7/10),
11/11 documents non auto rejetes. Le seuil a ete choisi en voyant ces documents : chiffre optimiste.
