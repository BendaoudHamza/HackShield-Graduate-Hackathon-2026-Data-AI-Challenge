# VeriClaim — VehiDE Real-Photo Damage Detection Benchmark

- **Date (UTC)** : `2026-12-09T19:16:32.615831+00:00`
- **Dataset** : VehiDE (Kaggle — validation split 0Val_via_annos.json) (2324 images de validation ; split d'entrainement non utilise)
- **Echantillon stratifie** : 28 photos reelles (7 classes VehiDE, `seed=42`)
- **Modele Vision** : `gemini-3.5-flash-lite`

## 1. Metriques Globales (Detection de Dommages)

| Metrique | Score |
| --- | ---: |
| Taux de detection de dommage (Recall) | **100.0 %** |
| Exactitude gravite (3 classes : minor / moderate / severe) | **67.9 %** |
| Precision gravite a +/- 1 niveau (ordinale) | **85.7 %** |
| Extraction de zone structuree (`parts.zone_label`) | **96.4 %** |
| Photos rejetees floues / inconnues (`DEGRADED_LOW_CONFIDENCE`) | 0 / 28 |
| Erreurs API | 0 |
| Latence moyenne / p95 par photo | `6752.7 ms` / `15108.0 ms` |

## 2. Detail par Classe VehiDE

| Classe VehiDE | Libelle | Gravite attendue | N | Detecte | Gravite exacte |
| --- | --- | --- | ---: | ---: | ---: |
| `tray_son` | paint_scratch | `minor` | 4 | 4/4 (100 %) | 4/4 (100 %) |
| `mop_lom` | dent | `moderate` | 4 | 4/4 (100 %) | 4/4 (100 %) |
| `be_den` | broken_lamp | `moderate` | 4 | 4/4 (100 %) | 3/4 (75 %) |
| `rach` | tear_or_crack | `severe` | 4 | 4/4 (100 %) | 1/4 (25 %) |
| `mat_bo_phan` | missing_part | `severe` | 4 | 4/4 (100 %) | 3/4 (75 %) |
| `thung` | puncture_hole | `severe` | 4 | 4/4 (100 %) | 2/4 (50 %) |
| `vo_kinh` | shattered_glass | `severe` | 4 | 4/4 (100 %) | 2/4 (50 %) |

## 3. Matrice de Confusion Gravite (Attendu -> Predit)

| Attendu \ Predit | none | minor | moderate | severe | unknown |
| --- | ---: | ---: | ---: | ---: | ---: |
| `minor` | 0 | 4 | 0 | 0 | 0 |
| `moderate` | 0 | 1 | 7 | 0 | 0 |
| `severe` | 0 | 4 | 4 | 8 | 0 |

## 4. Verification End-to-End (`process_claim` sur photos VehiDE reelles)

| Claim ID | Image VehiDE | Decision | Route | Montant eligible | Citations valides | Mode |
| --- | --- | --- | --- | ---: | --- | --- |
| `CLM-VEHIDE-E2E-01` | `03012020_094447image426172.jpg` | `undetermined` | `human_review` | None | PASS | `gemini` |
| `CLM-VEHIDE-E2E-02` | `20012020_101556image912802.jpg` | `covered` | `automatic` | 350.0 | PASS | `gemini` |
| `CLM-VEHIDE-E2E-03` | `06012020_080758image752014.jpg` | `covered` | `automatic` | 350.0 | PASS | `gemini` |

## 5. Protocole & Limites

- Echantillon stratifie sur le split de validation `0Val_via_annos.json` uniquement (aucun fine-tuning sur VehiDE).
- Les 7 classes VehiDE sont des types de dommages (pas des labels de gravite natifs) ; la correspondance `tray_son -> minor`, `mop_lom/be_den -> moderate`, `rach/mat_bo_phan/thung/vo_kinh -> severe` est une convention d'evaluation explicite.
- Les images VehiDE restent locales (`data/vehide/` est exclu de Git) ; seules les metriques agregees sont publiees.
