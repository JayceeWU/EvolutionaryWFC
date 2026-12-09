"""Check the Go enumeration verifier on a real Go output (tests/data/enumeration_small).

The fixture was written by: go run ./cmd/enumerate -id-range 1600:1612 -seed-range 0:4
-input-periodic=false -top 5 -output ../Python/evaluation/tests/data/enumeration_small
It has tied totals, partly failed genotypes and one genotype that fails on every seed.
"""
import csv
import copy
from hashlib import sha256
import json
import shutil
from pathlib import Path

import numpy as np
import pytest

from Python.evaluation.check_enumeration import Check, check_enumeration, check_rows, genotype, main, shift_classes, summarize_classes

FIXTURE = Path(__file__).with_name("data") / "enumeration_small"


def test_encoding_and_shift_classes():
    assert genotype(0x8000)[0, 0] == 1 and genotype(0x8000).sum() == 1
    assert genotype(1)[3, 3] == 1 and genotype(1).sum() == 1
    assert "".join(map(str, genotype(1607).ravel())) == "0000011001000111"
    canonical, sizes = shift_classes()
    assert len(set(canonical.tolist())) == 4156
    assert (canonical[0], sizes[0]) == (0, 1) and (canonical[0x8000], sizes[0x8000]) == (1, 16)
    assert (canonical <= np.arange(2**16)).all()


def test_go_fixture_passes_exactly():
    report = check_enumeration(FIXTURE, sample=3)
    assert report["passed"], report["differences"]
    assert report["rows_checked"] == 12
    assert report["python_evaluations"] == report["python_genotypes"] * 4
    assert report["sample"]["ids"][:5] == [1604, 1607, 1606, 1608, 1600]  # best, then the top list
    summary_data = (FIXTURE / "summary.json").read_bytes()
    assert report["summary_sha256"] == sha256(summary_data).hexdigest()
    summary = json.loads(summary_data)
    assert summary["distribution"]["genotypes_all_failed"] == 1
    assert summary["config"]["input_periodic"] is False


def edit_csv(folder, genotype_id, column, value):
    path = folder / "scores.csv"
    with path.open(newline="", encoding="utf-8") as f:
        rows = list(csv.reader(f))
    row = next(r for r in rows[1:] if r[0] == str(genotype_id))
    row[rows[0].index(column)] = value
    with path.open("w", newline="", encoding="utf-8") as f:
        csv.writer(f, lineterminator="\n").writerows(rows)


def edit_outputs(folder):
    path = folder / "best_outputs.json"
    outputs = json.loads(path.read_text(encoding="utf-8"))
    grid = outputs[0]["outputs"][1]["grid"]
    grid[0][0] = 1 - grid[0][0]
    path.write_text(json.dumps(outputs), encoding="utf-8")


@pytest.mark.parametrize("tamper,path", [
    (lambda f: edit_csv(f, 1604, "seed_0", "0.5"), "id_1604.seed_0.fitness"),
    (lambda f: edit_csv(f, 1600, "rank", "6"), "scores.csv.id_1600.rank"),
    (lambda f: edit_csv(f, 1600, "genotype", "0000011001000001"), "scores.csv.id_1600.genotype"),
    (lambda f: edit_csv(f, 1606, "failed_seeds", ""), "scores.csv.id_1606.success_rate"),
    (lambda f: edit_csv(f, 1610, "class", "50"), "scores.csv.id_1610.class"),
    (edit_outputs, "best_outputs.id_1604.seed_1"),
])
def test_tampered_output_fails_with_location(tmp_path, tamper, path):
    folder = tmp_path / "enumeration"
    shutil.copytree(FIXTURE, folder)
    tamper(folder)
    report = check_enumeration(folder, sample=0)
    assert not report["passed"]
    assert path in [d["path"] for d in report["differences"]]


def test_cli_writes_report(tmp_path, capsys):
    output = tmp_path / "check"
    assert main(["--go", str(FIXTURE), "--output", str(output), "--sample", "2"]) == 0
    report = json.loads((output / "report.json").read_text(encoding="utf-8"))
    assert report["passed"] and report["command"].endswith("--sample 2")
    assert json.loads(capsys.readouterr().out)["passed"] is True
    folder = tmp_path / "enumeration"
    shutil.copytree(FIXTURE, folder)
    edit_csv(folder, 1604, "seed_2", "0")
    assert main(["--go", str(folder), "--output", str(tmp_path / "bad"), "--sample", "0"]) == 1


