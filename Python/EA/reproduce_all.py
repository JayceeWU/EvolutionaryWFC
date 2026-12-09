"""Run E01–E47 from fresh outputs using the individual experiment commands."""

import argparse
from dataclasses import dataclass
from datetime import datetime, timezone
import os
from pathlib import Path
import shlex
import shutil
import subprocess
import sys

from .common import ROOT, atomic_json, git_state, read_json


TOOLS = ("ea", "finalquality", "enumerate", "adaptive", "globalcheck", "maze-panel",
         "cost", "placementpanel", "e46search", "wfc")
DEFAULT_OUTPUT = Path("runs/full_study")


@dataclass(frozen=True)
class Task:
    key: str
    experiments: tuple
    command: tuple
    outputs: tuple
    inputs: tuple
    owned: tuple
    cwd: Path

    def description(self):
        return {"experiments": self.experiments, "command": self.command, "cwd": str(self.cwd),
                "inputs": tuple(map(str, self.inputs)), "outputs": tuple(map(str, self.outputs))}


class Recipe:
    workers = min(os.cpu_count() or 1, 10)

    def __init__(self, root=ROOT, runs=DEFAULT_OUTPUT):
        self.root = Path(root).resolve()
        self.runs = (self.root / runs).resolve().relative_to(self.root)

    def py(self, name, *args):
        module = name if name.startswith("Python.") else ".".join(filter(None, ("Python.EA", name)))
        return (sys.executable, "-m", module, *args)

    def exe(self, name):
        return self.root / self.runs / "_tools" / (name + (".exe" if os.name == "nt" else ""))

    def go(self, name, *args):
        return (self.exe(name), *args)

    def step(self, key, experiments, cmd, *, outputs=(), inputs=(), owned=(), cwd=None):
        return Task(key, tuple(experiments), tuple(map(str, cmd)), tuple(map(Path, outputs)),
                    tuple(map(Path, inputs)), tuple(map(Path, owned)), Path(cwd or "."))

    def builds(self):
        for tool in TOOLS:
            executable = self.exe(tool)
            path = executable.relative_to(self.root)
            yield self.step(f"build-{tool}", (), ("go", "build", "-o", executable, f"./cmd/{tool}"),
                            outputs=(path,), owned=(path,), cwd="Go")


def plan(ctx):
    from .reproduction_early import tasks as early
    from .reproduction_late import tasks as late
    return [*ctx.builds(), *early(ctx), *late(ctx)]


def utc_now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def isolate_partial(root, runs, task, stamp):
    for path in task.owned:
        source = root / path
        if source.exists():
            destination = root / runs / "_failed" / task.key / stamp / path.relative_to(runs)
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.move(source, destination)


def execute(ctx, tasks, *, resume=False):
    root = ctx.root
    run_root = root / ctx.runs
    ledger_path = run_root / "reproduction.json"
    if resume:
        if not ledger_path.is_file():
            raise ValueError(f"no batch to resume at {ctx.runs}; choose the previous output with --output")
        ledger = read_json(ledger_path)
    else:
        # Reserve the batch directory without touching any sibling results.
        try:
            run_root.mkdir(parents=True)
        except FileExistsError as error:
            raise ValueError(f"{ctx.runs} already exists; use --resume or choose a new --output directory") from error
        ledger = {"started": utc_now(), "git": git_state(), "steps": {}}
        atomic_json(ledger_path, ledger)
    logs = run_root / "_logs"
    logs.mkdir(exist_ok=True)
    (run_root / "_tools").mkdir(exist_ok=True)
    env = os.environ | {"EWFC_RUNS_DIR": str(run_root)}
    for index, task in enumerate(tasks, 1):
        previous = ledger["steps"].get(task.key)
        if previous and previous["status"] == "complete":
            continue
        if previous:
            isolate_partial(root, ctx.runs, task, datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%f"))
        log = logs / f"{task.key}.log"
        state = task.description() | {"status": "running", "started": utc_now(), "log": str(log.relative_to(root))}
        ledger["steps"][task.key] = state
        atomic_json(ledger_path, ledger)
        print(f"[{index}/{len(tasks)}] {task.key}", flush=True)
        try:
            with log.open("a", encoding="utf-8") as stream:
                print(shlex.join(task.command), file=stream, flush=True)
                subprocess.run(task.command, cwd=root / task.cwd, env=env, stdout=stream,
                               stderr=subprocess.STDOUT, check=True)
        except BaseException as error:
            state.update(status="failed", finished=utc_now(), error=str(error))
            atomic_json(ledger_path, ledger)
            print(f"{task.key} stopped. See {log.relative_to(root)}", file=sys.stderr)
            raise
        state.update(status="complete", finished=utc_now())
        atomic_json(ledger_path, ledger)
    ledger["finished"] = utc_now()
    ledger["experiments"] = sorted({e for task in tasks for e in task.experiments})
    atomic_json(ledger_path, ledger)
    return ledger


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT,
                        help=f"batch directory inside the checkout (default: {DEFAULT_OUTPUT.as_posix()})")
    parser.add_argument("--resume", action="store_true", help="resume this source copy's interrupted batch")
    args = parser.parse_args(argv)
    try:
        ctx = Recipe(runs=args.output)
    except ValueError:
        parser.error("--output must be inside the checkout")
    tasks = plan(ctx)
    try:
        execute(ctx, tasks, resume=args.resume)
    except ValueError as error:
        parser.error(str(error))
    from .reproduction_checks import audit
    report = audit(ctx.root, tasks, ctx.runs)
    check_path = ctx.runs / "reproduction_audit.json"
    atomic_json(ctx.root / check_path, report)
    print(f"Archive comparison: {len(report['matched'])} matched, {len(report['differences'])} differences; {check_path}")


if __name__ == "__main__":
    main()
