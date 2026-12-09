"""E12: compare fixed-budget WFC-input and direct-map searches on frozen final evaluations.

Run from EWFC with python -m Python.EA.compare_representations --go-root runs/e12_go_timing
--output runs/e12_representation_comparison (see E10-E12 in doc/EXPERIMENTS.md).
All source directories can be overridden with the corresponding CLI option.
"""
import argparse
import json
import platform
import shlex
import sys
from datetime import datetime, timezone
from pathlib import Path
from time import perf_counter

import numpy as np
from PIL import Image, ImageDraw, ImageFont

from Python.WFC import Config
from Python.evaluation import evaluate_maze, evaluate_zelda
from .direct import direct_maze_domain, direct_zelda_domain
from .domains import maze_domain, zelda_domain
from .plot import COLORS, LABELS, plot_curves
from .common import archive_files, git_state, read_csv, read_json, ROOT, RUNS, stats, write_csv, write_json

METHODS = ("wfc_ea", "wfc_random", "direct_ea", "direct_random")
SEEDS = list(range(30))


def source_info(folder):
    summary = read_json(folder / "summary.json")
    return {"directory": str(Path(folder).resolve().relative_to(ROOT)),
            **{key: summary[key] for key in ("command", "git", "environment") if key in summary}}


def load_enumeration(folder):
    """{id: per-seed scores and failed seeds} and the optimum mean of a Go Maze enumeration."""
    table = {int(r["id"]): {"scores": np.array([float(r[f"seed_{s}"]) for s in SEEDS]),
                            "failed": [int(s) for s in r["failed_seeds"].split()]}
             for r in read_csv(folder / "scores.csv")}
    return table, read_json(folder / "summary.json")["best"]["mean"], source_info(folder)


def final_evaluation(run, domain, representation, table=None):
    """Reevaluate the already selected elite; never select a replacement after this step."""
    started = perf_counter()
    g = np.asarray(run["best"]["genotype"])
    grid = None
    if representation == "direct":
        evaluator = direct_maze_domain() if domain == "maze" else direct_zelda_domain()
        e = evaluator.evaluate(g, 0, Config())
        scores, failures, grid, calls, mode = [e.fitness], [], e.grid, 1, "direct_score"
    elif domain == "maze":
        key = int("".join(str(int(v)) for v in g.flat), 2)
        row = table[key]
        scores, failures, calls, mode = row["scores"].tolist(), row["failed"], 0, "enumeration_lookup"
    else:
        scores, failures = [], []
        for seed in SEEDS:
            e = evaluate_zelda(g, seed=seed, config=Config(**run["config"]["wfc"]))
            scores.append(e.fitness)
            if e.status != "success":
                failures.append(seed)
            if seed == 0:
                grid = e.wfc.grid
        calls, mode = 30, "python_wfc"
    return {"scores": scores, "mean": float(np.mean(scores)), "std": float(np.std(scores)),
            "success_rate": (len(scores)-len(failures))/len(scores), "failed_seeds": failures,
            "elapsed_seconds": perf_counter()-started, "actual_scoring_calls": calls, "mode": mode,
            "grid": grid}


def plot_final(path, groups):
    width, height = 650, 480
    canvas = Image.new("RGB", (width*len(groups),height), "white")
    draw = ImageDraw.Draw(canvas)
    font, title = ImageFont.load_default(16), ImageFont.load_default(21)
    for panel, (condition, data) in enumerate(groups.items()):
        x0, x1, y0, y1 = panel*width+65, (panel+1)*width-20, 65, 390
        sy = lambda v: y1-(y1-y0)*v
        draw.text(((x0+x1)/2,25), condition, font=title, fill="black", anchor="mm")
        for tick in np.linspace(0,1,6):
            y = sy(tick)
            draw.line((x0,y,x1,y), fill=(225,225,225))
            draw.text((x0-10,y),f"{tick:.1f}",font=font,fill="black",anchor="rm")
        if data["wfc_optimum"] is not None:
            y=sy(data["wfc_optimum"])
            draw.line((x0,y,x1,y),fill=(100,100,100),width=2)
            draw.text((x0+4,y-4),f"WFC-input optimum {data['wfc_optimum']:.4f}",font=font,fill=(70,70,70),anchor="lb")
        for i, method in enumerate(METHODS):
            values = [r["final_mean"] for r in data["rows"] if r["method"] == method]
            s = stats(values)
            x = x0+(x1-x0)*(i+.5)/4
            color=COLORS[method]
            draw.line((x,sy(s["min"]),x,sy(s["max"])), fill=color,width=2)
            draw.rectangle((x-27,sy(s["q75"]),x+27,sy(s["q25"])),outline=color,width=3)
            draw.line((x-27,sy(s["median"]),x+27,sy(s["median"])),fill=color,width=3)
            for k,v in enumerate(values):
                offset=((k*7)%17-8)*2
                draw.ellipse((x+offset-2,sy(v)-2,x+offset+2,sy(v)+2),fill=color)
            draw.text((x,y1+20),LABELS[method],font=font,fill="black",anchor="mt")
        draw.rectangle((x0,y0,x1,y1),outline="black")
    draw.text((canvas.width/2,450),"Final quality: 30 search seeds; boxes show 25-75%, line is median",
              font=font,fill="black",anchor="mm")
    canvas.save(path)


