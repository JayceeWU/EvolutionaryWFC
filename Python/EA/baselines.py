"""E24 baselines: the PCG Benchmark authors' (mu + lambda) ES and GA (amidos2006/benchmark_experiments).

Operators follow that repository's generators/es.py and generators/ga.py (defaults mu = lambda = 100,
per-cell mutation rate 0.05; GA population 100, tournament 7, crossover rate 0.5 with uniform crossover,
10% elitism). Mutation draws a fresh random level and takes each of its cells with probability `mutation_rate`;
uniform crossover takes each cell from the second parent with probability 0.5. As there, surviving parents
(ES) and elites (GA) keep the fitness they were first evaluated with. The budget is a hard cap: the last
generation only evaluates what is left. Works on any search domain (4x4 WFC inputs or direct full levels).
Run from EWFC:

    python -m Python.EA.baselines --method both --domain zelda --representation direct --population 100
        --budget 1000 --seed-range 0 30 --output runs/e24_direct_zelda_p100_b1000
"""
import argparse
import json
import math
from dataclasses import asdict, dataclass, field
from pathlib import Path
from statistics import mean, median, pstdev
from time import perf_counter

import numpy as np

from Python.WFC import Config
from .__main__ import save_run
from .direct import direct_maze_domain, direct_zelda_domain
from .domains import maze_domain, zelda_domain
from .search import Elite, random_population, tournament
from .common import write_json

CHECKPOINT = 100


@dataclass(frozen=True)
class BaselineConfig:
    population: int = 100          # ES mu / GA population
    offspring: int = 100           # ES lambda (unused by the GA)
    budget: int = 1000             # evaluations, including the initial population
    mutation_rate: float = 0.05
    crossover_rate: float = 0.5
    tournament: int = 7
    elitism: float = 0.1
    wfc: Config = field(default_factory=Config)

    def metadata(self):
        return asdict(self)


@dataclass
class BaselineResult:
    method: str
    domain: str
    seed: int
    config: BaselineConfig
    history: list        # [{"evaluations": n, "best_so_far": f}] every CHECKPOINT evaluations and at the end
    best: Elite
    evaluations: int
    elapsed_seconds: float

    def metadata(self):
        return {"method": self.method, "domain": self.domain, "seed": self.seed, "config": self.config.metadata(),
                "evaluations": self.evaluations, "elapsed_seconds": self.elapsed_seconds,
                "best": self.best.metadata(), "history": self.history}


def mutate(level, rate, domain, rng):
    """benchmark_experiments' mutation: each cell is replaced by a fresh random level's cell with probability rate."""
    take = rng.random(level.shape) < rate
    fresh = rng.choice(np.asarray(domain.tiles), size=level.shape)
    return np.where(take, fresh, level)


def crossover(first, second, rng):
    """Uniform crossover: each cell from the second parent with probability 0.5."""
    return np.where(rng.random(first.shape) < 0.5, second, first)


class Tracker:
    """Evaluates batches, keeps the first best individual and the best-so-far checkpoints."""

    def __init__(self, domain, config, rng):
        self.domain, self.config, self.rng = domain, config, rng
        self.evaluations, self.best, self.history = 0, None, []

    def evaluate(self, population):
        seeds = self.rng.integers(2**63, size=len(population))
        fitness = []
        for g, s in zip(population, seeds):
            e = self.domain.evaluate(g, int(s), self.config.wfc)
            self.evaluations += 1
            if self.best is None or e.fitness > self.best.fitness:
                self.best = Elite(np.asarray(g).copy(), float(e.fitness), self.evaluations, e)
            if self.evaluations % CHECKPOINT == 0 or self.evaluations == self.config.budget:
                self.history.append({"evaluations": self.evaluations, "best_so_far": self.best.fitness})
            fitness.append(float(e.fitness))
        return np.array(fitness)


