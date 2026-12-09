"""Paper EA and random search over WFC inputs or full levels, with identical search rules."""
from dataclasses import asdict, dataclass, field
from math import isfinite, prod
from time import perf_counter

import numpy as np

from Python.WFC import Config
from .domains import MAZE

MUTATION_COUNT_RULES = ("inverse-std", "direct-std")
P_ADAPTATION_RULES = ("best-so-far", "generation-best", "reverse-best-so-far")
RANDOM_KEEP_BEST = ("none", "cached", "reevaluate")


@dataclass(frozen=True)
class SearchConfig:
    population: int = 10
    generations: int = 100
    tournament: int = 3
    min_mutations: int = 1
    max_mutations: int = 5
    std_reference: float = 0.25
    initial_p: float = 0.5
    p_decay: float = 0.9
    p_min: float = 0.1
    p_max: float = 1.0
    wfc: Config = field(default_factory=Config)
    repeats: int = 1  # evaluations averaged per individual and generation (paper's future work)
    mutation_count_rule: str = "inverse-std"
    p_adaptation_rule: str = "best-so-far"
    # E42 implementation variants; the defaults are the reproduction's choices.
    cache_unchanged: bool = False  # children identical to their parent reuse its evaluation
    tournament_replacement: bool = False  # tournament entrants drawn with replacement
    random_keep_best: str = "none"  # random search carries its best input: "none", "cached" or "reevaluate"

    def __post_init__(self):
        if min(self.population, self.generations, self.tournament, self.min_mutations, self.repeats) < 1:
            raise ValueError("population, generations, tournament, min_mutations and repeats must be positive")
        if self.population % 2:
            raise ValueError("population must be even: each parent yields a copy and a mutant")
        if self.tournament > self.population and not self.tournament_replacement:
            raise ValueError("tournament must not exceed population without replacement")
        if self.min_mutations > self.max_mutations:
            raise ValueError("min_mutations must not exceed max_mutations")
        if not isfinite(self.std_reference) or self.std_reference <= 0:
            raise ValueError("std_reference must be finite and positive")
        if not 0 < self.p_decay < 1 or not 0 <= self.p_min <= self.initial_p <= self.p_max <= 1:
            raise ValueError("need 0 < p_decay < 1 and 0 <= p_min <= initial_p <= p_max <= 1")
        for name, choices in (("mutation_count_rule", MUTATION_COUNT_RULES), ("p_adaptation_rule", P_ADAPTATION_RULES),
                              ("random_keep_best", RANDOM_KEEP_BEST)):
            if getattr(self, name) not in choices:
                raise ValueError(f"{name} must be one of {choices}")

    def metadata(self):
        # Options left at their defaults are omitted, so records written before an option existed stay unchanged.
        data = asdict(self)
        if self.repeats == 1:
            del data["repeats"]
        if self.mutation_count_rule == "inverse-std":
            del data["mutation_count_rule"]
        if self.p_adaptation_rule == "best-so-far":
            del data["p_adaptation_rule"]
        for key, default in (("cache_unchanged", False), ("tournament_replacement", False), ("random_keep_best", "none")):
            if data[key] == default:
                del data[key]
        return data


@dataclass
class RepeatedEvaluation:
    """One individual evaluated `repeats` times with independent seeds; fitness is the mean."""
    evaluations: list

    @property
    def fitness(self):
        return float(np.mean([e.fitness for e in self.evaluations]))

    @property
    def status(self):
        return "success" if all(e.status == "success" for e in self.evaluations) else "partial_failure"

    @property
    def wfc(self):  # the first repeat's generation, for rendering
        return self.evaluations[0].wfc

    @property
    def grid(self):
        return self.evaluations[0].grid

    def metadata(self):
        return {"repeats": len(self.evaluations), "fitness": self.fitness,
                "fitnesses": [e.fitness for e in self.evaluations],
                "evaluations": [e.metadata() for e in self.evaluations]}


@dataclass
class Elite:
    genotype: np.ndarray
    fitness: float
    generation: int
    evaluation: object

    def metadata(self):
        return {"genotype": self.genotype.tolist(), "fitness": self.fitness,
                "generation": self.generation, "evaluation": self.evaluation.metadata()}


@dataclass
class SearchResult:
    method: str
    domain: str
    seed: int
    config: SearchConfig
    history: list
    best: Elite
    evaluations: int
    elapsed_seconds: float

    def metadata(self):
        return {"method": self.method, "domain": self.domain, "seed": self.seed,
                "config": self.config.metadata(), "evaluations": self.evaluations,
                "elapsed_seconds": self.elapsed_seconds, "best": self.best.metadata(),
                "history": self.history}


def mutation_count(std, config):
    """Scale the candidate mutation count by the current generation's fitness spread."""
    span = config.max_mutations - config.min_mutations
    scaled = round(span * min(std / config.std_reference, 1.0))
    if config.mutation_count_rule == "direct-std":
        return config.min_mutations + scaled
    return config.max_mutations - scaled


