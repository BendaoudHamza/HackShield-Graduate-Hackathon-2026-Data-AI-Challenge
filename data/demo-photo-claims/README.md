# Demo photo claims (VehiDE photos)

Three format-B claims that send **real photos** through the YOLO damage detector instead of the
synthetic SVG illustrations.

| Claim | Photo | Expected (written before the first run) |
|---|---|---|
| PHO-001 | VehiDE test photo with one large dent (ground truth: 25 % of the photo) | covered, automatic, C-01 + C-05, eligible 1000 EUR |
| PHO-002 | VehiDE test photo with one small scratch (ground truth: 1.4 %); the description says "major", "extensive" | human review under C-04 (severity mismatch) |
| PHO-003 | Referenced photo does not exist | human review under C-03, `invalid_input` |

Full labels and reasoning are in `expected.json`.

## Where the photos come from

The photos are **not committed** (VehiDE photos show licence plates). The app and the annotated
copies blur the plate stamp in the top-left corner; the detector reads the original (see
[docs/privacy.md](../../docs/privacy.md)). The claims reference the photos by relative path inside
the VehiDE download:

```
data/vehide/validation/validation/02012020_082354image536102.jpg   (PHO-001)
data/vehide/validation/validation/02012020_103741image730348.jpg   (PHO-002)
```

Download VehiDE as described in `data/vehide/README.md` (Kaggle,
hendrichscullen/vehide-dataset-automatic-vehicle-damage-detection, Apache 2.0). Both photos are in
the seeded **test** half of the official validation file, so the detector never trained on them.

They were chosen from ground-truth labels only, without running the model:
`python eval/pick_demo_photos.py` (criteria in that script).

## Without the photos

Intake flags a missing photo and the image agent records `invalid_input`, so PHO-001 and PHO-002
degrade cleanly to human review under C-03, like PHO-003. Without the model file or ultralytics, a
present photo is not analysed (agent status `vision_model_unavailable`) and C-03 sends the claim
to human review because no image shows damage.

The repair estimates in `attachments/` are synthetic.
