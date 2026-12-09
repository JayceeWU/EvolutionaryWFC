"""Representative maps for the canonical EWFC paper comparison."""
from decimal import Decimal
from statistics import median

import numpy as np
from PIL import Image, ImageDraw, ImageFont

from Python.WFC import Config
from Python.globalfix import check as check_zelda
from .domains import maze_domain, zelda_domain
from .final_quality import METHODS, load_source


WFC = Config(pattern_size=2, input_periodic=True, output_periodic=False, symmetry=8)
GENERATION_SEED = 30
DOMAINS = (("maze", maze_domain(32)), ("zelda", zelda_domain()))


def choose_representative(rows):
    """Return the seed and held-out mean closest to the group median."""
    scores = [(Decimal(str(row["final_quality"])), row["search_seed"]) for row in rows]
    center = median(score for score, _ in scores)
    score, seed = min(scores, key=lambda pair: (abs(pair[0] - center), pair[1]))
    return seed, float(score)


def render_representatives(output, selected):
    """Draw four canonical panels and return their scores and provenance."""
    cell_width, cell_height, map_size = 394, 334, 256
    image = Image.new("RGB", (2 * cell_width, 2 * cell_height), "white")
    draw = ImageDraw.Draw(image)
    title, detail = ImageFont.load_default(22), ImageFont.load_default(16)
    panels = []
    for y, (name, domain) in enumerate(DOMAINS):
        for x, method in enumerate(METHODS):
            seed, heldout_mean, genotype = selected[name, method]
            result = domain.evaluate(np.asarray(genotype), GENERATION_SEED, WFC)
            grid = result.wfc.grid
            info = {"domain": name, "method": method, "search_seed": seed, "generation_seed": GENERATION_SEED,
                    "genotype": np.asarray(genotype).tolist(), "heldout_mean": heldout_mean,
                    "map_fitness": result.fitness, "status": result.status, "wfc": result.wfc.metadata()["config"],
                    "renderer": "PCG Benchmark"}
            if name == "zelda":
                info["enemy_icon"] = "Tiles 5–7 are rendered with the same bat sprite."

            center_x = x * cell_width + cell_width // 2
            top = 12 + y * cell_height
            label = "EA" if method == "ea" else "Random search"
            draw.text((center_x, top), f"{name.title()} / {label}", fill="black", font=title, anchor="mt")
            if grid is None:
                draw.text((center_x, top + 162), f"WFC {result.status}", fill="black", font=detail, anchor="mm")
                description = "No generated map"
            else:
                tile = domain.render(grid).convert("RGB").resize((map_size, map_size), Image.Resampling.NEAREST)
                image.paste(tile, (center_x - map_size // 2, top + 34))
                info["output_shape"] = list(grid.shape)
                if name == "maze":
                    info.update(regions=result.regions, path=result.path)
                    unit = "region" if result.regions == 1 else "regions"
                    description = f"{result.regions} {unit} · path {result.path}"
                else:
                    counts = check_zelda(grid)
                    info.update({key: counts[key] for key in ("players", "keys", "doors", "enemies", "solvable")})
                    description = (f"{'Solvable' if counts['solvable'] else 'Unsolvable'}: {counts['players']} players, "
                                   f"{counts['keys']} keys, {counts['doors']} doors")
            draw.text((center_x, top + 302), description, fill="black", font=detail, anchor="mt")
            panels.append(info)
    image.save(output)
    return panels


def write_representatives(output, runs_by_domain, heldout_rows):
    """Select representative maps from frozen run outputs and held-out scores."""
    selected = {}
    for name, domain in DOMAINS:
        _, runs = load_source(runs_by_domain[name])
        for method, method_runs in runs.items():
            rows = [row for row in heldout_rows if row["domain"] == name and row["method"] == method]
            seed, mean = choose_representative(rows)
            run = next(run for run in method_runs if run["seed"] == seed)
            selected[name, method] = (seed, mean, run["best"]["genotype"])
    return render_representatives(output, selected)
