"""Run the preregistered E36 mutation-policy screen and independently confirm its frozen choice."""

import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass, replace
from itertools import product
import os
from pathlib import Path
import subprocess

import numpy as np

from .final_quality import Panel, load_source
from .go_final_quality import prefetch_go
from .paper_analysis import paper_curves, trajectory_metrics
from .paper_comparison import TIE
from .reproduce_paper import CONFIG, EVALUATIONS
from .common import read_json, ROOT, stats, write_csv, write_json


SCREEN_SEEDS = range(1000, 1030)
CONFIRM_SEEDS = range(2000, 2100)
HELDOUT_SEEDS = range(3000, 3030)
DEFAULT = "inv25-global90"
RANDOM = "random"
SHARD = 5
ZELDA_PRIMARY, ZELDA_SECONDARY = 0.6942, 0.690
ZELDA_REQUIRED = 0.10
MAZE_REQUIRED = (5.0, 95.0)
MAZE_MIDRANK_MARGIN = 5.0
MAZE_AUC_MARGIN = 0.010
BOOTSTRAP_DRAWS, BOOTSTRAP_SEED = 10_000, 2026
# domain: (Go scoring flags of the E17 setting, held-out qualification)
DOMAINS = {
    "maze": (("-size", "8", "-path-target", "32"), "connected"),
    "zelda": (("-tiles", "8", "-enemy-range", "1:25", "-path-target", "128"), "solvable"),
}


COUNT_POLICIES = {
    "inv10": ("inverse-std", 0.10, 1, 5),
    "inv25": ("inverse-std", 0.25, 1, 5),
    "inv50": ("inverse-std", 0.50, 1, 5),
    "dir25": ("direct-std", 0.25, 1, 5),
    "fixed3": ("inverse-std", 0.25, 3, 3),
}
P_POLICIES = {
    "global80": ("best-so-far", 0.80, 0.1, 1.0),
    "global90": ("best-so-far", 0.90, 0.1, 1.0),
    "global97": ("best-so-far", 0.97, 0.1, 1.0),
    "prev90": ("generation-best", 0.90, 0.1, 1.0),
    "reverse90": ("reverse-best-so-far", 0.90, 0.1, 1.0),
    "fixed50": ("best-so-far", 0.90, 0.50, 0.50),
}


@dataclass(frozen=True)
class Policy:
    count: str
    probability: str

    @property
    def name(self):
        return f"{self.count}-{self.probability}"

    @property
    def adaptive(self):
        return self.count != "fixed3" and self.probability != "fixed50"

    def config(self):
        count_rule, std, minimum, maximum = COUNT_POLICIES[self.count]
        p_rule, decay, p_min, p_max = P_POLICIES[self.probability]
        return replace(CONFIG, mutation_count_rule=count_rule, std_reference=std, min_mutations=minimum,
                       max_mutations=maximum, p_adaptation_rule=p_rule, p_decay=decay, p_min=p_min, p_max=p_max)


POLICIES = {policy.name: policy for policy in (Policy(*pair) for pair in product(COUNT_POLICIES, P_POLICIES))}
POLICY_IDS = {name: index for index, name in enumerate(POLICIES, 1)}


@dataclass(frozen=True)
class Shard:
    arm: str
    domain: str
    start: int
    stop: int

    @property
    def method(self):
        return RANDOM if self.arm == RANDOM else "ea"

    @property
    def policy(self):
        return POLICIES[DEFAULT if self.arm == RANDOM else self.arm]

    @property
    def folder(self):
        return Path(self.arm, self.domain, f"seeds{self.start}_{self.stop}")


def search_command(executable, job, output):
    cfg = job.policy.config()
    return [str(executable), "-domain", job.domain, "-method", job.method, "-representation", "wfc",
            "-seed-range", f"{job.start}:{job.stop}", "-population", str(cfg.population),
            "-generations", str(cfg.generations), "-tournament", str(cfg.tournament), "-repeats", str(cfg.repeats),
            "-min-mutations", str(cfg.min_mutations), "-max-mutations", str(cfg.max_mutations),
            "-std-reference", str(cfg.std_reference), "-mutation-count-rule", cfg.mutation_count_rule,
            "-p-adaptation-rule", cfg.p_adaptation_rule, "-p-decay", str(cfg.p_decay),
            "-p-min", str(cfg.p_min), "-p-max", str(cfg.p_max), "-genotype-size", "4", "-pattern-size", "2",
            "-input-periodic=true", "-output-periodic=false", "-symmetry", "8", "-max-steps=-1",
            *DOMAINS[job.domain][0], "-output", str(output)]


