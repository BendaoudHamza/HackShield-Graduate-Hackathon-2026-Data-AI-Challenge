# Real car-damage photos for the end-to-end test

`backend/tests/test_end_to_end.py` sends these photos through the portal API and the real damage model. Without
them the test is skipped. The photos stay local (ignored by git); only this file is committed.

## Source

- Dataset: [DrBimmer/comprehensive-car-damage](https://huggingface.co/datasets/DrBimmer/comprehensive-car-damage)
  (Hugging Face), "Car Front and Rear Damage Detection", front and rear photos in 6 classes.
- Licence on the dataset card: MIT.
- Pinned revision: `355b0990ec008e15963055e6bb448045a65040a3`.

## Download (no account needed)

From the repository root:

```bash
REV=355b0990ec008e15963055e6bb448045a65040a3
for f in F_Breakage/FB_1.jpg F_Breakage/FB_10.jpg F_Crushed/FC_1.jpg F_Crushed/FC_10.jpg \
         F_Normal/FN_1.jpg R_Breakage/RB_1.jpg; do
  curl -sfL -o "data/car-damage-photos/$(echo "$f" | tr / _)" \
    "https://huggingface.co/datasets/DrBimmer/comprehensive-car-damage/resolve/$REV/$f"
done
```

The mock dataset (`data/mock-dataset`, spec 004) uses 20 more, all with a short side of at least 640 px. Each is
used by one claim only, dev and holdout use different ones, and no two are near-duplicates (pHash distance 18 or
more; `R_Breakage/RB_244.jpg` is left out because it is the same photo as `RB_154.jpg`). Without them, the photo
cases of the mock dataset are skipped.

```bash
REV=355b0990ec008e15963055e6bb448045a65040a3
for f in F_Breakage/FB_321.jpg F_Breakage/FB_327.jpg F_Crushed/FC_247.jpg F_Crushed/FC_40.jpg \
         R_Breakage/RB_156.jpg R_Breakage/RB_269.jpg R_Crushed/RC_136.jpg F_Normal/FN_267.png \
         R_Normal/RN_177.jpg R_Normal/RN_183.jpg \
         F_Breakage/FB_402.jpg F_Breakage/FB_29.jpg F_Crushed/FC_79.jpg F_Crushed/FC_80.jpg \
         R_Breakage/RB_154.jpg R_Crushed/RC_182.jpg R_Crushed/RC_240.jpg F_Normal/FN_270.png \
         R_Normal/RN_158.jpg R_Normal/RN_185.jpg; do
  curl -sfL -o "data/car-damage-photos/$(echo "$f" | tr / _)" \
    "https://huggingface.co/datasets/DrBimmer/comprehensive-car-damage/resolve/$REV/$f"
done
```

## Their damaged parts

`damaged-parts.json` lists the damaged parts of each pinned photo (made by eye; "unsure" parts count neither
way), with the parts model's names and the car's own left and right. `uv run python -m vericlaim eval-photos`
runs the image agent on the photos and counts the parts found, wrong and missed (results/eval-photos.json).

On 11 Dec, with test-time augmentation and every part a box touches: 18 of the 32 damaged parts found from
confirmed boxes (12 before), 6 wrong parts (4 before, mostly a wrong part name or side), none on the 7 undamaged
cars; 23 of 32 with possible boxes too.

## What the damage model finds on them

`car-damage-yolo11m-ft`, boxes scoring 0.25 or more, at full size and shrunk to a 451 px short side:

| File | Size | Full size | Shrunk |
|---|---|---|---|
| `F_Breakage_FB_1.jpg` | 800 × 600 | crack 0.92, crack 0.71 | crack 0.89, crack 0.79 |
| `F_Breakage_FB_10.jpg` | 800 × 600 | broken_lamp 0.63, scratch 0.52, scratch 0.33 | broken_lamp 0.69, scratch 0.59 |
| `F_Crushed_FC_1.jpg` | 800 × 600 | none | none |
| `F_Crushed_FC_10.jpg` | 1280 × 960 | dent 0.92 | dent 0.92 |
| `F_Normal_FN_1.jpg` | 1352 × 1232 | none | none |
| `R_Breakage_RB_1.jpg` | 800 × 600 | dent 0.26 | dent 0.38 |

The 800 × 600 photos are under the intake's 640 px short side, so they are marked "too small". The image agent
still analyses them, and the findings barely change when a photo is shrunk.
