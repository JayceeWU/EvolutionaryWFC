"""Recipes for the larger representation, native benchmark, and follow-up studies."""

from .exhaustive_size import table_name
from .genotype_ablation import conditions
from .global_processing import MAZE_ENUMERATIONS, MAZE_SOURCES, ZELDA_SOURCES, ZELDA_DIRECT, MAZE_DIRECT
from .native_binary import label as binary_table_name
from .run_algorithms import PAPER, searches


def tasks(ctx):
    run = ctx.runs
    w = str(ctx.workers)
    ea, enum, scorer = (ctx.exe(name) for name in ("ea", "enumerate", "finalquality"))
    table_files = ("summary.json", "scores.csv", "metrics.csv", "best_outputs.json")
    maze_train = tuple(run / f"maze_enumeration_path32_{tag}seeds_0_29" for tag in ("", "symmetry8_"))
    maze_test = tuple(run / f"maze_enumeration_path32_{tag}seeds_30_59" for tag in ("", "symmetry8_"))
    maze_elites = tuple(run / PAPER["maze", rep].split("/", 1)[1]
                        for rep in ("wfc_symmetry1", "wfc_symmetry8", "direct"))
    native = run / "e31_benchmark_domains"

    def python_step(key, exps, module, destination, *args, files=("summary.json",), inputs=()):
        return ctx.step(key, exps, ctx.py(module, *args, "--output", destination),
                        inputs=inputs, outputs=tuple(destination / name for name in files), owned=(destination,))

    e29 = run / "e29_exhaustive"
    e29_tables = []
    for size in (32, 8, 16):
        for sym in (1, 8):
            for start in ((0, 30) if size == 32 else (30,)):
                name = table_name(size, sym, start)
                table = e29 / name
                e29_tables.append(table)
                yield ctx.step(f"e29-enumerate-{name}", (), ctx.go("enumerate", "-size", str(size),
                               "-symmetry", str(sym), "-seed-range", f"{start}:{start + 30}", "-metrics",
                               "-workers", w, "-checkpoint-dir", e29 / "checkpoints" / name, "-output", table),
                               outputs=tuple(table / file for file in table_files), owned=(table,))
    yield python_step("e29-analysis", ("E29",), "exhaustive_size", run / "e29_maze_cross_size",
                      "--tables", e29, files=("summary.json", "optimum_transfer.csv", "qualification.png"),
                      inputs=tuple(p / name for p in maze_train for name in ("summary.json", "scores.csv"))
                      + tuple(p / name for p in e29_tables for name in table_files))

    yield ctx.step("e31-benchmark-domains", ("E31",),
                   ctx.py("benchmark_domains", "--output", native, "--go-generator", ctx.exe("wfc"), "--workers", w),
                   outputs=(native / "pilot.json", native / "checkpoints", native / "result/summary.json",
                            native / "result/per_seed.csv", native / "result/per_level.csv",
                            native / "result/native_comparison.png"), owned=(native / "result",))
    e32_tables = run / "e32_native_binary"
    native_tables = []
    for sym in (1, 8):
        for start in (0, 30):
            name = binary_table_name(sym, start)
            table = e32_tables / name
            native_tables.append(table)
            yield ctx.step(f"e32-enumerate-{name}", (),
                           ctx.py("native_binary", "run", "--enumerator", enum, "--workers", w,
                                  "--symmetry", str(sym), "--start", str(start), "--output", e32_tables),
                           outputs=tuple(table / file for file in table_files), owned=(table,))
    e32 = run / "e32_binary_search"
    for phase, folder, files in (
        ("audit", "audit", ("summary.json", "replay.csv", "heldout.csv", "pilot.csv", "first_hit.csv")),
        ("run", "study", ("summary.json", "per_run.csv", "per_level.csv")),
    ):
        yield ctx.step(f"e32-{folder}", (), ctx.py("binary_experiment", phase, "--archive", native,
                       "--go-generator", ctx.exe("wfc"), "--workers", w, "--output", e32),
                       inputs=(native / "checkpoints",), outputs=tuple(e32 / folder / name for name in files),
                       owned=(e32 / folder,))
    yield python_step("e32-analysis", ("E32",), "native_binary", run / "e32_native_binary_analysis",
                      "compare", "--tables", e32_tables, "--e31", native, files=("summary.json", "e31_elite_ranks.csv"),
                      inputs=(native / "checkpoints", e32 / "audit/summary.json", e32 / "study/summary.json")
                      + tuple(p / name for p in native_tables for name in table_files))

    e33 = run / "e33_smb_diagnostic"
    for phase, args, inputs, files in (
        ("baseline", ("--source", native, "--go-generator", ctx.exe("wfc")), (native / "checkpoints",),
         ("summary.json", "per_level.csv", "maps.npz", "map_examples.png")),
        ("repair", ("--repair",), (e33 / "baseline/summary.json", e33 / "baseline/per_level.csv",
                                    e33 / "baseline/maps.npz"),
         ("summary.json", "per_level.csv", "per_seed.csv", "repair_examples.png")),
    ):
        yield ctx.step(f"e33-{phase}", ("E33",) if phase == "repair" else (),
                       ctx.py("smb_diagnostics", "--output", e33, "--workers", "1", *args),
                       inputs=inputs, outputs=tuple(e33 / phase / name for name in files), owned=(e33 / phase,))
    e44_paths = (native / "result/per_seed.csv", e32 / "study/per_run.csv", e33 / "repair/per_seed.csv")
    yield python_step("e44-statistical-audit", ("E44",), "study_inference", run / "e44_statistical_audit",
                      "historical", "--e31", e44_paths[0], "--e32", e44_paths[1], "--e33", e44_paths[2],
                      files=("summary.json", "comparisons.csv"), inputs=e44_paths)
    yield python_step("e47-smb-mask", ("E47",), "smb_position_mask", run / "e47_smb_position_mask",
                      "--source", native, "--workers", "1", inputs=(native / "checkpoints",),
                      files=("summary.json", "frozen_inputs.json", "catalog_audit.json", "per_level.csv", "per_seed.csv"))

    # E25 reports the pre-E29 uniform rank sample and the original runtime pilot, not the E29 all-ID result.
    e25_inputs = [*(p / name for p in (*maze_train, *maze_test) for name in ("summary.json", "scores.csv")),
                  *(p / "summary.json" for p in maze_elites)]
    for size in (16, 32):
        table = run / f"e25_direct_maze_size{size}"
        yield ctx.step(f"e25-direct-size{size}", (), ctx.go("ea", "-domain", "maze", "-representation", "direct",
                       "-size", str(size), "-method", "ea", "-seed-range", "0:30", "-output", table),
                       outputs=(table / "summary.json",), owned=(table,))
        e25_inputs.append(table / "summary.json")
    for sym in (1, 8):
        table = e29 / table_name(16, sym, 30)
        e25_inputs.extend((table / "summary.json", table / "scores.csv"))
        for start in (15616, 32256, 48900, 60160):
            table = run / f"e25_runtime_size32_sym{sym}_{start}"
            yield ctx.step(f"e25-runtime-sym{sym}-{start}", (), ctx.go("enumerate", "-size", "32", "-symmetry", str(sym),
                           "-seed-range", "30:35", "-id-range", f"{start}:{start + 256}", "-workers", "2",
                           "-output", table), outputs=(table / "summary.json",), owned=(table,))
            e25_inputs.append(table / "summary.json")
    yield python_step("e25-cross-size", ("E25",), "cross_size", run / "e25_maze_cross_size",
                      "--go", ctx.exe("maze-panel"), "--workers", w, "--size16-tables", e29,
                      inputs=e25_inputs, files=("summary.json", "per_exemplar.csv", "rank_sample.csv", "cross_size.png",
                                                "per_level.jsonl", "rank_levels.jsonl"))

    baseline_dirs = tuple(run / name.split("/", 1)[1] for name in PAPER.values())
    e30_searches = tuple(run / c.output.name for c in conditions() if (c.size, c.pattern) != (4, 2))
    yield ctx.step("e30-ablation-search", (), ctx.py("genotype_ablation", "run", "--go-ea", ea, "--workers", w),
                   inputs=tuple(p / "summary.json" for p in baseline_dirs),
                   outputs=tuple(p / "summary.json" for p in e30_searches))
    yield python_step("e30-ablation-analysis", ("E30",), "genotype_ablation", run / "e30_genotype_ablation",
                      "compare", "--go-scorer", scorer, "--workers", w,
                      files=("summary.json", "per_run.csv", "quality.png"),
                      inputs=tuple(p / "summary.json" for p in (*baseline_dirs, *e30_searches)))
    yield python_step("e39-maze-reevaluation", ("E39",), "maze_reevaluation", run / "e39_maze_reevaluation",
                      "--workers", w, files=("summary.json", "per_seed.csv"))
    e45 = run / "e45_maze_qualification"
    yield python_step("e45-maze-qualification", ("E45",), "maze_qualification", e45,
                      "--workers", w, files=("summary.json", "per_seed.csv", "search_paper.json", "search_strict.json",
                                               "search_shaped.json"))

    # Time comparisons are serial and run without other suite jobs competing for the CPU.
    replay = run / "e20_e22_replay"
    cost_sources = [replay / folder / "per_level.csv" for folder in ("e21_maze_repair_paths", "e20_zelda_unlimited")]
    cost_sources += [run / name.split("/", 1)[1] / "scores.csv" for name in MAZE_ENUMERATIONS.values()]
    cost_sources += [run / name.split("/", 1)[1] / "summary.json"
                     for name in (*MAZE_SOURCES.values(), *ZELDA_SOURCES.values(), MAZE_DIRECT, ZELDA_DIRECT)]
    cost_sources += [run / f"go_e23_{domain}_symmetry8_repeats{k}/summary.json"
                     for domain in ("maze", "zelda") for k in (2, 5, 10)]
    cost_sources += [run / (PAPER[s.domain, s.representation].split("/", 1)[1]
                            if s.command == "ea" and s.population == 10 else s.generated_folder.name) / "summary.json"
                     for s in searches() if s.budget == 1000]
    e26 = run / "e26_cost_amortization"
    yield ctx.step("e26-cost", ("E26",), ctx.py("cost", "--go", ctx.exe("cost"), "--go-scorer", scorer,
                   "--output", e26, "--replay", replay, "--workers", w), inputs=tuple(dict.fromkeys(cost_sources)),
                   outputs=tuple(e26 / "result" / name for name in ("summary.json", "summary.csv", "per_exemplar.csv",
                                                                     "amortization.png", "timings.jsonl")),
                   owned=(e26 / "result",))
    yield python_step("e38-placement-increment", ("E38",), "placement_increment", run / "e38_zelda_placement_increment",
                      "--go-ea", ea, "--go-panel", ctx.exe("placementpanel"),
                      files=("summary.json", "per_group.csv", "attempts.csv", "manifest.json"))
    e46 = run / "e46_zelda_placement_racing"
    yield ctx.step("e46-placement-racing", ("E46",), ctx.py("placement_racing", "--go-search", ctx.exe("e46search"),
                   "--go-panel", ctx.exe("placementpanel"), "--output", e46),
                   outputs=tuple(e46 / name for name in ("summary.json", "per_group.csv", "attempts.csv", "manifest.json",
                                                        "panel.json")))
    primary = (e45 / "per_seed.csv", e46 / "per_group.csv")
    yield python_step("e45-e46-confirmation", (), "study_inference", run / "e45_e46_confirmation",
                      "confirmation", "--maze", primary[0], "--zelda", primary[1], inputs=primary,
                      files=("summary.json", "comparisons.csv"))
