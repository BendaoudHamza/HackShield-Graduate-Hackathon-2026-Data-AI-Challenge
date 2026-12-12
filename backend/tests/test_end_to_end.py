"""Step 1 to step 2 on real car photos with the real damage and panel models: a customer sends claims through the
API, `vericlaim-analyse` runs the image agent on them, and the evidences endpoint returns the records.

Skipped without Postgres, the models' weights, Ultralytics, or the photos of data/car-damage-photos (see its README).
"""

from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest

from conftest import REPO, needs_postgres, photo
from vericlaim.analyse import main as analyse
from vericlaim.config import get_settings
from vericlaim.intake import TOO_SMALL_NOTE

PHOTOS = REPO / "data" / "car-damage-photos"
CLOSEUP_DENT = PHOTOS / "F_Crushed_FC_10.jpg"  # 1280 x 960, a dent on the right front fender
WHOLE_CAR_CRACK = PHOTOS / "F_Breakage_FB_1.jpg"  # 800 x 600: too small at intake, cracks on the front bumper
CLOSEUP_UNDAMAGED = PHOTOS / "F_Normal_FN_1.jpg"  # 1352 x 1232, no damage

pytestmark = [
    needs_postgres,
    pytest.mark.skipif(not get_settings().damage_model_path.is_file() or not get_settings().panel_model_path.is_file()
                       or importlib.util.find_spec("ultralytics") is None,
                       reason="damage or parts model weights, or ultralytics, not installed"),
    pytest.mark.skipif(not all(p.is_file() for p in (CLOSEUP_DENT, WHOLE_CAR_CRACK, CLOSEUP_UNDAMAGED)),
                       reason="test photos not downloaded (data/car-damage-photos/README.md)"),
]

FORM = {"policy_id": "POL-SYN-AUTO-001", "contact_email": "claimant@example.com",
        "incident_date": "2026-11-17", "incident_type": "collision",
        "description": "Lateral impact while parking.", "estimated_amount_eur": "1850"}


def send(client, damage_closeup: bytes, whole_car: bytes) -> str:
    """Send a portal claim with a close-up and a whole-car photo; returns its claim id."""
    files = {"damage_closeup": ("damage_closeup.jpg", damage_closeup, "image/jpeg"),
             "whole_car": ("whole_car.jpg", whole_car, "image/jpeg")}
    return client.post("/claims", data=FORM, files=files).json()["claim_id"]


def run_cli(claim_id: str, capsys) -> str:
    """Run `vericlaim-analyse --claim <id>` and return the status column of the claim's line."""
    assert analyse(["--claim", claim_id]) == 0
    line = next(line for line in capsys.readouterr().out.splitlines() if line.startswith(claim_id))
    return line.split()[1]


def records(client, claim_id: str) -> dict[str, dict]:
    """The claim's evidence records, by id."""
    return {e["evidence_id"]: e for e in client.get(f"/claims/{claim_id}/evidences").json()["evidences"]}


def test_real_photos_from_the_portal_to_the_evidences(client, capsys):
    """The 800 x 600 whole-car photo stays 'low' (too small) after intake, but the real model still finds its
    crack, and the record repeats the low-quality flag. Each damage is placed on its panel and side. A too-dark
    whole-car photo gives no record.
    """
    damaged = send(client, damage_closeup=CLOSEUP_DENT.read_bytes(), whole_car=WHOLE_CAR_CRACK.read_bytes())
    undamaged = send(client, damage_closeup=CLOSEUP_UNDAMAGED.read_bytes(), whole_car=photo(brightness=40))

    whole_car_file = next(a for a in client.get(f"/claims/{damaged}").json()["attachments"]
                          if Path(a["path"]).stem == "whole_car")
    assert (whole_car_file["quality"], whole_car_file["note"]) == ("low", TOO_SMALL_NOTE)

    assert run_cli(damaged, capsys) == "ok"
    found = records(client, damaged)
    dent = found["ev-image-damage-closeup-dent-1"]
    assert dent["attributes"]["level"] == "damage" and "photo_quality" not in dent["attributes"]
    assert (dent["attributes"]["panel"], dent["attributes"]["side"]) == ("fender", "right")
    assert dent["claim"] == "The damage close-up shows a dent on the right fender."
    crack = found["ev-image-whole-car-crack-1"]
    assert crack["attributes"]["level"] == "damage"
    assert (crack["attributes"]["panel"], crack["attributes"]["side"]) == ("front-bumper", None)
    assert (crack["attributes"]["photo_quality"], crack["attributes"]["quality_note"]) == ("low", TOO_SMALL_NOTE)
    assert all(e["attributes"].get("photo_quality") == "low" for i, e in found.items()
               if i.startswith("ev-image-whole-car-"))

    assert run_cli(undamaged, capsys) == "ok"
    assert [i for i in records(client, undamaged) if i.startswith("ev-image")] == ["ev-image-damage-closeup-clear"]
