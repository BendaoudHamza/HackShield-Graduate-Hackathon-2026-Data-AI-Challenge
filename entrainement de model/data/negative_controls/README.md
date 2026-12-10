# Negative Controls Directory (Undamaged Vehicle Photos)

## Why This Folder Is Required
Direct inspection of all **13,945 images** in **VehiDE** (`0Train_via_annos.json` and `0Val_via_annos.json`) shows **`0` undamaged images** (`100%` of images contain at least `1` damage polygon).

Therefore, evaluating binary image-level `damage_detected` on VehiDE alone structurally yields **`TN = 0`** and cannot measure your model's **False Positive Rate (`FP / (FP + TN)`)** or **Specificity** on clean cars.

---

## How to Populate This Folder Safely

Add **50 to 200 real, verified undamaged vehicle exterior photos** (`.jpg`, `.jpeg`, `.png`, `.webp`) directly into this directory:

```text
entrainement de model/
└── data/
    └── negative_controls/
        ├── README.md
        ├── clean_front_001.jpg
        ├── clean_side_002.jpg
        └── ...
```

### Recommended Real Sources
1. **Stanford Cars / CompCars / Open Images v7** (verified exterior car shots matching VehiDE street/parking viewpoints: front bumper, rear bumper, side doors, headlights, windshield).
2. **Wikimedia Commons CC0 / CC-BY car photos** (clean street-parked passenger vehicles photographed at 1–4 meters).
3. **Custom field photos** (parked undamaged cars photographed under normal daylight/indoor conditions, excluding showroom CGI renders).

### Strict Integrity Rules
- **Do NOT put synthetic cartoons or blank solid-color images here** — they will artificially inflate specificity without testing reflections, panel seams, shadows, or license plates.
- **Do NOT copy any photo from `data/VehiDE/`** — `load_negative_control_records()` in `src/dataset.py` automatically rejects filename collisions and checks full pixel readability (`im.load()`).
- **Empty Folder Behavior:** If this folder contains no images, `evaluate_predictor_on_records()` leaves `negative_controls.status = "not_provided"` and sets `specificity_verified = false` rather than inventing zero false positives.