def representative_maps(path, groups, records, evaluated):
    canvas = Image.new("RGB", (4*320,len(groups)*340), "white")
    draw = ImageDraw.Draw(canvas)
    font = ImageFont.load_default(16)
    for y,(condition,data) in enumerate(groups.items()):
        renderer = maze_domain().render if condition.startswith("Maze") else zelda_domain().render
        for x,method in enumerate(METHODS):
            rows=[r for r in data["rows"] if r["method"] == method]
            median=float(np.median([r["final_mean"] for r in rows]))
            chosen=min(rows,key=lambda r:(abs(r["final_mean"]-median),r["search_seed"]))
            key=(condition,method,chosen["search_seed"])
            run=records[key]
            grid=evaluated[key]["grid"]
            if grid is None and condition.startswith("Maze") and method.startswith("wfc_"):
                grid=evaluate_maze(np.asarray(run["best"]["genotype"]),seed=0,
                                   config=Config(**run["config"]["wfc"])).wfc.grid
            draw.text((x*320+160,y*340+8),f"{condition} / {LABELS[method]}",font=font,fill="black",anchor="mt")
            draw.text((x*320+160,y*340+30),f"search seed {chosen['search_seed']}; final {chosen['final_mean']:.4f}",
                      font=font,fill="black",anchor="mt")
            if grid is not None:
                tile=renderer(grid).convert("RGB").resize((256,256),Image.Resampling.NEAREST)
                canvas.paste(tile,(x*320+32,y*340+64))
            else:
                draw.text((x*320+160,y*340+180),"generation seed 0 failed",font=font,fill="black",anchor="mm")
    canvas.save(path)