@pytest.mark.parametrize("path", [
    ("best", "mean"), ("best", "count"), ("best", "total"),
    ("best", "genotypes", 0, "mean"), ("best", "genotypes", 0, "std"),
    ("best", "genotypes", 0, "scores", 0), ("best", "genotypes", 0, "grid", 0, 0),
    ("best", "genotypes", 0, "rank"), ("best", "genotypes", 0, "class_size"),
    ("best", "genotypes", 0, "success_rate"),
    ("top", 0, "mean"), ("top", 0, "rank"), ("top", 0, "id"),
    ("top", 0, "failed_seeds"), ("best", "genotypes", 0, "failed_seeds"),
    ("distribution", "mean_of_means"), ("distribution", "mean_quantiles", "0.5"),
    ("distribution", "genotypes_with_failures"), ("distribution", "genotypes_all_failed"),
    ("distribution", "perfect_genotypes"), ("distribution", "zero_total_genotypes"),
    ("shift_classes",),
])
def test_all_summary_results_are_checked(tmp_path, path):
    folder = tmp_path / "enumeration"
    shutil.copytree(FIXTURE, folder)
    summary = json.loads((folder / "summary.json").read_text(encoding="utf-8"))
    node = summary
    for key in path[:-1]:
        node = node[key]
    node[path[-1]] = [999] if path[-1] == "failed_seeds" else 123
    (folder / "summary.json").write_text(json.dumps(summary), encoding="utf-8")
    report = check_enumeration(folder, sample=0)
    assert not report["passed"] and report["skip_reason"] is None
    assert any(d["path"].startswith("summary." + path[0]) for d in report["differences"])


def test_top_null_and_summary_tolerance(tmp_path):
    folder = tmp_path / "enumeration"
    shutil.copytree(FIXTURE, folder)
    summary = json.loads((folder / "summary.json").read_text(encoding="utf-8"))
    summary["top"] = None
    summary["distribution"]["mean_of_means"] += 5e-13
    (folder / "summary.json").write_text(json.dumps(summary), encoding="utf-8")
    report = check_enumeration(folder, sample=0)
    assert report["passed"] and report["python_genotypes"] == 1
    assert report["skip_reason"] is None


@pytest.mark.parametrize("kind", [
    "missing_row", "duplicate_id", "out_of_range", "short_row", "empty", "header_only", "bad_number",
    "nan", "inf", "overflow", "out_of_range_score", "duplicate_failed_seed", "unknown_failed_seed",
    "missing_csv", "missing_summary", "missing_outputs", "invalid_json", "nan_json", "overflow_json",
    "missing_config", "duplicate_seed", "empty_seeds", "invalid_seed", "invalid_span",
    "missing_outputs_field", "short_outputs", "duplicate_outputs_id",
])
def test_structural_errors_still_write_failed_reports(tmp_path, kind):
    folder = tmp_path / "enumeration"
    shutil.copytree(FIXTURE, folder)
    csv_path, summary_path, outputs_path = [folder / name for name in ("scores.csv", "summary.json", "best_outputs.json")]
    if kind.startswith("missing_") and kind in ("missing_csv", "missing_summary", "missing_outputs"):
        {"missing_csv": csv_path, "missing_summary": summary_path, "missing_outputs": outputs_path}[kind].unlink()
    elif kind in ("invalid_json", "nan_json", "overflow_json"):
        summary_path.write_text({"invalid_json": "{", "nan_json": '{"value":NaN}',
                                 "overflow_json": '{"value":1e400}'}[kind], encoding="utf-8")
    elif kind in ("missing_config", "duplicate_seed", "empty_seeds", "invalid_seed", "invalid_span"):
        summary = json.loads(summary_path.read_text(encoding="utf-8"))
        if kind == "missing_config":
            del summary["config"]["input_periodic"]
        elif kind == "invalid_span":
            summary["id_range"] = [0, 65537]
        else:
            summary["seeds"] = {"duplicate_seed": [0, 0], "empty_seeds": [], "invalid_seed": [2**64]}[kind]
        summary_path.write_text(json.dumps(summary), encoding="utf-8")
    elif kind in ("missing_outputs_field", "short_outputs", "duplicate_outputs_id"):
        outputs = json.loads(outputs_path.read_text(encoding="utf-8"))
        if kind == "missing_outputs_field":
            del outputs[0]["outputs"][0]["grid"]
        elif kind == "short_outputs":
            outputs[0]["outputs"].pop()
        else:
            outputs.append(copy.deepcopy(outputs[0]))
        outputs_path.write_text(json.dumps(outputs), encoding="utf-8")
    else:
        with csv_path.open(newline="", encoding="utf-8") as stream:
            rows = list(csv.reader(stream))
        if kind == "missing_row":
            rows.pop(1)
        elif kind == "duplicate_id":
            rows[2][0] = rows[1][0]
        elif kind == "out_of_range":
            rows[1][0] = "65536"
        elif kind == "short_row":
            rows[1].pop()
        elif kind == "empty":
            rows = []
        elif kind == "header_only":
            rows = rows[:1]
        elif kind in ("duplicate_failed_seed", "unknown_failed_seed"):
            rows[1][9] = "0 0" if kind == "duplicate_failed_seed" else "999"
        else:
            rows[1][10] = {"bad_number": "bad", "nan": "nan", "inf": "inf", "overflow": "1e400",
                           "out_of_range_score": "1e308"}[kind]
        with csv_path.open("w", newline="", encoding="utf-8") as stream:
            csv.writer(stream).writerows(rows)
    output = tmp_path / "report"
    assert main(["--go", str(folder), "--output", str(output), "--sample", "0"]) == 1
    report = json.loads((output / "report.json").read_text(encoding="utf-8"))
    assert not report["passed"] and report["differences_found"] > 0
    assert report["skip_reason"] and report["python_genotypes"] == report["python_evaluations"] == 0


