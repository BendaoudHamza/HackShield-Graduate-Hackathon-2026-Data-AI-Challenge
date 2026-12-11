# Image agent: local damage classifier

The image agent runs without any LLM or API key. It uses an EfficientNet-B0 (pretrained on ImageNet),
fine-tuned on the VehiDE dataset to recognise 7 types of car damage. It runs on a GPU or a CPU, for free.

## What it does and does not do

| Output | Source |
| --- | --- |
| `damage_type` (dent, scratch, crack, broken_part) | the model's top VehiDE class, mapped as in `vericlaim/agents/damage_model.py` |
| `confidence` | the model's probability for that class |
| `damaged_area` | always `unknown`: VehiDE has no zone labels, so the model cannot learn front/rear/left/right |
| `severity` | always `unknown`: VehiDE has no severity labels |

- It never saw an undamaged car, so it always names *some* damage. It cannot say "no damage".
- Image findings **support** a covered decision when their confidence is at least 0.8 (cited in the decision).
  They never trigger a fraud review: every fraud signal comes from the form, the policy and the estimate.
- The 0.8 cutoff was chosen on the 42-photo dev set: it keeps 86% of real photos and filters out every
  synthetic SVG drawing (highest score 0.63).

## Data and protocol

| Set | Photos | Used for |
| --- | ---: | --- |
| VehiDE train, 90% | 10,447 | training |
| VehiDE train, 10% | 1,160 | choosing the best epoch |
| VehiDE validation | 2,322 | final measure only, never seen in training |
| `data/vision-split` test | 98 | final measure through the real image agent (subset of VehiDE validation) |
| `data/vision-split` dev | 42 | choosing the 0.8 citation cutoff |

16 VehiDE photos are corrupt (truncated files) and are skipped.

## Results

On the 98 held-out test photos, through the image agent (`results/vision-test.json`):

| Class | Accuracy |
| --- | ---: |
| broken glass | 100% |
| broken lamp | 92.9% |
| missing part | 92.9% |
| paint scratch | 92.9% |
| dent | 85.7% |
| puncture | 78.6% |
| tear | 64.3% |
| **All** | **86.7%** |

Latency: 59 ms p50, 113 ms p95 per photo (RTX 4070 SUPER); the first photo also loads the model (about 2 s).
Cost: 0 EUR. Failures: 0.

On all 2,322 VehiDE validation photos (`models/damage-effnet-b0.json`): mean average precision 0.86,
top-1 accuracy 86.5% on the 1,199 single-damage photos. Weakest class: puncture (AP 0.76), then tear (0.80).
Tears are most often mistaken for scratches.

## Reproduce

```bash
pip install -r requirements.txt
kaggle datasets download -d hendrichscullen/vehide-dataset-automatic-vehicle-damage-detection -p data/vehide --unzip
python -m training.train_damage          # about 14 min on an RTX 4070 SUPER; writes models/damage-effnet-b0.*
python -m eval.run_vision_eval --set test
```

Training is seeded, but GPU training is not bit-for-bit deterministic: expect slightly different numbers.

## Limits

- No zone and no severity: images cannot detect "damage on the wrong side" contradictions.
- Always predicts some damage, even on a clean car or a cartoon.
- VehiDE photos are close-ups from one market (Vietnam); wide shots or other car models may score lower.
- VehiDE photos carry a licence-plate overlay. They are never committed; keep them out of slides.
- Dataset licence: Apache 2.0 as stated on the VehiDE Kaggle page (cite it in the presentation).
