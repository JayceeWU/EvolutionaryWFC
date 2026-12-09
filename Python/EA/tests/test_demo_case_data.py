import json

from Python.EA.demo_case_data import OUTPUT, render


def test_browser_snapshot_matches_archived_results():
    assert OUTPUT.read_text(encoding="utf-8") == render()


def test_saved_placement_results_match_report_table_2():
    groups = json.loads(render())["e38"]["groups"]
    assert [(group["label"], group["attempts"]) for group in groups] == [("No search", 3000), ("EA", 3000)]
    assert [format(group["solvableRate"], ".1%") for group in groups] == ["96.1%", "100.0%"]
    assert [format(group["meanScore"], ".3f") for group in groups] == ["0.768", "0.904"]
    assert [format(group["wallVariety"], ".3f") for group in groups] == ["0.306", "0.450"]
    assert [round(group["msPerDistinct"], digits) for group, digits in zip(groups, (1, 0), strict=True)] == [2.3, 19]


def test_saved_representation_scores_match_report_table_3():
    rows = json.loads(render())["e24"]["rows"]
    assert len(rows) == 24
    scores = {(row["domain"], row["representation"], row["algorithm"]): format(row["meanScore"], ".3f")
              for row in rows}
    for algorithm, expected in {
        "ea": ["0.955", "0.670", "0.630", "0.620", "0.654", "0.661"],
        "random": ["0.810", "0.595", "0.560", "0.599", "0.637", "0.628"],
        "ga": ["0.973", "0.632", "0.569", "0.648", "0.646", "0.655"],
        "es": ["0.955", "0.677", "0.595", "0.630", "0.653", "0.656"],
    }.items():
        assert [scores[domain, representation, algorithm] for domain in ("maze", "zelda")
                for representation in ("direct", "wfc_symmetry1", "wfc_symmetry8")] == expected
