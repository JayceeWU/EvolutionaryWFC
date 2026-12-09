"""Populate a final-quality Panel from the Go batch scorer (Go/cmd/finalquality)."""
import json
from pathlib import Path
import subprocess

import numpy as np


def prefetch_go(panel, items, executable, workers, *, repair_cap=None):
    """Score every (domain, genotype, wfc) item not yet cached; the panel's seeds must form a range."""
    todo = {}
    for domain, genotype, wfc in items:
        key = panel.key(domain, genotype, wfc)
        cached = panel.cache.get(key)
        needs_repair = repair_cap is not None and domain.startswith("zelda-")
        if cached is None or (needs_repair and cached.get("repair", {}).get("cap") != repair_cap):
            todo.setdefault(key, {"domain": domain, "genotype": np.asarray(genotype).tolist(), "wfc": wfc})
    if not todo:
        return
    if not panel.seeds or panel.seeds != list(range(panel.seeds[0], panel.seeds[-1] + 1)):
        raise ValueError("Go batch scoring requires a non-empty, consecutive seed range")
    command = [str(Path(executable).resolve()), "-workers", str(workers),
               "-seed-range", f"{panel.seeds[0]}:{panel.seeds[-1]+1}"]
    if repair_cap is not None:
        command += ["-zelda-repair-cap", str(repair_cap)]
    payload = "".join(json.dumps(item) + "\n" for item in todo.values())
    proc = subprocess.run(command, input=payload, capture_output=True, text=True, check=True)
    panel.cache.update(zip(todo, map(json.loads, proc.stdout.splitlines()), strict=True))
