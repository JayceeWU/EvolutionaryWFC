import pytest
from PIL import Image

from Python.EA.paper_maps import choose_representative, render_representatives


def test_representative_uses_smallest_seed_on_a_midpoint_tie():
    rows = [{"search_seed": 29, "final_quality": 0.6652320261182438},
            {"search_seed": 22, "final_quality": 0.6659385026495354}]
    assert choose_representative(rows) == (22, 0.6659385026495354)


def test_canonical_panels_report_single_map_scores_and_playability(tmp_path):
    selected = {("maze", "ea"): (1, 0.65, [[1] * 4 for _ in range(4)]),
                ("maze", "random"): (16, 0.40, [[0] * 4 for _ in range(4)]),
                ("zelda", "ea"): (22, 0.66, [[1] * 4 for _ in range(4)]),
                ("zelda", "random"): (4, 0.63, [[7] * 4 for _ in range(4)])}
    output = tmp_path / "representative_levels.png"
    maze_ea, maze_random, zelda_ea, zelda_random = render_representatives(output, selected)

    with Image.open(output) as image:
        assert image.format == "PNG"
        assert image.size[0] > 2 * 256 and image.size[1] > 2 * 256
    assert [p["search_seed"] for p in (maze_ea, maze_random, zelda_ea, zelda_random)] == [1, 16, 22, 4]
    for panel in (maze_ea, maze_random, zelda_ea, zelda_random):
        assert panel["status"] == "success"
        assert panel["generation_seed"] == 30
        assert panel["wfc"]["symmetry"] == 8 and panel["wfc"]["input_periodic"]
        assert not panel["wfc"]["output_periodic"]
    assert (maze_ea["regions"], maze_ea["path"]) == (1, 14)
    assert maze_ea["output_shape"] == [8, 8] and zelda_ea["output_shape"] == [16, 16]
    assert maze_ea["heldout_mean"] == 0.65 and maze_ea["map_fitness"] == pytest.approx(0.71875)
    assert zelda_ea["solvable"] is False
    assert zelda_random["enemies"] == 256 and zelda_random["solvable"] is False
    assert "same bat sprite" in zelda_random["enemy_icon"]
