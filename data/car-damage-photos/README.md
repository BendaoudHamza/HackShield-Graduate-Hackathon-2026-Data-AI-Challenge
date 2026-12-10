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
