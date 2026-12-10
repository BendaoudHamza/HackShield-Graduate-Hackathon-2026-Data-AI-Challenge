# Image agent on real photos

Real photos in `data/real-photos/` (sources in its README), plates and window stickers blurred. Detection threshold 0.25. Produced by `python -m vericlaim.evaluation.photos`.

| Photo | Expected | Outcome | Detections | Error state |
|---|---|---|---|---|
| `clean-blue-coupe.jpg` | no-damage | **correct** | — | — |
| `clean-white-hatchback.jpg` | no-damage | **correct** | — | — |
| `damaged-fender-paint-chip.jpg` | damage | **rejected** | — | damaged-fender-paint-chip.jpg: image is too blurry (laplacian variance 43) |
| `damaged-front-fender.jpg` | damage | **rejected** | — | damaged-front-fender.jpg: image is too blurry (laplacian variance 34) |
| `damaged-front-scrape-bw.jpg` | damage | **correct** | scratch 0.74, scratch 0.42 | — |
| `damaged-old-green-suv.jpg` | damage | **correct** | scratch 0.31 | — |
| `damaged-rear-bumper-night.jpg` | damage | **rejected** | — | damaged-rear-bumper-night.jpg: brightness 15 is outside the usable range |
| `damaged-side-door-dent.jpg` | damage | **correct** | dent 0.6, broken-glass 0.31, dent 0.3 | — |
| `damaged-windshield-closeup.jpg` | damage | **correct** | broken-glass 0.86 | — |
| `damaged-windshield-inside.jpg` | damage | **correct** | broken-glass 0.85 | — |
| `damaged-windshield-outside.jpg` | damage | **correct** | broken-glass 0.88 | — |

Correct 8, missed 0, false alarm 0, rejected 3 (out of 11).
