# VeriClaim — VehiDE & Clean-Vehicle Vision Benchmark

- **Split:** `test` (`limit=0`)
- **Annotation File:** `0Val_via_annos.json`
- **Images Evaluated:** `1161`
- **Quality Pass Rate:** `0.9914`
- **Image Damage Recall:** `0.8872`
- **Confirmed Triage Recall (Auto-eligible):** `0.6262`
- **Mean CPU Latency (ms):** `656.55` (P95 `1096.68`)
- **Mean Damage Area (%):** `18.3`

## Triage Tier & Severity Breakdown
- **Triage tiers:** `{'none': 121, 'weak': 303, 'confirmed': 727, 'error': 10}`
- **Severity distribution:** `{'none': 121, 'moderate': 220, 'severe': 667, 'minor': 143}`

## Image-Level Per-Class Presence Metrics

| Class | GT Images | Pred Images | TP | FP | FN | Precision | Recall | F1 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `broken_glass` | 190 | 158 | 154 | 4 | 36 | 0.9747 | 0.8105 | 0.8851 |
| `lost_parts` | 205 | 167 | 148 | 19 | 57 | 0.8862 | 0.7220 | 0.7957 |
| `broken_lights` | 203 | 131 | 123 | 8 | 80 | 0.9389 | 0.6059 | 0.7365 |
| `punctured` | 159 | 133 | 95 | 38 | 64 | 0.7143 | 0.5975 | 0.6507 |
| `dent` | 367 | 234 | 197 | 37 | 170 | 0.8419 | 0.5368 | 0.6556 |
| `torn` | 323 | 287 | 219 | 68 | 104 | 0.7631 | 0.6780 | 0.7180 |
| `scratch` | 574 | 475 | 400 | 75 | 174 | 0.8421 | 0.6969 | 0.7626 |

## Undamaged Negative Controls (Specificity Audit)

- **Status:** `completed`
- **Images Evaluated:** `18`
- **Any-Detection False Positive Images:** `3` (FPR `0.1667`, Specificity `0.8333`)
- **Weak-Only Escalated (Safe HUMAN_REVIEW):** `0`
- **Confirmed False Auto-Pay Risk Images:** `3` (Rate `0.1667`)
