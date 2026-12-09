"""Tasks for the paper baseline, early extensions, and paper diagnostics."""

from pathlib import Path

from .curve_consistency import pools
from .figure1_forensics import ENUMERATIONS
from .fit_confirmation import stem
from .input_periodic import SOURCES
from .run_algorithms import PAPER as ALGORITHM_BASELINES, searches as algorithm_searches


EARLY_SEARCHES = (
    ("E01", "e01_maze_path16", ("--path-target", "16")),
    ("E02", "e02_maze_path32", ()),
    ("E03", "e03_maze_path32_nonperiodic_input", ("--no-input-periodic",)),
    ("E04", "e04_zelda", ("--domain", "zelda")),
    ("E05", "e05_zelda_enemies15to25", ("--domain", "zelda", "--enemy-range", "15", "25")),
    ("E06", "e06_zelda_6tiles", ("--domain", "zelda", "--tiles", "6")),
    ("E07", "e07_zelda_nonperiodic_input", ("--domain", "zelda", "--no-input-periodic")),
    ("E10", "e10_direct_maze", ("--domain", "maze", "--representation", "direct")),
    ("E11", "e11_direct_zelda", ("--domain", "zelda", "--representation", "direct")),
)
DOMAINS = ("maze", "zelda")
SYMMETRIES = (1, 8)
REPEATS = (1, 2, 5, 10)


def summaries(folders):
    return tuple(folder / "summary.json" for folder in folders)


def experiment(ctx, key, exps, module, folder, *args, inputs=(), files=("summary.json",)):
    return ctx.step(key, exps, ctx.py(module, "--output", folder, *args), inputs=inputs,
                    outputs=tuple(folder / name for name in files), owned=(folder,))


def search(ctx, key, exps, folder, *args, seeds="0:30"):
    return ctx.step(key, exps, ctx.go("ea", "-seed-range", seeds, "-output", folder, *args),
                    outputs=summaries((folder,)), owned=(folder,))


def tasks(ctx):
    run = ctx.runs
    paper = run / "paper_e17"
    yield ctx.step("paper-e17", ("E17",), ctx.py("reproduce_paper", "--output", paper),
                   outputs=tuple(paper / name for name in ("summary.json", "per_seed.csv", "paper_comparison.json",
                                                          "paper_comparison.png", "representative_levels.png",
                                                          "maze/summary.json", "zelda/summary.json")), owned=(paper,))
    for number, name, flags in EARLY_SEARCHES:
        folder = run / name
        yield ctx.step(name, (number,), ctx.py("", *flags, "--seed-range", "0", "30", "--output", folder),
                       outputs=(folder / "summary.json", folder / "curves.png"), owned=(folder,))

    yield from enumerations(ctx)
    yield from representation(ctx)
    yield from repeats(ctx)
    yield from global_experiments(ctx)
    yield from diagnostics(ctx)


def enumerations(ctx):
    run = ctx.runs
    for symmetry, wraps, name, exps in (
        (1, True, "maze_enumeration_path32_seeds_0_29", ("E08",)),
        (1, False, "maze_enumeration_path32_nonperiodic_seeds_0_29", ("E09",)),
        (8, True, "maze_enumeration_path32_symmetry8_seeds_0_29", ("E19",)),
    ):
        folder = run / name
        yield ctx.step(name, exps, ctx.go("enumerate", "-symmetry", str(symmetry),
                                         f"-input-periodic={str(wraps).lower()}", "-workers", str(ctx.workers),
                                         "-seed-range", "0:30", "-output", folder),
                       outputs=(folder / "summary.json", folder / "scores.csv", folder / "best_outputs.json"), owned=(folder,))
        if symmetry == 1:
            check = run / f"{name}_check"
            yield experiment(ctx, f"{name}_check", exps, "Python.evaluation.check_enumeration", check,
                             "--go", folder, inputs=(folder / "summary.json", folder / "scores.csv"), files=("report.json",))
    for setting, name in ENUMERATIONS.items():
        s, wrap = setting.split("/")
        folder = run / name
        yield ctx.step(name, (), ctx.go("enumerate", "-symmetry", s.removeprefix("sym"),
                                       f"-input-periodic={str(wrap == 'wrap').lower()}", "-workers", str(ctx.workers),
                                       "-seed-range", "30:60", "-output", folder),
                       outputs=(folder / "summary.json", folder / "scores.csv", folder / "best_outputs.json"), owned=(folder,))


