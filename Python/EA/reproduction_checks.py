"""Compare new experiment records to the checked-in scientific results."""

from math import isclose

from .common import read_csv, read_json


RENAMED = {
    "e20_e22_replay/e22_reliability/per_exemplar.csv": "e22_reliability/per_exemplar.csv",
    "e26_cost_amortization/result/summary.csv": "e26_cost_amortization/summary.csv",
    "e29_maze_cross_size/optimum_transfer.csv": "e29_maze_exhaustive_cross_size/optimum_transfer.csv",
    "e31_benchmark_domains/result/per_seed.csv": "e31_benchmark_domains/per_seed.csv",
    "e32_binary_search/study/per_run.csv": "e32_binary_search/per_run.csv",
    **{f"e32_binary_search/audit/{name}.csv": f"e32_binary_audit/{name}.csv" for name in ("first_hit", "pilot", "replay")},
    "e32_native_binary_analysis/e31_elite_ranks.csv": "e32_native_binary_enumeration/e31_elite_ranks.csv",
    "e33_smb_diagnostic/repair/per_seed.csv": "e33_smb_diagnostic/per_seed.csv",
    **{f"e36_mutation_sweep/confirm/{name}.csv": f"e36_mutation_sweep/{record}.csv"
       for name, record in (("per_seed", "confirm_per_seed"), ("heldout_per_seed", "heldout_per_seed"))},
    "e36_mutation_sweep/screen/per_seed.csv": "e36_mutation_sweep/screen_per_seed.csv",
}
ROW_KEYS = {"paper_analysis/paper_analysis_per_seed.csv": ("domain", "input_periodic", "method", "search_seed")}


def recorded_csv(relative):
    if relative.parts[0] == "e23_final_quality":
        return str(relative.relative_to("e23_final_quality"))
    return RENAMED.get(relative.as_posix(), relative.as_posix())


def scientific_column(field):
    return not (any(word in field for word in ("seconds", "per_second", "timing", "speedup", "break_even"))
                or field in {"go_ms", "python_ms", "source", "folder", "historical"})


def equal_cell(field, actual, expected):
    if actual == expected:
        return True
    if "genotype" in field or field == "id" or field.endswith("_seed"):
        return False
    try:
        return isclose(float(actual), float(expected), rel_tol=1e-12, abs_tol=1e-12)
    except (TypeError, ValueError):
        return False


def compare_rows(actual, expected, keys=()):
    if len(actual) != len(expected):
        return f"{len(actual)} rows, expected {len(expected)}"
    if keys:
        def observation(row):
            return tuple(row[field] for field in keys)

        actual, expected = sorted(actual, key=observation), sorted(expected, key=observation)
    for index, (new, old) in enumerate(zip(actual, expected), 1):
        for field, value in old.items():
            if scientific_column(field) and (field not in new or not equal_cell(field, new[field], value)):
                return f"row {index}, {field}: {new.get(field)!r}, expected {value!r}"
    return None


def check_search(actual, expected):
    for field in ("domain", "seeds", "config"):
        if actual[field] != expected[field]:
            return f"{field} differs from the archived search"
    if actual["methods"].keys() != expected["methods"].keys():
        return "search methods differ from the archive"
    for method, old in expected["methods"].items():
        new = actual["methods"][method]
        for field in ("per_seed_final_best", "mean_success_rate"):
            reference, produced = old[field], new[field]
            if isinstance(reference, dict):
                if produced.keys() != reference.keys() or any(
                    not equal_cell(field, produced[key], value) for key, value in reference.items()
                ):
                    return f"{method}.{field} differs from the archive"
            elif not equal_cell(field, produced, reference):
                return f"{method}.{field} differs from the archive"
    return None


def verify_paper(output, archive):
    expected = [row for row in read_csv(archive / "e34_input_periodic/per_seed.csv")
                if row["symmetry"] == "8" and row["input_periodic"] == "True"]
    return compare_rows(read_csv(output), expected)


def audit(root, tasks, runs):
    archive = root / "Python/EA/experiments"
    paper_csv = runs / "paper_e17/per_seed.csv"
    results = {paper_csv.as_posix(): verify_paper(root / paper_csv, archive)}
    for task in tasks:
        for output in task.outputs:
            relative = output.relative_to(runs)
            if output.name == "summary.json" and len(relative.parts) == 2:
                label = output.parent.name.removeprefix("go_")
                if label.startswith(("e01_", "e02_", "e03_", "e04_", "e05_", "e06_", "e07_", "e10_", "e11_", "e13_", "e14_")):
                    reference = archive / label / output.name
                    results[output.as_posix()] = check_search(read_json(root / output), read_json(reference))
            if output.suffix != ".csv" or output.as_posix() in results:
                continue
            name = recorded_csv(relative)
            reference = archive / name
            if not reference.is_file():
                continue  # e.g. full enumeration tables are intentionally not tracked
            actual, expected = read_csv(root / output), read_csv(reference)
            if relative.as_posix() == "e45_e46_confirmation/comparisons.csv":
                actual, expected = ([row for row in rows if row["comparison"].startswith("E45/")]
                                    for rows in (actual, expected))
            results[output.as_posix()] = compare_rows(actual, expected, ROW_KEYS.get(name, ()))
    return {"matched": [path for path, error in results.items() if error is None],
            "differences": {path: error for path, error in results.items() if error is not None},
            "timing": "Time-based measurements and E46 timing inference are reported as measured, not frozen to the archive."}
