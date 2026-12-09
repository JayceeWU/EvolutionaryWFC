import numpy as np

from Python.EA.study_inference import historical, paired_rate_test
from Python.EA.common import RECORDS


def test_historical_families_preserve_the_preregistered_rows():
    families = historical()["families"]
    assert {family: len(rows) for family, rows in families.items()} == {"E31": 12, "E32": 4, "E33": 2}
    assert all(row["p_holm"] >= row["p_raw"] for rows in families.values() for row in rows)
    top, extra = families["E33"]
    assert np.isclose(top["estimate"], 24 / 900)
    assert np.isclose(extra["estimate"], 3 / 900)
    assert top["p_holm"] < .05 < extra["p_holm"]


def test_historical_accepts_explicit_tables_without_archive_fallback(tmp_path):
    assert historical(tmp_path, e31=RECORDS / "e31_benchmark_domains/per_seed.csv",
                      e32=RECORDS / "e32_binary_search/per_run.csv",
                      e33=RECORDS / "e33_smb_diagnostic/per_seed.csv") == historical()


def test_paired_rates_use_whole_block_exposures_and_ties():
    attempts = np.full(60, 200)
    no_hits = np.zeros(60)
    tied = paired_rate_test(no_hits, no_hits, attempts, attempts)
    assert tied["estimate"] == 0 and tied["p_raw"] == 1

    one_hit = no_hits.copy()
    one_hit[0] = 1
    result = paired_rate_test(no_hits, one_hit, attempts, attempts)
    assert result["estimate"] == -1 / 12000 and result["p_raw"] == 1

    maps = np.array([90, 100])
    result = paired_rate_test(maps, maps, np.array([1., 2.]), np.array([2., 4.]))
    assert result["treatment"] == 190 / 3
    assert result["control"] == 190 / 6