def adapt_p(p, improved, config):
    """Adjust the per-candidate mutation probability based on the selected improvement signal."""
    if config.p_adaptation_rule == "reverse-best-so-far":
        improved = not improved
    p = p * config.p_decay if improved else p / config.p_decay
    return float(min(max(p, config.p_min), config.p_max))


def random_population(domain, size, rng):
    return rng.choice(np.asarray(domain.tiles), size=(size, *domain.shape))


def tournament(fitness, size, rng, replacement=False):
    if replacement:  # one scalar draw per entrant, as Go's Generator.Integers
        entrants = np.array([rng.integers(len(fitness)) for _ in range(size)])
    else:
        entrants = rng.choice(len(fitness), size=size, replace=False)
    return int(entrants[np.argmax(fitness[entrants])])


def mutate(genotype, count, p, domain, rng):
    """Pick `count` distinct positions; each is redrawn uniformly from the tileset with probability p."""
    child = genotype.copy()
    if not count:
        return child
    for pos in rng.choice(child.size, size=count, replace=False):
        if rng.random() < p:
            child.flat[pos] = rng.choice(np.asarray(domain.tiles))
    return child


def evaluate_population(population, domain, config, rng, cached=None):
    # repeats=1 draws exactly the seeds of the original protocol, so earlier runs reproduce. Seeds are drawn for
    # every individual; an individual with a cached evaluation (E42) keeps it and leaves its seeds unused.
    seeds = rng.integers(2**63, size=len(population) * config.repeats).reshape(len(population), config.repeats)
    cached = cached or [None] * len(population)
    if config.repeats == 1:
        return [c if c is not None else domain.evaluate(g, int(s[0]), config.wfc)
                for g, s, c in zip(population, seeds, cached)]
    return [c if c is not None else RepeatedEvaluation([domain.evaluate(g, int(x), config.wfc) for x in s])
            for g, s, c in zip(population, seeds, cached)]


def run(method, domain=MAZE, *, seed, config=SearchConfig()):
    """One run of `method` ("ea" or "random"); population * generations * repeats evaluations in total, fewer
    when cached evaluations are reused (E42)."""
    if method not in ("ea", "random"):
        raise ValueError("method must be 'ea' or 'random'")
    if method == "ea" and config.max_mutations > prod(domain.shape):
        raise ValueError("max_mutations must not exceed the number of genotype cells")
    start = perf_counter()
    rng = np.random.default_rng(seed)

    def new_population():
        return random_population(domain, config.population, rng)

    population = new_population()
    p, best, history = config.initial_p, None, []
    cached, calls = None, 0
    for gen in range(config.generations):
        evaluations = evaluate_population(population, domain, config, rng, cached)
        calls += (len(population) - sum(c is not None for c in (cached or []))) * config.repeats
        fitness = np.array([e.fitness for e in evaluations], dtype=float)
        i = int(np.argmax(fitness))
        improved = best is None or fitness[i] > best.fitness
        if improved:
            best = Elite(population[i].copy(), float(fitness[i]), gen, evaluations[i])
        if method == "ea" and gen > 0:
            p_improved = fitness[i] > history[-1]["best"] if config.p_adaptation_rule == "generation-best" else improved
            p = adapt_p(p, p_improved, config)
        std = float(fitness.std())
        raw = evaluations if config.repeats == 1 else [r for e in evaluations for r in e.evaluations]
        record = {"generation": gen, "best": float(fitness[i]), "mean": float(fitness.mean()),
                  "std": std, "best_so_far": best.fitness,
                  "success_rate": sum(r.status == "success" for r in raw) / len(raw)}
        if method == "ea":
            count = mutation_count(std, config)
            record.update(mutation_p=p, mutations=count)
        history.append(record)
        if gen == config.generations - 1:
            break
        if method == "random":
            population, cached = new_population(), None
            if config.random_keep_best != "none":  # the last fresh input gives way to the best so far
                population[-1] = best.genotype
                if config.random_keep_best == "cached":
                    cached = [None] * (len(population) - 1) + [best.evaluation]
            continue
        children, parents = [], []
        for j in (tournament(fitness, config.tournament, rng, config.tournament_replacement)
                  for _ in range(config.population // 2)):
            children += [population[j].copy(), mutate(population[j], count, p, domain, rng)]
            parents += [j, j]
        if not any(np.array_equal(c, population[i]) for c in children):
            children[-1], parents[-1] = population[i].copy(), i
        cached = None
        if config.cache_unchanged:
            cached = [evaluations[j] if np.array_equal(c, population[j]) else None for c, j in zip(children, parents)]
        population = np.asarray(children)
    return SearchResult(method, domain.name, seed, config, history, best, calls, perf_counter() - start)


def run_ea(domain=MAZE, *, seed, config=SearchConfig()):
    return run("ea", domain, seed=seed, config=config)


def run_random(domain=MAZE, *, seed, config=SearchConfig()):
    return run("random", domain, seed=seed, config=config)