def test_shift_class_statistics_have_independent_expected_values():
    rows = [
        {"id": 1, "class": 1, "mean": 0.25, "rank": 3, "scores": [0.0, 0.5]},
        {"id": 2, "class": 1, "mean": 0.75, "rank": 1, "scores": [0.5, 1.0]},
        {"id": 3, "class": 3, "mean": 0.5, "rank": 2, "scores": [0.5, 0.5]},
    ]
    result = summarize_classes(rows, [rows[1]], 2)
    first = {"class": 1, "size": 2, "pooled_mean": 0.5, "member_means": [0.25, 0.75],
             "member_ids": [1, 2], "member_ranks": [3, 1], "member_mean_range": 0.5, "best_member_rank": 1}
    assert result["classes"] == 2 and result["classes_with_several_members"] == 1
    assert result["classes_of_best"] == [first]
    assert result["top_classes_by_pooled_mean"][0] == first
    assert result["top_classes_by_pooled_mean"][1]["class"] == 3  # tied means sort by class ID
    assert result["member_mean_range_quantiles"] == {"0.5": 0.5, "0.9": 0.5, "1": 0.5}
    check = Check()
    corrupted = copy.deepcopy(result)
    corrupted["classes_of_best"][0]["member_means"][0] = 123
    corrupted["member_mean_range_quantiles"]["0.9"] = 123
    check.compare(result, corrupted, "summary.shift_classes", 1e-12)
    assert {d["path"] for d in check.differences} == {
        "summary.shift_classes.classes_of_best[0].member_means[0]",
        "summary.shift_classes.top_classes_by_pooled_mean[0].member_means[0]",
        "summary.shift_classes.member_mean_range_quantiles.0.9",
    }


def test_full_enumeration_checks_shift_class_summary():
    # A monotonic synthetic score table has one known winner, and exercises the full-only branch.
    canonical, sizes = shift_classes()
    values = np.arange(65536, dtype=float) / 65535
    rows = [{"id": key, "genotype": format(key, "016b"), "rank": 65536 - key,
             "class": int(canonical[key]), "class_size": int(sizes[key]),
             "mean": float(value), "std": 0.0, "total": float(value), "success_rate": 1.0,
             "failed": [], "scores": np.array([value])} for key, value in enumerate(values)]
    winner = {"id": 65535, "genotype": "1" * 16, "grid": [[1] * 4 for _ in range(4)],
              "rank": 1, "class": 65535, "class_size": 1, "mean": 1.0, "std": 0.0, "total": 1.0,
              "success_rate": 1.0, "failed_seeds": [], "scores": [1.0]}
    summary = {"seeds": [0], "id_range": [0, 65536], "config": {"input_periodic": True}, "top": None,
               "path_target": 32, "domain": "maze-path32", "failure_fitness": 0,
               "genotypes": 65536, "generations": 65536,
               "best": {"count": 1, "mean": 1.0, "total": 1.0, "genotypes": [winner]},
               "distribution": {"mean_of_means": 0.5, "mean_quantiles": {
                   f"{q:g}": float(np.quantile(values, q)) for q in (0, 0.25, 0.5, 0.75, 0.9, 0.99, 0.999, 1)},
                   "zero_total_genotypes": 1, "perfect_genotypes": 1, "success_rate": 1.0,
                   "genotypes_with_failures": 0, "genotypes_all_failed": 0},
               "shift_classes": summarize_classes(rows, [rows[-1]], 1)}
    summary["shift_classes"]["classes"] = 123
    check = Check()
    assert check_rows(summary, rows, check) == [65535]
    assert check.differences == [{"path": "summary.shift_classes.classes", "expected": 4156, "actual": 123}]