def run_shard(root, executable, job):
    folder = root / job.folder
    result = subprocess.run(search_command(executable, job, folder), cwd=ROOT / "Go",
                            env=os.environ | {"GOMAXPROCS": "1"}, capture_output=True, encoding="utf-8")
    if result.returncode:
        raise ValueError(f"{job.folder}: Go EA failed: {result.stderr.strip()}")
    return load_source(folder, methods=(job.method,))[1][job.method]


def run_panel(root, executable, workers, arms, seeds):
    jobs = [Shard(arm, domain, start, min(start + SHARD, seeds.stop))
            for domain in ("zelda", "maze") for arm in arms for start in range(seeds.start, seeds.stop, SHARD)]
    runs = {(arm, domain): [] for arm in arms for domain in DOMAINS}
    print(f"{root.name}: {len(jobs)} Go shards, {workers} workers", flush=True)
    with ThreadPoolExecutor(max_workers=workers) as pool:
        futures = {pool.submit(run_shard, root, executable, job): job for job in jobs}
        try:
            for count, future in enumerate(as_completed(futures), 1):
                job = futures[future]
                runs[job.arm, job.domain].extend(future.result())
                if count % 24 == 0 or count == len(jobs):
                    print(f"{root.name}: {count}/{len(jobs)} shards", flush=True)
        except Exception:
            for future in futures:
                future.cancel()
            raise
    for group in runs.values():
        group.sort(key=lambda run: run["seed"])
    return runs


def midrank_contribution(score, paper):
    if abs(score - paper) <= TIE:
        return 50.0
    return 100.0 if score < paper - TIE else 0.0


def per_seed_rows(runs, paper):
    rows = []
    for (arm, domain), group in runs.items():
        method = RANDOM if arm == RANDOM else "ea"
        paper_endpoint = paper[domain][method][-1]
        for run in group:
            history = run["history"]
            metrics = trajectory_metrics([step["best_so_far"] for step in history])
            rows.append({
                "arm": arm, "policy_id": POLICY_IDS.get(arm), "domain": domain, "method": method,
                "search_seed": run["seed"], **metrics,
                "hits_06942_by_27": metrics["generation_27"] >= ZELDA_PRIMARY if domain == "zelda" else None,
                "hits_0690_by_27": metrics["generation_27"] >= ZELDA_SECONDARY if domain == "zelda" else None,
                "paper_terminal_midrank_contribution": midrank_contribution(metrics["terminal"], paper_endpoint),
                "search_success": float(np.mean([step["success_rate"] for step in history])),
                "population_std": float(np.mean([step["std"] for step in history])),
                "mutation_count": float(np.mean([step["mutations"] for step in history])) if method == "ea" else None,
                "mutation_p": float(np.mean([step["mutation_p"] for step in history])) if method == "ea" else None,
                "mutation_count_times_p": float(np.mean([step["mutations"] * step["mutation_p"] for step in history]))
                if method == "ea" else None,
            })
    return rows


def group_metrics(rows, paper):
    grouped = {}
    for row in rows:
        grouped.setdefault((row["arm"], row["domain"]), []).append(row)
    arms = {}
    for (arm, domain), group in grouped.items():
        published = trajectory_metrics(paper[domain][group[0]["method"]])
        scores = {metric: stats([r[metric] for r in group])
                  for metric in ("initial", "early_auc", "generation_27", "terminal", "search_success", "population_std",
                                 "mutation_count", "mutation_p", "mutation_count_times_p") if group[0][metric] is not None}
        metrics = {"search_runs": len(group), **scores,
                   "paper_auc_error": abs(scores["early_auc"]["median"] - published["early_auc"]),
                   "paper_generation_27_error": abs(scores["generation_27"]["median"] - published["generation_27"]),
                   "paper_terminal_midrank": float(np.mean([r["paper_terminal_midrank_contribution"] for r in group]))}
        if domain == "zelda":
            metrics.update(hits_06942_by_27=sum(r["hits_06942_by_27"] for r in group),
                           hits_0690_by_27=sum(r["hits_0690_by_27"] for r in group))
        arms.setdefault(arm, {})[domain] = metrics
    return arms