def representation(ctx):
    run = ctx.runs
    go_root = run / "e12_go_timing"
    pairs = (
        ("e02_maze_path32", ()), ("e03_maze_path32_nonperiodic_input", ("-input-periodic=false",)),
        ("e04_zelda", ("-domain", "zelda")), ("e10_direct_maze", ("-representation", "direct")),
        ("e11_direct_zelda", ("-representation", "direct", "-domain", "zelda")),
    )
    for name, flags in pairs:
        yield search(ctx, f"e12_go_{name}", ("E12",), go_root / name, *flags)
    inputs = (*summaries(folder / name for name, _ in pairs for folder in (run, go_root)),
              run / "maze_enumeration_path32_seeds_0_29/scores.csv",
              run / "maze_enumeration_path32_nonperiodic_seeds_0_29/scores.csv")
    yield experiment(ctx, "e12_representation", ("E12",), "compare_representations", run / "e12_representation_comparison",
                     "--go-root", go_root, inputs=inputs,
                     files=("summary.json", "per_seed.csv", "costs.csv", "search_curves.png",
                            "final_quality.png", "representative_levels.png"))


def repeats(ctx):
    run = ctx.runs
    folders = {}
    for domain, initial in zip(DOMAINS, ("E13", "E14")):
        for symmetry in SYMMETRIES:
            paths = []
            for k in REPEATS:
                prefix = f"go_e{initial[1:]}_{domain}" if symmetry == 1 else f"go_e23_{domain}_symmetry8"
                folder = run / f"{prefix}_repeats{k}"
                yield search(ctx, folder.name, (initial if symmetry == 1 else "E23",), folder,
                             "-domain", domain, "-symmetry", str(symmetry), "-repeats", str(k),
                             "-generations", str(100 // k))
                paths.append(folder)
            folders[domain, symmetry] = paths
    yield experiment(ctx, "e15_compare_repeats", ("E15",), "compare_repeats", run / "e15_repeated_evaluation",
                     "--maze-prefix", run / "go_e13_maze_repeats", "--zelda-prefix", run / "go_e14_zelda_repeats",
                     inputs=summaries((*folders["maze", 1], *folders["zelda", 1])),
                     files=("summary.json", "per_seed.csv", "final_quality.png"))
    source_searches = [run / SOURCES["maze", 1][0], run / SOURCES["maze", 1][1], run / SOURCES["zelda", 1][0]]
    e12_csv = run / "e12_representation_comparison/per_seed.csv"
    e16_tables = [run / f"maze_enumeration_path32_{boundary}seeds_{seeds}/scores.csv"
                  for boundary in ("", "nonperiodic_") for seeds in ("0_29", "30_59")]
    yield experiment(ctx, "e16_heldout", ("E16",), "heldout", run / "e16_heldout_seeds", "--e12-csv", e12_csv,
                     inputs=(*summaries((*source_searches, *folders["maze", 1][1:], *folders["zelda", 1][1:])),
                             *e16_tables, e12_csv), files=("summary.json", "per_elite.csv", "heldout.png"))
    for domain in DOMAINS:
        output = run / "e23_final_quality"
        panels = tuple(output / f"e23_{domain}_seeds_{seeds}" for seeds in ("0_29", "30_59"))
        yield ctx.step(f"e23_{domain}_heldout", ("E23",),
                       ctx.py("repeat_symmetry", "--domain", domain, "--output", output,
                              "--go-scorer", ctx.exe("finalquality"), "--workers", str(ctx.workers)),
                       inputs=summaries(folders[domain, 8]), outputs=(*summaries(panels),
                               *(p / "per_seed.csv" for p in panels)), owned=panels)
    adaptive = []
    for domain in DOMAINS:
        for symmetry in SYMMETRIES:
            folder = run / f"e27_adaptive_{domain}_sym{symmetry}"
            adaptive.append(folder)
            yield ctx.step(folder.name, ("E27",), ctx.go("adaptive", "-domain", domain, "-symmetry", str(symmetry),
                                                       "-workers", str(ctx.workers), "-output", folder),
                           outputs=summaries((folder,)), owned=(folder,))
    yield experiment(ctx, "e27_compare_adaptive", ("E27",), "compare_adaptive", run / "e27_adaptive_reevaluation",
                     "--go-scorer", ctx.exe("finalquality"), "--workers", str(ctx.workers),
                     inputs=summaries((*adaptive, *(folder for group in folders.values() for folder in group))),
                     files=("summary.json", "per_seed.csv", "final_quality.png"))


def global_experiments(ctx):
    run = ctx.runs
    maze_sources = tuple(run / SOURCES["maze", s][0] for s in SYMMETRIES)
    maze_train = tuple(run / f"maze_enumeration_path32_{prefix}seeds_0_29" for prefix in ("", "symmetry8_"))
    maze_test = tuple(run / f"maze_enumeration_path32_{prefix}seeds_30_59" for prefix in ("", "symmetry8_"))
    yield experiment(ctx, "e19_landscape", ("E19",), "landscape", run / "e19_maze_landscape",
                     inputs=(*summaries(maze_sources), *(p / "scores.csv" for p in (*maze_train, *maze_test))),
                     files=("summary.json", "elites.csv", "landscape.png"))
    zelda_sources = [run / SOURCES["zelda", s][0] for s in SYMMETRIES]
    for symmetry in SYMMETRIES:
        for pipe in ("placement", "repair"):
            folder = run / f"go_e20_{pipe}_symmetry{symmetry}"
            zelda_sources.append(folder)
            extra = ("-repair-cap", "32", "-repair-penalty", "0.01") if pipe == "repair" else ()
            yield search(ctx, folder.name, ("E20",), folder, "-domain", f"zelda-{pipe}", "-symmetry", str(symmetry), *extra)
    zelda, maze = run / "e20_zelda_global_processing", run / "e21_maze_repair"
    yield experiment(ctx, "e20_zelda_processing", ("E20",), "global_processing", zelda, "zelda",
                     "--workers", str(ctx.workers), inputs=summaries((*zelda_sources, run / "e11_direct_zelda")),
                     files=("summary.json", "per_level.csv", "per_exemplar.csv", "pass_rate.png"))
    yield experiment(ctx, "e21_maze_repair", ("E21",), "global_processing", maze, "maze",
                     "--workers", str(ctx.workers), inputs=(*summaries((*maze_sources, run / "e10_direct_maze")),
                                                           *(p / "scores.csv" for p in maze_train)),
                     files=("summary.json", "per_level.csv", "pass_rate.png"))
    replay = run / "e20_e22_replay"
    yield experiment(ctx, "e22_global_replay", ("E20", "E21", "E22"), "global_replay", replay,
                     "--go", ctx.exe("globalcheck"), "--workers", str(ctx.workers),
                     inputs=(zelda / "per_level.csv", maze / "per_level.csv"),
                     files=("e20_zelda_unlimited/summary.json", "e20_zelda_unlimited/per_level.csv",
                            "e21_maze_repair_paths/summary.json", "e21_maze_repair_paths/per_level.csv",
                            "e22_reliability/summary.json", "e22_reliability/per_exemplar.csv"))
    extra = [run / s.generated_folder.name for s in algorithm_searches()
             if not (s.command == "ea" and s.population == 10 and s.budget == 1000)]
    baselines = tuple(run / Path(folder).relative_to("runs") for folder in ALGORITHM_BASELINES.values())
    yield ctx.step("e24_algorithm_searches", ("E24",), ctx.py("run_algorithms", "--workers", str(ctx.workers)),
                   inputs=summaries(baselines), outputs=summaries(extra))
    yield experiment(ctx, "e24_compare_algorithms", ("E24",), "compare_algorithms", run / "e24_algorithm_comparison",
                     "--go-scorer", ctx.exe("finalquality"), "--workers", str(ctx.workers),
                     inputs=summaries((*baselines, *extra)),
                     files=("summary.json", "table.csv", "per_run.csv", "curves.csv", "algorithms.png", "curves.png"))


def diagnostics(ctx):
    run = ctx.runs
    scorer, workers = ctx.exe("finalquality"), str(ctx.workers)
    baselines = {key: run / pair[0] for key, pair in SOURCES.items()}
    labels = [f"{domain}_sym{sym}={folder.as_posix()}" for (domain, sym), folder in baselines.items()]
    yield experiment(ctx, "e17_generation_seeds_0_29", ("E17",), "final_quality", run / "e17_symmetry_final_quality",
                     "--go-scorer", scorer, "--workers", workers, "--seed-range", "0", "30", "--runs", *labels,
                     inputs=summaries(baselines.values()), files=("summary.json", "per_seed.csv"))
    yield experiment(ctx, "e18_symmetry_evidence", ("E18",), "symmetry_evidence", run / "e18_zelda_random_gap",
                     files=("evidence.json",))

    for domain in DOMAINS:
        folder = run / SOURCES[domain, 8][1]
        yield search(ctx, folder.name, ("E34",), folder, "-domain", domain, "-symmetry", "8", "-input-periodic=false")
    sources = tuple(run / name for pair in SOURCES.values() for name in pair)
    heldout = run / "e34_input_periodic"
    yield experiment(ctx, "e34_input_periodic", ("E34",), "input_periodic", heldout,
                     "--go-scorer", scorer, "--workers", workers, inputs=summaries(sources),
                     files=("summary.json", "per_seed.csv", "paper_open_input.png"))
    yield experiment(ctx, "e34_paper_trajectories", ("E34",), "paper_analysis", run / "paper_analysis",
                     "--heldout", heldout / "per_seed.csv", inputs=(*summaries(sources), heldout / "per_seed.csv"),
                     files=("paper_analysis.json", "paper_analysis_per_seed.csv"))
    confirm = []
    for (domain, symmetry) in SOURCES:
        for boundary in ("periodic", "open"):
            folder = run / f"{stem(domain, symmetry, boundary)}_go"
            confirm.append(folder)
            yield search(ctx, folder.name, ("E35",), folder, "-domain", domain, "-symmetry", str(symmetry),
                         f"-input-periodic={str(boundary == 'periodic').lower()}", seeds="60:90")
    yield experiment(ctx, "e35_fit_confirmation", ("E35",), "fit_confirmation", run / "e35_fit_confirmation",
                     inputs=summaries((*sources, *confirm)), files=("summary.json", "per_seed.csv"))

    wrapped = []
    for (domain, symmetry) in SOURCES:
        folder = run / f"e28_{domain}_sym{symmetry}_go"
        wrapped.append(folder)
        yield search(ctx, folder.name, ("E28",), folder, "-domain", domain, "-symmetry", str(symmetry), "-output-periodic")
    output_periodic = run / "e28_output_periodic"
    yield experiment(ctx, "e28_output_periodic", ("E28",), "output_periodic", output_periodic,
                     "--go-scorer", scorer, "--workers", workers, inputs=summaries((*baselines.values(), *wrapped)),
                     files=("summary.json", "per_seed.csv", "paper_wrapped.png"))
    yield experiment(ctx, "e37_zelda_geometry", ("E37",), "zelda_geometry", run / "e37_zelda_geometry",
                     "--go-wfc", ctx.exe("wfc"), "--workers", workers, inputs=summaries((run / "paper_e17/zelda",)),
                     files=("summary.json", "per_seed.csv", "per_level.csv"))

    mutation = run / "e36_mutation_sweep"
    curve_sources = summaries(dict.fromkeys(run / name for group in pools().values() for subgroup in group.values() for name in subgroup))
    updated_curves = tuple(path for path in curve_sources if path.is_relative_to(mutation / "confirm"))
    yield ctx.step("e36_screen", ("E36",),
                   ctx.py("mutation_sweep", "screen", "--go-ea", ctx.exe("ea"), "--output", mutation, "--workers", workers),
                   outputs=(mutation / "selection.json", mutation / "screen/summary.json", mutation / "screen/per_seed.csv"),
                   owned=(mutation / "screen", mutation / "selection.json"))
    yield ctx.step("e36_confirm", ("E36",),
                   ctx.py("mutation_sweep", "confirm", "--go-ea", ctx.exe("ea"), "--go-scorer", scorer,
                          "--output", mutation, "--frozen", mutation / "selection.json", "--workers", workers),
                   inputs=(mutation / "selection.json",),
                   outputs=(*updated_curves, *(mutation / "confirm" / name for name in
                              ("summary.json", "per_seed.csv", "heldout_per_seed.csv", "heldout_raw.json"))),
                   owned=(mutation / "confirm",))
    implementation = run / "e42_implementation_sweep"
    sweep = ("--output", implementation, "--go-ea", ctx.exe("ea"), "--workers", workers)
    yield ctx.step("e42_screen", ("E42",), ctx.py("implementation_sweep", "screen", *sweep),
                   outputs=(implementation / "selection.json",), owned=(implementation / "selection.json", implementation / "screen"))
    yield ctx.step("e42_confirm", ("E42",),
                   ctx.py("implementation_sweep", "confirm", *sweep, "--go-scorer", scorer,
                          "--frozen", implementation / "selection.json"),
                   inputs=(implementation / "selection.json",),
                   outputs=(implementation / "confirm_summary.json", implementation / "confirm_heldout_per_seed.csv"),
                   owned=tuple(implementation / name for name in ("confirm", "confirm_summary.json", "confirm_heldout_per_seed.csv")))

    yield experiment(ctx, "e40_curve_consistency", ("E40",), "curve_consistency", run / "e40_curve_consistency",
                     inputs=curve_sources, files=("summary.json", "per_curve.csv", "profiles.png"))
    other = (run / "e05_zelda_enemies15to25/summary.json", run / "e06_zelda_6tiles/summary.json",
             run / "e20_zelda_global_processing/per_exemplar.csv", run / "e27_adaptive_reevaluation/per_seed.csv")
    yield experiment(ctx, "e41_robustness", ("E41",), "robustness", run / "e41_robustness",
                     "--source-dir", run, "--e36-dir", mutation / "confirm",
                     inputs=(*other, heldout / "per_seed.csv", output_periodic / "per_seed.csv",
                             *(mutation / "confirm" / name for name in ("summary.json", "per_seed.csv", "heldout_per_seed.csv"))),
                     files=("summary.json", "claims.csv"))
    yield experiment(ctx, "e43_figure1", ("E43",), "figure1_forensics", run / "e43_figure1",
                     "--go-scorer", scorer, "--workers", workers, "--elites-csv", heldout / "per_seed.csv",
                     inputs=(heldout / "per_seed.csv", *(run / name / "scores.csv" for name in ENUMERATIONS.values())),
                     files=("summary.json", "recovered_inputs.json"))
