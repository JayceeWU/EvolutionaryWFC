"""Generate independent direct-search fixtures from the Python reference."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))
from Python.EA import SearchConfig, direct_maze_domain, direct_zelda_domain, run


def strip_times(value):
    if isinstance(value, dict):
        return {k: strip_times(v) for k, v in value.items() if k != "elapsed_seconds"}
    if isinstance(value, list):
        return [strip_times(v) for v in value]
    return value


def main():
    cases = []
    for domain, count, enemies, target, seed, cfg in [
        ("maze", 2, (1, 25), 32, 0, SearchConfig(population=4, generations=8)),
        ("maze", 2, (1, 25), 16, 2**60 + 1, SearchConfig(population=6, generations=5)),
        ("zelda", 8, (1, 25), 128, 1, SearchConfig(population=4, generations=8)),
        ("zelda", 6, (15, 25), 64, 7, SearchConfig(population=4, generations=5,
             min_mutations=2, max_mutations=4, initial_p=0.3, p_decay=0.8)),
    ]:
        d = direct_maze_domain(target) if domain == "maze" else direct_zelda_domain(tuple(range(count)), enemies, target)
        for method in ("ea", "random"):
            r = run(method, d, seed=seed, config=cfg)
            cases.append({"domain": domain, "tiles": list(range(count)), "enemy_range": enemies,
                          "path_target": target, "result": strip_times(r.metadata()),
                          "best_grid": r.best.evaluation.grid.tolist()})
            print(domain, method, seed, r.best.fitness, flush=True)
    Path(__file__).with_name("direct_golden.json").write_text(json.dumps(
        {"generator": "Go/ea/testdata/make_direct_golden.py", "runs": cases}, separators=(",", ":")) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