def screening_ranking(arms):
    maze_default = arms[DEFAULT]["maze"]
    zelda_default = arms[DEFAULT]["zelda"]
    ranked = []
    for name in POLICIES:
        maze, zelda = arms[name]["maze"], arms[name]["zelda"]
        primary, secondary = zelda["hits_06942_by_27"], zelda["hits_0690_by_27"]
        midrank = maze["paper_terminal_midrank"]
        auc_error = maze["paper_auc_error"] - maze_default["paper_auc_error"]
        rank_shift = midrank - maze_default["paper_terminal_midrank"]
        eligible_rule = POLICIES[name].adaptive and name != DEFAULT
        higher_primary = primary > zelda_default["hits_06942_by_27"]
        gates = {"adaptive_nondefault": eligible_rule, "zelda_primary_higher": higher_primary,
                 "zelda_primary_at_least_10pct": primary / zelda["search_runs"] >= ZELDA_REQUIRED,
                 "maze_midrank_in_range": MAZE_REQUIRED[0] <= midrank <= MAZE_REQUIRED[1],
                 "maze_midrank_loss_at_most_5pp": rank_shift >= -MAZE_MIDRANK_MARGIN,
                 "maze_auc_error_increase_at_most_0010": auc_error <= MAZE_AUC_MARGIN}
        ranked.append({"arm": name, "policy_id": POLICY_IDS[name], "eligible": all(gates.values()),
                       "gates": gates, "zelda_hits_06942_by_27": primary, "zelda_hits_0690_by_27": secondary,
                       "zelda_generation_27_error": zelda["paper_generation_27_error"],
                       "maze_paper_terminal_midrank": midrank, "maze_midrank_change_pp": rank_shift,
                       "maze_auc_error_increase": auc_error})
    return sorted(ranked, key=lambda r: (-r["zelda_hits_06942_by_27"], -r["zelda_hits_0690_by_27"],
                                         r["zelda_generation_27_error"], r["policy_id"]))


def select_candidate(ranking):
    selected = next((row["arm"] for row in ranking if row["eligible"]), None)
    if selected is not None:
        return {"candidate": selected, "reason": "screening_qualified"}
    fallback = next((row["arm"] for row in ranking
                     if row["gates"]["adaptive_nondefault"] and row["gates"]["zelda_primary_higher"]), None)
    return {"candidate": fallback, "reason": "evaluate_tradeoff" if fallback else "no_improved_adaptive_policy"}


def screen(output, executable, workers):
    path = output / "screen"
    runs = run_panel(path / "raw", executable, workers, [*POLICIES, RANDOM], SCREEN_SEEDS)
    paper = paper_curves()
    rows = per_seed_rows(runs, paper)
    arms = group_metrics(rows, paper)
    ranking = screening_ranking(arms)
    selected = select_candidate(ranking)
    summary = {"search_runs": len(rows), "search_evaluations": len(rows) * EVALUATIONS,
               "paper": {d: {m: trajectory_metrics(c) for m, c in curves.items()} for d, curves in paper.items()},
               "arms": arms, "ranking": ranking, "selection": selected}
    write_json(path / "summary.json", summary)
    write_csv(path / "per_seed.csv", rows)
    frozen = {**selected, "policy_id": POLICY_IDS.get(selected["candidate"]),
              "confirm_search_seeds": list(CONFIRM_SEEDS), "heldout_generation_seeds": list(HELDOUT_SEEDS)}
    write_json(output / "selection.json", frozen)
    print(f"E36 selection: {frozen['candidate']} ({frozen['reason']})", flush=True)


def paired_effect(candidate, default):
    difference = np.asarray(candidate, dtype=float) - np.asarray(default, dtype=float)
    rng = np.random.default_rng(BOOTSTRAP_SEED)
    samples = rng.choice(difference, (BOOTSTRAP_DRAWS, len(difference))).mean(axis=1)
    return {"difference": float(difference.mean()), "one_sided_95pct_lower": float(np.quantile(samples, 0.05))}


