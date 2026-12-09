import json

from Python.EA.demo_reference import HEADER, render, setting_key


def test_setting_keys_match_the_demo_select_values():
    assert setting_key("maze", 8, True) == "maze/8/wrap"
    assert setting_key("zelda", 1, False) == "zelda/1/open"


def test_render_is_a_script_assigning_the_json_payload():
    data = {"paper": {"maze": {"ea": [0.5, 0.75]}}, "settings": {}}
    text = render(data)
    assert text.startswith(HEADER)
    prefix = "self.EWFC_REFERENCE = "
    body = text[len(HEADER):]
    assert body.startswith(prefix) and body.endswith(";\n")
    assert json.loads(body[len(prefix):-2]) == data


def test_strategy_pairs_keep_source_order(tmp_path, monkeypatch):
    from Python.EA import demo_reference

    source = tmp_path / "strategies.csv"
    source.write_text("strategy,domain,symmetry,search_seed,search_fitness,final_quality\n"
                      "k1,maze,8,1,0.7,0.4\n"
                      "k2,maze,8,0,0.8,0.5\n"
                      "k1,maze,8,0,0.6,0.3\n", encoding="utf-8")
    monkeypatch.setattr(demo_reference, "STRATEGIES", source)
    assert demo_reference.strategies() == {"maze/8/wrap": {"single": {"search": [0.7, 0.6], "heldout": [0.4, 0.3]}}}


def test_landscape_keeps_the_exact_top_with_cutoff_ties_and_quantiles(tmp_path, monkeypatch):
    from Python.EA import demo_reference
    folder = tmp_path / "runs" / "enum"
    folder.mkdir(parents=True)
    rows = ["id,genotype,rank,mean"]
    for i in range(65536):
        score = 65533 / 65535 if 65531 <= i <= 65533 else i / 65535
        rows.append(f"{i},{i:016b},{65536 - i},{score}")
    (folder / "scores.csv").write_text("\n".join(rows), encoding="utf-8")
    monkeypatch.setattr(demo_reference, "ROOT", tmp_path)
    monkeypatch.setattr(demo_reference, "LANDSCAPE_TOP", 3)
    monkeypatch.setattr(demo_reference, "LANDSCAPE_QUANTILES", 4)
    result = demo_reference.landscape("enum")
    assert result["best"] == {"genotype": f"{65535:016b}", "mean": 1.0}
    assert result["top"] == [1.0, round(65534 / 65535, 6), *([round(65533 / 65535, 6)] * 3)]
    assert result["quantiles"][0] == 0.0 and result["quantiles"][-1] == 1.0 and len(result["quantiles"]) == 5
