"""Paths and small helpers shared by the search CLI and the experiment drivers."""
import csv
import json
import os
from pathlib import Path
import subprocess
from time import sleep

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
RUNS = ROOT / os.environ.get("EWFC_RUNS_DIR", "runs")
RECORDS = Path(__file__).resolve().parent / "experiments"


def in_runs(path):
    """Resolve a default experiment path under the current batch directory."""
    path = Path(path)
    if path.parts[:1] == ("runs",):
        path = path.relative_to("runs")
    return RUNS / path


def write_json(path, data):
    Path(path).write_text(json.dumps(data, indent=2, allow_nan=False), encoding="utf-8")


def read_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def atomic_json(path, data):
    """Write through a temporary file so an interrupted run never leaves half a JSON file."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    pending = path.with_suffix(".tmp")
    write_json(pending, data)
    for delay in (.025, .1, .25):
        try:
            pending.replace(path)
            return
        except PermissionError as error:
            # Windows readers or scanners can briefly lock the destination against replacement.
            if getattr(error, "winerror", None) not in (5, 32):
                raise
            sleep(delay)
    pending.replace(path)


def write_csv(path, rows):
    """One header for all rows: the union of their keys in first-seen order."""
    with Path(path).open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(dict.fromkeys(k for r in rows for k in r)))
        writer.writeheader()
        writer.writerows(rows)


def read_csv(path):
    with Path(path).open(encoding="utf-8", newline="") as stream:
        return list(csv.DictReader(stream))


def stats(values):
    a = np.asarray(values, dtype=float)
    return {"mean": float(a.mean()), "median": float(np.median(a)), "std": float(a.std()),
            "q25": float(np.quantile(a, .25)), "q75": float(np.quantile(a, .75)),
            "min": float(a.min()), "max": float(a.max())}


def first_hit(values, target):
    """First generation, in the paper's numbering from 1, whose best-so-far reaches target (None if never)."""
    return next((generation for generation, value in enumerate(values, 1) if value >= target), None)


def git_state(root=ROOT, *, exclude=None):
    def git(*args):
        done = subprocess.run(["git", *args], cwd=root, capture_output=True, text=True)
        return done.stdout.strip() if done.returncode == 0 else None
    if exclude is None:
        status = git("status", "--porcelain")
        dirty = bool(status) if status is not None else None
    else:
        # Ignore the batch's generated files, but never hide modifications to tracked files.
        tracked = git("status", "--porcelain", "--untracked-files=no")
        untracked = git("ls-files", "--others", "--exclude-standard", "--", ".",
                        f":(top,exclude,literal){Path(exclude).as_posix()}")
        dirty = bool(tracked or untracked) if tracked is not None and untracked is not None else None
    return {"commit": git("rev-parse", "HEAD"), "branch": git("rev-parse", "--abbrev-ref", "HEAD"),
            "dirty": dirty}


def archive_files(output, record_dir, name, *files):
    """Copy explicitly requested files into a new archive, leaving existing records intact."""
    if record_dir is None:
        return
    output, target = Path(output), Path(record_dir) / name
    target.mkdir(parents=True)
    for filename in files:
        (target / filename).write_bytes((output / filename).read_bytes())


def record(output, record_dir, name, summary, files, command):
    """Write summary.json and optionally archive it with the listed files."""
    output = Path(output)
    summary = {"name": name, "command": command, "git": git_state(), **summary}
    write_json(output / "summary.json", summary)
    archive_files(output, record_dir, name, "summary.json", *files)
    return summary
