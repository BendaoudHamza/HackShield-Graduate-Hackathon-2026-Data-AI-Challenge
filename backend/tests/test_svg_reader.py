"""SVG shortcut: the dataset drawings are read from their <title> and <desc> text."""

from __future__ import annotations

from conftest import REPO
from vericlaim.agents.svg_reader import read_svg

SAMPLE = REPO / "data" / "sample-claim"


def test_left_side_drawing_is_damaged_with_its_zone():
    reading = read_svg((SAMPLE / "damage-left-side.svg").read_bytes())
    assert reading.damaged
    assert reading.zone == "portiere avant gauche"
    assert reading.text.startswith("Vehicule vu de cote")


def test_front_and_rear_drawings_show_no_damage():
    for name in ("damage-front-bumper.svg", "damage-rear-view.svg"):
        reading = read_svg((SAMPLE / name).read_bytes())
        assert not reading.damaged and reading.zone is None, name


def test_drawing_without_text_gives_nothing():
    assert read_svg(b'<svg xmlns="http://www.w3.org/2000/svg"><rect width="5" height="5"/></svg>') is None


def test_entities_are_never_expanded():
    """A hostile SVG (entity bomb) is read as plain text: no expansion, no error."""
    bomb = (b'<?xml version="1.0"?><!DOCTYPE s [<!ENTITY a "aaaaaaaaaa"><!ENTITY b "&a;&a;&a;&a;&a;">]>'
            b'<svg><title>&b;&b;</title></svg>')
    reading = read_svg(bomb)
    assert reading.text == "&b;&b;"
