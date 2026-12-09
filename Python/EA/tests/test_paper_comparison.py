import json
from pathlib import Path

import pytest

from Python.EA import paper_comparison as pc
from Python.EA.paper_figures import FIGURES, read_curves

HERE = Path(pc.__file__).resolve().parent / "experiments"


def changes(values):
    return [(g + 1, round(v, 3)) for g, v in enumerate(values) if g == 0 or abs(v - values[g - 1]) > 1e-9]


def test_read_curves_recovers_the_documented_steps():
    maze = read_curves(HERE / FIGURES["Fig. 2 Maze"][0], FIGURES["Fig. 2 Maze"][1])
    assert len(maze["ea"]) == len(maze["random"]) == 100
    # D1: every Fig. 2 plateau is (1 + path/32) / 2; EA jumps to 0.875 at generation 22, random to 0.859 at 53.
    assert changes(maze["ea"])[-2:] == [(3, 0.766), (22, 0.875)]
    assert changes(maze["random"]) == [(1, 0.766), (12, 0.797), (53, 0.859)]
    zelda = read_curves(HERE / FIGURES["Fig. 3 Zelda"][0], FIGURES["Fig. 3 Zelda"][1])
    assert zelda["ea"][-1] == pytest.approx(0.695, abs=0.0005) and changes(zelda["ea"])[-1][0] == 27
    assert zelda["random"][-1] == pytest.approx(0.662, abs=0.0005) and changes(zelda["random"])[-1][0] == 94
    assert max(zelda["ea"] + zelda["random"]) < 0.7


def test_ordinal_and_percentile():
    assert [pc.ordinal(n) for n in (1, 2, 3, 4, 11, 12, 13, 21, 22, 100, 111)] == \
        ["1st", "2nd", "3rd", "4th", "11th", "12th", "13th", "21st", "22nd", "100th", "111th"]
    assert pc.percentile([0.1, 0.2, 0.3, 0.4], 0.25) == 50.0
    assert pc.percentile([0.1, 0.2, 0.3, 0.4], 0.2001) == 37.5  # within TIE of 0.2 counts as a tie
    assert pc.percentile([0.1, 0.2], 0.9) == 100.0


def test_end_to_end(tmp_path):
    data = pc.paper_comparison(tmp_path, preset="default")
    assert (tmp_path / "paper_comparison_default.png").exists()
    saved = json.loads((tmp_path / "paper_comparison_default.json").read_text())
    assert [p["experiment"] for p in saved["panels"]] == ["e02_maze_path32", "e04_zelda"]
    zelda = data["panels"][1]
    assert zelda["paper_final_percentile"]["random"] == 100.0  # 0.662 is above all 30 E04 seeds (max 0.658)


def test_custom_summaries_override_the_preset_sources(tmp_path):
    inputs = [source for _, source, _ in pc.PRESETS["default"]]
    data = pc.paper_comparison(tmp_path, preset="symmetry8", source_paths=inputs)
    assert [p["summary_source"] for p in data["panels"]] == inputs
    assert data["panels"][1]["paper_final_percentile"]["random"] == 100.0