def run_baseline(method, domain, *, seed, config=BaselineConfig()):
    """One run of "es" or "ga" within config.budget evaluations; Elite.generation holds the evaluation index."""
    if method not in ("es", "ga"):
        raise ValueError("method must be 'es' or 'ga'")
    if min(config.population, config.offspring, config.tournament) < 1 or config.budget < config.population:
        raise ValueError("population, offspring and tournament must be positive and the budget must cover the population")
    if not 0 <= config.mutation_rate <= 1 or not 0 <= config.crossover_rate <= 1 or not 0 <= config.elitism < 1:
        raise ValueError("rates must lie in [0, 1] and elitism in [0, 1)")
    elite_n = math.ceil(config.population * config.elitism)
    if method == "ga" and config.tournament > config.population:
        raise ValueError("tournament must not exceed population")
    if method == "ga" and config.budget > config.population and elite_n == config.population:
        raise ValueError("elitism must leave room for newly evaluated children")
    start = perf_counter()
    rng = np.random.default_rng(seed)
    track = Tracker(domain, config, rng)
    population = random_population(domain, config.population, rng)
    fitness = track.evaluate(population)
    while track.evaluations < config.budget:
        if method == "es":
            n = min(config.offspring, config.budget - track.evaluations)
            parents = rng.integers(config.population, size=n)
            children = np.asarray([mutate(population[i], config.mutation_rate, domain, rng) for i in parents])
            child_fitness = track.evaluate(children)
            merged = np.concatenate([population, children])
            merged_fitness = np.concatenate([fitness, child_fitness])
            keep = np.argsort(-merged_fitness, kind="stable")[:config.population]
            population, fitness = merged[keep], merged_fitness[keep]
        else:
            order = np.argsort(-fitness, kind="stable")
            n = min(config.population - elite_n, config.budget - track.evaluations)
            children = []
            for _ in range(n):
                first = population[tournament(fitness, config.tournament, rng)]
                if rng.random() < config.crossover_rate:
                    child = crossover(first, population[tournament(fitness, config.tournament, rng)], rng)
                else:
                    child = first.copy()
                children.append(mutate(child, config.mutation_rate, domain, rng))
            children = np.asarray(children)
            child_fitness = track.evaluate(children)
            population = np.concatenate([population[order[:elite_n]], children])
            fitness = np.concatenate([fitness[order[:elite_n]], child_fitness])
    return BaselineResult(method, domain.name, seed, config, track.history, track.best, track.evaluations,
                          perf_counter() - start)


def summarize(results):
    finals = [r.best.fitness for r in results]
    curve = np.array([[h["best_so_far"] for h in r.history] for r in results])
    return {"runs": len(results),
            "final_best": {"mean": mean(finals), "median": median(finals), "std": pstdev(finals),
                           "min": min(finals), "max": max(finals)},
            "per_seed_final_best": {r.seed: r.best.fitness for r in results},
            "mean_elapsed_seconds": mean(r.elapsed_seconds for r in results),
            "curves": {"evaluations": [h["evaluations"] for h in results[0].history],
                       "best_so_far_mean": curve.mean(axis=0).tolist(),
                       "best_so_far_median": np.median(curve, axis=0).tolist()}}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--method", choices=("es", "ga", "both"), default="both")
    parser.add_argument("--domain", choices=("maze", "zelda"), default="maze")
    parser.add_argument("--representation", choices=("wfc", "direct"), default="wfc")
    parser.add_argument("--seed-range", nargs=2, type=int, default=(0, 30), metavar=("START", "STOP"))
    parser.add_argument("--population", type=int, default=100)
    parser.add_argument("--offspring", type=int, help="ES lambda; defaults to the population")
    parser.add_argument("--budget", type=int, default=1000)
    parser.add_argument("--mutation-rate", type=float, default=0.05)
    parser.add_argument("--crossover-rate", type=float, default=0.5)
    parser.add_argument("--tournament", type=int, default=7)
    parser.add_argument("--elitism", type=float, default=0.1)
    parser.add_argument("--symmetry", type=int, choices=range(1, 9), default=1)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args(argv)
    if args.representation == "direct" and args.symmetry != 1:
        parser.error("symmetry does not apply to direct search")
    if not 0 <= args.seed_range[0] < args.seed_range[1]:
        parser.error("--seed-range requires 0 <= START < STOP")
    output = args.output.resolve()
    if output.exists():
        raise FileExistsError(output)
    if args.domain == "maze":
        domain = direct_maze_domain() if args.representation == "direct" else maze_domain()
    else:
        domain = direct_zelda_domain() if args.representation == "direct" else zelda_domain()
    config = BaselineConfig(args.population, args.population if args.offspring is None else args.offspring,
                            args.budget, args.mutation_rate,
                            args.crossover_rate, args.tournament, args.elitism, Config(symmetry=args.symmetry))
    methods = ("es", "ga") if args.method == "both" else (args.method,)
    seeds = list(range(*args.seed_range))
    results = {m: [run_baseline(m, domain, seed=s, config=config) for s in seeds] for m in methods}
    output.mkdir(parents=True)
    for m, rs in results.items():
        for r in rs:
            save_run(r, output / m / f"seed_{r.seed}", domain)
    summary = {"command": "python -m Python.EA.baselines " + " ".join(argv if argv is not None else __import__("sys").argv[1:]),
               "domain": domain.name, "seeds": seeds, "config": config.metadata(),
               "methods": {m: summarize(rs) for m, rs in results.items()}}
    write_json(output / "summary.json", summary)
    print(json.dumps({m: s["final_best"] for m, s in summary["methods"].items()}, indent=2))


if __name__ == "__main__":
    main()