def compare_representations(sources, go_root, output, *, record_dir=None,
                            name="e12_representation_comparison", command="Python API"):
    output = Path(output)
    go_root = Path(go_root)
    output.mkdir(parents=True)
    start = datetime.now(timezone.utc).isoformat()
    specs = {"e02_maze_path32": "wfc_maze", "e03_maze_path32_nonperiodic_input": "wfc_maze_nonperiodic",
             "e04_zelda": "wfc_zelda", "e10_direct_maze": "direct_maze", "e11_direct_zelda": "direct_zelda"}
    summaries, timings, provenance = {}, {}, {}
    for go_name,key in specs.items():
        summaries[key] = read_json(sources[key]/"summary.json")
        timings[key] = read_json(go_root/go_name/"summary.json")
        provenance[key] = {"python":source_info(sources[key]),"go":source_info(go_root/go_name)}
    groups, all_rows, costs, selected, cache, evaluated = {}, [], [], {}, {}, {}
    for condition,wfc_key,direct_key,enum_key in [
        ("Maze periodic","wfc_maze","direct_maze","enumeration_maze"),
        ("Maze nonperiodic","wfc_maze_nonperiodic","direct_maze","enumeration_maze_nonperiodic"),
        ("Zelda","wfc_zelda","direct_zelda",None),
    ]:
        table, optimum = None, None
        if enum_key:
            table,optimum,provenance[enum_key] = load_enumeration(sources[enum_key])
        group = {"wfc_optimum": optimum, "rows":[], "methods":{}}
        for method in METHODS:
            direct = method.startswith("direct_")
            key=direct_key if direct else wfc_key
            algorithm=method.split("_",1)[1]
            folder=sources[key]
            for seed in SEEDS:
                run=read_json(folder/algorithm/f"seed_{seed}"/"run.json")
                cache_key=(key,algorithm,seed)
                if cache_key not in cache:
                    cache[cache_key]=final_evaluation(run,"zelda" if condition=="Zelda" else "maze",
                                                    "direct" if direct else "wfc",table)
                final=cache[cache_key]
                result={"condition":condition,"method":method,"search_seed":seed,
                        "search_best":run["best"]["fitness"],"final_mean":final["mean"],"final_std":final["std"],
                        "final_success_rate":final["success_rate"],"final_mode":final["mode"],
                        "final_actual_scoring_calls":final["actual_scoring_calls"],
                        "final_python_seconds":final["elapsed_seconds"],
                        "gap_to_wfc_optimum":None if direct or optimum is None else optimum-final["mean"]}
                group["rows"].append(result)
                selected[(condition,method,seed)]=run
                evaluated[(condition,method,seed)]=final
            rows=[r for r in group["rows"] if r["method"]==method]
            group["methods"][method]={"search_best":stats([r["search_best"] for r in rows]),
                                       "final_quality":stats([r["final_mean"] for r in rows]),
                                       "within_seed_std_median":float(np.median([r["final_std"] for r in rows])),
                                       "generation_success_rate_mean":float(np.mean([r["final_success_rate"] for r in rows]))}
            go_method=timings[key]["methods"][algorithm]
            costs.append({"condition":condition,"method":method,"search_runs":30,"scores_per_run":1000,
                          "search_implementation":"Go","search_seconds_mean":go_method["mean_elapsed_seconds"],
                          "final_implementation":"Python","final_mode":rows[0]["final_mode"],
                          "final_seconds_mean":float(np.mean([r["final_python_seconds"] for r in rows])),
                          "final_actual_scoring_calls_per_run":rows[0]["final_actual_scoring_calls"]})
        groups[condition]=group
        all_rows.extend(group["rows"])
    panels=[]
    for condition,wfc_key,direct_key in [("Maze periodic","wfc_maze","direct_maze"),
                                       ("Maze nonperiodic","wfc_maze_nonperiodic","direct_maze"),
                                       ("Zelda","wfc_zelda","direct_zelda")]:
        series={}
        for method in METHODS:
            c=summaries[direct_key if method.startswith("direct_") else wfc_key]["methods"][method.split("_",1)[1]]["curves"]
            series[method]=(c["best_so_far_mean"],(c["best_so_far_q25"],c["best_so_far_q75"]))
        panels.append((condition+": search best-so-far",series))
    plot_curves(output/"search_curves.png",panels,100,shared_legend=True)
    plot_final(output/"final_quality.png",groups)
    representative_maps(output/"representative_levels.png",groups,selected,evaluated)
    write_csv(output/"per_seed.csv",all_rows)
    write_csv(output/"costs.csv",costs)
    final_scores=[{"source":key[0],"method":key[1],"search_seed":key[2],
                   **{k:v for k,v in value.items() if k!="grid"}} for key,value in cache.items()]
    write_json(output/"final_evaluations.json",final_scores)
    summary={"name":name,"command":command,"note":"Frozen 1000-evaluation representation comparison; no post-evaluation reselection",
             "started":start,"finished":datetime.now(timezone.utc).isoformat(),"git":git_state(),
             "domain":"maze+zelda","search_seeds":SEEDS,"generation_seeds":SEEDS,"budget":1000,
             "output":str(output.resolve().relative_to(ROOT)),"sources":provenance,
             "groups":{k:{key:v for key,v in value.items() if key!="rows"} for k,value in groups.items()},
             "environment":{"python":platform.python_version(),"platform":platform.platform()},
             "policy":{"selection":"original search elite; never reselected by final quality",
                       "timing":"fresh single-build Go searches; Python post-evaluation listed separately, never added for a speedup claim",
                       "cache":"Maze uses enumeration lookup; direct Maze runs reused across the two WFC conditions",
                       "representatives":"closest final mean to median, tie by search seed; WFC image uses generation seed 0",
                       "visualization_only_generations":4,
                       "scope":"fixed generation seeds 0-29; no held-out generalization claim; direct mutations remain 1-5 cells"}}
    write_json(output/"summary.json",summary)
    archive_files(output, record_dir, name, "summary.json", "per_seed.csv", "costs.csv", "search_curves.png", "final_quality.png", "representative_levels.png")
    return summary


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    defaults={"wfc_maze":"e02_maze_path32",
              "wfc_maze_nonperiodic":"e03_maze_path32_nonperiodic_input",
              "wfc_zelda":"e04_zelda","direct_maze":"e10_direct_maze","direct_zelda":"e11_direct_zelda",
              "enumeration_maze":"maze_enumeration_path32_seeds_0_29",
              "enumeration_maze_nonperiodic":"maze_enumeration_path32_nonperiodic_seeds_0_29"}
    for key,value in defaults.items():
        parser.add_argument("--"+key.replace("_","-"),type=Path,default=RUNS/value)
    parser.add_argument("--go-root",type=Path,required=True)
    parser.add_argument("--output",type=Path,required=True)
    parser.add_argument("--record-dir",type=Path)
    parser.add_argument("--name",default="e12_representation_comparison")
    args=parser.parse_args(argv)
    summary=compare_representations({key:getattr(args,key) for key in defaults},args.go_root,args.output,
                                    record_dir=args.record_dir,name=args.name,
                                    command=shlex.join(["python","-m","Python.EA.compare_representations",
                                                        *(sys.argv[1:] if argv is None else argv)]))
    print(json.dumps({condition:{m:s["final_quality"]["median"] for m,s in group["methods"].items()}
                      for condition,group in summary["groups"].items()},indent=2))


if __name__ == "__main__":
    main()
