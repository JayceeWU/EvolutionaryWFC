"""Equal-budget elite resampling experiments for the paper's WFC EA."""

import argparse
from dataclasses import dataclass
from math import log, sqrt
from pathlib import Path
from time import perf_counter

import numpy as np

from Python.WFC import Config
from .domains import MAZE, ZELDA
from .search import SearchConfig, adapt_p, mutate, mutation_count, random_population, tournament
from .common import write_json

METHODS = ("cumulative", "racing")
POPULATION = 10
EXTRA = 10
CALLS_PER_GENERATION = POPULATION + EXTRA


@dataclass
class Samples:
    total: float = 0.0
    count: int = 0
    first: object = None

    def add(self, result):
        if not self.count:
            self.first = result
        self.total += float(result.fitness)
        self.count += 1

    @property
    def mean(self):
        return self.total / self.count

    def priority(self):
        return self.mean + sqrt(log(20.0) / (2 * self.count))


def search_config(budget, wfc):
    if budget < CALLS_PER_GENERATION or budget % CALLS_PER_GENERATION:  # otherwise the budget is silently cut
        raise ValueError(f"budget must be a positive multiple of {CALLS_PER_GENERATION}")
    return SearchConfig(population=POPULATION, generations=budget // CALLS_PER_GENERATION, wfc=wfc)


def run_adaptive(method, domain=MAZE, *, seed, budget=1000, wfc=Config()):
    """Run the same population and raw call budget for either reallocation policy."""
    if method not in ("cumulative", "racing"):
        raise ValueError("method must be 'cumulative' or 'racing'")
    if domain.shape != (4, 4) or domain.representation != "wfc":
        raise ValueError("adaptive search requires a 4x4 WFC genotype")
    start = perf_counter()
    config = search_config(budget, wfc)
    rng = np.random.default_rng(seed)
    population = random_population(domain, POPULATION, rng)
    archive, history, incumbent = {}, [], None
    p, previous_mean = config.initial_p, 0.0
    calls = 0
    for generation in range(config.generations):
        samples = archive if method == "cumulative" else {}
        outcomes = []

        def evaluate(genotype, eval_seed):
            result = domain.evaluate(np.asarray(genotype).reshape(4, 4), int(eval_seed), config.wfc)
            samples.setdefault(genotype, Samples()).add(result)
            outcomes.append(result.status == "success")

        genotypes = [tuple(g.flat) for g in population]
        seeds = rng.integers(2**63, size=CALLS_PER_GENERATION)
        for genotype, eval_seed in zip(genotypes, seeds[:POPULATION]):
            evaluate(genotype, eval_seed)
        ranked = sorted(dict.fromkeys(genotypes), key=lambda g: -samples[g].mean)
        if incumbent is None:
            incumbent = ranked[0]
        candidates = [incumbent]
        if method == "racing":
            candidates.extend(g for g in ranked if g != incumbent)
            candidates = candidates[:3]
        before = [samples[g].count for g in candidates]
        for index, eval_seed in enumerate(seeds[POPULATION:]):
            chosen = (candidates[index] if index < len(candidates) else
                      max(candidates, key=lambda g: samples[g].priority()))
            evaluate(chosen, eval_seed)
        eligible = ([incumbent] + [g for g in ranked if g != incumbent]
                    if method == "cumulative" else candidates)
        incumbent = max(eligible, key=lambda g: samples[g].mean)
        selected = samples[incumbent]
        i = genotypes.index(incumbent)
        fitness = np.array([samples[g].mean for g in genotypes])
        if generation:
            p = adapt_p(p, selected.mean > previous_mean, config)
        previous_mean = selected.mean
        std = float(fitness.std())
        count = mutation_count(std, config)
        calls += len(outcomes)
        history.append({"generation": generation, "evaluations": calls,
                        "initial_calls": POPULATION, "extra_calls": EXTRA, "success_rate": sum(outcomes) / len(outcomes),
                        "incumbent_fitness": selected.mean, "incumbent_samples": selected.count,
                        "population_mean": float(fitness.mean()), "population_std": std,
                        "mutation_p": p, "mutations": count,
                        "extra_allocations": [{"genotype": np.asarray(g).reshape(4, 4).tolist(),
                                               "initial_samples": n, "extra_calls": samples[g].count - n,
                                               "fitness": samples[g].mean}
                                              for g, n in zip(candidates, before)]})
        if generation == config.generations - 1:
            break
        children = []
        for _ in range(POPULATION // 2):
            j = tournament(fitness, config.tournament, rng)
            children += [population[j].copy(), mutate(population[j], count, p, domain, rng)]
        if not any(np.array_equal(child, population[i]) for child in children):
            children[-1] = population[i].copy()
        population = np.asarray(children)
    return {"method": method, "domain": domain.name, "seed": seed, "config": config.metadata(),
            "evaluations": calls, "elapsed_seconds": perf_counter() - start,
            "best": {"genotype": population[i].tolist(), "fitness": selected.mean,
                     "generation": generation, "evaluation": {"fitness": selected.mean, "samples": selected.count,
                                                                 "first_evaluation": selected.first.metadata()}},
            "history": history}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--domain", choices=("maze", "zelda"), default="maze")
    parser.add_argument("--method", choices=(*METHODS, "both"), default="both")
    parser.add_argument("--symmetry", type=int, choices=(1, 8), default=1)
    parser.add_argument("--budget", type=int, default=1000)
    parser.add_argument("--seed-range", nargs=2, type=int, metavar=("START", "STOP"), default=(0, 30))
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    seeds = list(range(*args.seed_range))
    domain = MAZE if args.domain == "maze" else ZELDA
    wfc = Config(symmetry=args.symmetry)
    config = search_config(args.budget, wfc)
    args.output.mkdir(parents=True)
    summaries = {}
    for method in METHODS if args.method == "both" else (args.method,):
        finals = {}
        for seed in seeds:
            result = run_adaptive(method, domain, seed=seed, budget=args.budget, wfc=wfc)
            dest = args.output / method / f"seed_{seed}"
            dest.mkdir(parents=True)
            write_json(dest / "run.json", result)
            finals[seed] = result["best"]["fitness"]
        summaries[method] = {"runs": len(seeds), "per_seed_final_best": finals}
    write_json(args.output / "summary.json", {"domain": domain.name, "seeds": seeds, "budget": args.budget,
                                              "config": config.metadata(), "methods": summaries})


if __name__ == "__main__":
    main()
