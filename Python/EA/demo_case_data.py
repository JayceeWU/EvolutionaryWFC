"""Build the saved Table 2 and Table 3 data for the browser demo."""

import argparse
import csv
import json
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
RECORDS = Path("Python/EA/experiments")
E38 = RECORDS / "e38_zelda_placement_increment/summary.json"
E24 = RECORDS / "e24_algorithm_comparison/table.csv"
OUTPUT = ROOT / "Go/demo/web/case-data.json"

DOMAINS = ("maze", "zelda")
REPRESENTATIONS = ("direct", "wfc_symmetry1", "wfc_symmetry8")
ALGORITHMS = ("ea", "random", "ga", "es")


def placement_groups(source):
    methods = json.loads(source.read_text(encoding="utf-8"))["methods"]
    groups = []
    for method, label in (("uniform", "No search"), ("ea", "EA")):
        record = methods[method]
        if record["attempts"] != 3000 or record["distinct_qualified"] <= 0:
            raise ValueError(f"E38 {method}: expected 3,000 attempts and a positive distinct count")
        groups.append({
            "label": label,
            "attempts": record["attempts"],
            "solvableRate": record["qualification_rate"],
            "meanScore": record["mean_score"],
            "wallVariety": record["mean_wall_distance"],
            "msPerDistinct": 1000 * record["total_seconds"] / record["distinct_qualified"],
        })
    return groups


def representation_rows(source):
    expected = [(domain, representation, algorithm) for domain in DOMAINS
                for representation in REPRESENTATIONS for algorithm in ALGORITHMS]
    scores = {}
    with source.open(encoding="utf-8", newline="") as stream:
        for record in csv.DictReader(stream):
            if (record["population"], record["budget"]) != ("10", "1000"):
                continue
            key = record["domain"], record["representation"], record["algorithm"]
            if key in scores:
                raise ValueError(f"E24 duplicate condition: {key}")
            scores[key] = float(record["final_mean"])
    if scores.keys() != set(expected):
        raise ValueError("E24 must have all 24 Table 3 conditions at population 10 and budget 1,000")
    return [{"domain": domain, "representation": representation, "algorithm": algorithm,
             "meanScore": scores[domain, representation, algorithm]}
            for domain, representation, algorithm in expected]


def render(root=ROOT):
    data = {
        "e38": {"source": E38.as_posix(), "groups": placement_groups(root / E38)},
        "e24": {"source": E24.as_posix(), "rows": representation_rows(root / E24)},
    }
    return json.dumps(data, indent=2, allow_nan=False) + "\n"


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=OUTPUT)
    parser.add_argument("--check", action="store_true", help="verify the saved file without writing it")
    args = parser.parse_args(argv)
    snapshot = render()
    if args.check:
        if not args.output.is_file() or args.output.read_text(encoding="utf-8") != snapshot:
            parser.exit(1, f"{args.output} is not up to date\n")
    else:
        args.output.write_text(snapshot, encoding="utf-8", newline="\n")


if __name__ == "__main__":
    main()
