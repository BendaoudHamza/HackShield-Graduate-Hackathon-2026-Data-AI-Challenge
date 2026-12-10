# data/real-photos

> Status: 11 real car photos used to check the image agent and for the demo.

## Purpose

The kit's damage pictures are SVG drawings, which the image agent rightly refuses. These real photos show what the YOLOv8-seg damage model does on actual cars: 9 damaged cars and 2 undamaged ones.

## Inputs/Outputs

| File | Expected | Content |
|---|---|---|
| `clean-blue-coupe.jpg` | no-damage | side view, undamaged coupe |
| `clean-white-hatchback.jpg` | no-damage | front three-quarter view, undamaged hatchback |
| `damaged-fender-paint-chip.jpg` | damage | close-up of a black rear fender with a chipped paint patch; shallow depth of field |
| `damaged-front-fender.jpg` | damage | front fender torn open next to the headlight; shallow depth of field |
| `damaged-front-scrape-bw.jpg` | damage | black-and-white, deep scrapes on the front bumper and fender |
| `damaged-old-green-suv.jpg` | damage | old SUV, scratched paint and broken front bumper |
| `damaged-rear-bumper-night.jpg` | damage | rear bumper with peeled paint, photographed at night |
| `damaged-side-door-dent.jpg` | damage | silver estate, front door pushed in, side window replaced by plastic film |
| `damaged-windshield-closeup.jpg` | damage | close-up of a windshield with a star-shaped impact |
| `damaged-windshield-inside.jpg` | damage | shattered windshield seen from the driver seat |
| `damaged-windshield-outside.jpg` | damage | windshield shattered on the driver side, seen from outside |

`labels.json` holds the expected label of each photo. Results: [results/image-real-photos.md](../../results/image-real-photos.md).

## How it works

`python -m vericlaim.evaluation.photos` runs the image agent on each labelled photo and classifies the outcome: `correct`, `missed` (damage expected, "no damage" found), `false_alarm` or `rejected` (refused by the quality check, with an explicit error state).

## Design choices

- **Source and licence**: selected by the image workstream from free photo sites. The first six photos come from [Pexels](https://www.pexels.com/) (Pexels licence: free to use and modify, attribution not required). The source of the five photos added later (`damaged-side-door-dent`, `damaged-fender-paint-chip`, `damaged-windshield-*`) is **to be confirmed**: some may come from Wikimedia Commons, whose CC BY-SA licence requires naming the author.
- **No personal data**: the three readable licence plates and the stickers behind one windshield (which can carry a plate number) were blurred before the photos were added to the repository.
- The quality thresholds and the detection threshold were fixed before these photos were seen, and were **not** tuned on them: 11 photos are too few to tune anything.

## Error handling

A photo that fails the quality check (blur, darkness, size) gives `low_quality`; without the YOLO weights every photo gives `extraction_failed` and the command exits with code 1.

## How to run/test

```powershell
cd backend
python -m vericlaim.evaluation.photos              # needs models/vehide-yolov8-seg.pt
pytest tests/test_evaluation_photos.py             # runs without the weights (fake detector)
```

## Limitations

Eleven photos show the behavior; they do not measure accuracy. The quality check refuses photos with a shallow depth of field (blurred background around a sharp damage): it measures sharpness over the whole image. The detector's accuracy is measured on the VehiDE validation split ([results/README.md](../../results/README.md)).