def confirmation(rows, arms, candidate):
    if candidate is None:
        return {"candidate": None, "joint_success": False, "reason": "no_frozen_candidate"}

    def values(arm, domain, key):
        return [row[key] for row in rows if (row["arm"], row["domain"]) == (arm, domain)]

    primary = [values(arm, "zelda", "hits_06942_by_27") for arm in (candidate, DEFAULT)]
    rank = [values(arm, "maze", "paper_terminal_midrank_contribution") for arm in (candidate, DEFAULT)]
    zelda, maze = paired_effect(*primary), paired_effect(*rank)
    maze_midrank = float(np.mean(rank[0]))
    auc_error_increase = arms[candidate]["maze"]["paper_auc_error"] - arms[DEFAULT]["maze"]["paper_auc_error"]
    gates = {"zelda_primary_at_least_10pct": float(np.mean(primary[0])) >= ZELDA_REQUIRED,
             "zelda_primary_lower_bound_positive": zelda["one_sided_95pct_lower"] > 0.0,
             "maze_midrank_in_range": MAZE_REQUIRED[0] <= maze_midrank <= MAZE_REQUIRED[1],
             "maze_midrank_no_point_decline": maze["difference"] >= 0.0,
             "maze_midrank_lower_bound_at_least_minus_5pp": maze["one_sided_95pct_lower"] >= -MAZE_MIDRANK_MARGIN,
             "maze_auc_error_increase_at_most_0010": auc_error_increase <= MAZE_AUC_MARGIN}
    return {"candidate": candidate, "joint_success": all(gates.values()), "gates": gates,
            "zelda_primary_hit_rate_difference": zelda, "maze_midrank_difference_pp": maze,
            "maze_auc_error_increase": auc_error_increase}


def heldout(runs, executable, workers):
    panel = Panel(HELDOUT_SEEDS)
    items = [(run["domain"], run["best"]["genotype"], run["config"]["wfc"])
             for group in runs.values() for run in group]
    prefetch_go(panel, items, executable, workers)
    rows, raw, groups = [], [], {}
    for (arm, domain), group in runs.items():
        qualification = DOMAINS[domain][1]
        group_rows = []
        for run in group:
            quality = panel.quality(run["domain"], run["best"]["genotype"], run["config"]["wfc"])
            key = {"arm": arm, "domain": domain, "method": run["method"], "search_seed": run["seed"]}
            group_rows.append({**key, "final_quality": quality["mean"], "generation_success": quality["success_rate"],
                               "qualification_rate": quality["qualifications"][qualification] / len(HELDOUT_SEEDS)})
            raw.append({**key, "genotype": run["best"]["genotype"], **quality})
        rows.extend(group_rows)
        groups.setdefault(arm, {})[domain] = {
            "qualification": qualification,
            **{metric: stats([record[metric] for record in group_rows])
               for metric in ("final_quality", "generation_success", "qualification_rate")},
        }
    return rows, raw, groups


def confirm(output, executable, scorer, workers, frozen):
    selection = read_json(frozen)
    path = output / "confirm"
    candidate = selection["candidate"]
    arm_names = (DEFAULT, RANDOM) if candidate is None else (DEFAULT, candidate, RANDOM)
    runs = run_panel(path / "raw", executable, workers, arm_names, CONFIRM_SEEDS)
    paper = paper_curves()
    rows = per_seed_rows(runs, paper)
    arms = group_metrics(rows, paper)
    decision = confirmation(rows, arms, candidate)
    heldout_rows, raw, heldout_groups = heldout(runs, scorer, workers)
    print(f"E36 held-out complete: {len(heldout_rows)} frozen elites", flush=True)
    summary = {"selection": selection, "search_runs": len(rows), "search_evaluations": len(rows) * EVALUATIONS,
               "heldout_attempts": len(heldout_rows) * len(HELDOUT_SEEDS), "arms": arms,
               "confirmation": decision, "heldout": heldout_groups}
    write_csv(path / "per_seed.csv", rows)
    write_csv(path / "heldout_per_seed.csv", heldout_rows)
    write_json(path / "heldout_raw.json", raw)
    write_json(path / "summary.json", summary)
    print(f"E36 confirmation complete, both-domain criteria met: {decision['joint_success']}", flush=True)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    phases = parser.add_subparsers(dest="phase", required=True)
    screening = phases.add_parser("screen")
    validation = phases.add_parser("confirm")
    for phase in (screening, validation):
        phase.add_argument("--go-ea", type=Path, required=True)
        phase.add_argument("--output", type=Path, default=ROOT / "runs/e36_mutation_sweep")
        phase.add_argument("--workers", type=int, default=8)
    validation.add_argument("--go-scorer", type=Path, required=True)
    validation.add_argument("--frozen", type=Path, required=True, help="selection.json written by the screen phase")
    args = parser.parse_args(argv)
    output, executable = args.output.resolve(), args.go_ea.resolve()
    if args.phase == "screen":
        screen(output, executable, args.workers)
    else:
        confirm(output, executable, args.go_scorer.resolve(), args.workers, args.frozen.resolve())


if __name__ == "__main__":
    main()
