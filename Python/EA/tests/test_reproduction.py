import subprocess
import sys
from pathlib import Path

import pytest

from Python.EA import reproduce_all
from Python.EA.common import ROOT, atomic_json, read_json, write_csv
from Python.EA.final_quality import Panel
from Python.EA.go_final_quality import prefetch_go
from Python.EA.reproduction_checks import audit, compare_rows
from Python.EA.run_algorithms import ensure_shard


def test_go_scorer_rejects_sparse_seeds():
    with pytest.raises(ValueError, match="consecutive"):
        prefetch_go(Panel([30, 32]), [("maze-path32", [[0, 1]], {})], "scorer", 1)


def test_archive_comparison_ignores_timing_but_checks_stable_ids_and_counts():
    old = [{"unique_per_second": "20", "seed": "4", "genotype": "0011", "qualified": "6"}]
    new = [old[0] | {"unique_per_second": "18"}]
    assert compare_rows(new, old) is None
    new[0]["genotype"] = "11"
    assert "genotype" in compare_rows(new, old)
    new[0] = old[0] | {"qualified": "7"}
    assert "qualified" in compare_rows(new, old)


def test_archive_comparison_can_match_observations_after_reordering():
    old = [{"domain": "maze", "seed": "1"}, {"domain": "zelda", "seed": "1"}]
    assert compare_rows(list(reversed(old)), old, ("domain", "seed")) is None


def test_archive_comparison_reports_extra_rows():
    expected = [{"seed": "1"}]
    actual = [*expected, {"seed": "2"}]
    assert compare_rows(actual, expected, ("seed",)) == "2 rows, expected 1"


def test_all_experiments_have_ordered_fresh_inputs():
    ctx = reproduce_all.Recipe(runs="runs/other_batch")
    tasks = reproduce_all.plan(ctx)
    assert {experiment for task in tasks for experiment in task.experiments} == {
        f"E{number:02d}" for number in range(1, 48)
    }
    produced = set()
    for task in tasks:
        assert all(path.is_relative_to(ctx.runs) for path in (*task.inputs, *task.outputs, *task.owned)), task.key
        for source in task.inputs:
            assert any(source.is_relative_to(path) or path.is_relative_to(source) for path in produced), (task.key, source)
        produced.update(task.outputs)


def test_common_build_outputs_are_used_by_an_experiment():
    recipe = reproduce_all.Recipe()
    tasks = reproduce_all.plan(recipe)
    experiment_args = {arg for task in tasks if not task.key.startswith("build-") for arg in task.command}
    for task in tasks:
        if task.key.startswith("build-"):
            assert all(str(recipe.root / path) in experiment_args for path in task.outputs), task.key


def test_e15_command_reads_the_repeat_searches_declared_by_the_batch():
    tasks = reproduce_all.plan(reproduce_all.Recipe())
    task = next(t for t in tasks if t.key == "e15_compare_repeats")
    prefixes = [task.command[task.command.index(f"--{domain}-prefix") + 1] for domain in ("maze", "zelda")]
    assert set(task.inputs) == {Path(f"{prefix}{k}/summary.json") for prefix in prefixes for k in (1, 2, 5, 10)}


def test_search_shard_recovers_partial_records_without_moving_the_directory(tmp_path):
    path = tmp_path / "shard"
    partial = path / "ea/seed_0"
    partial.mkdir(parents=True)
    (partial / "run.json").write_text("partial")
    calls = []

    def run(output):
        calls.append(output)
        record = output / "ea/seed_0"
        record.mkdir(parents=True)
        (record / "run.json").write_text('{}')
        (output / "summary.json").write_text('{}')

    assert ensure_shard(path, ("ea",), run) == path
    assert (partial / "run.json").read_text() == '{}'
    assert (path / "summary.json").is_file()
    ensure_shard(path, ("ea",), run)
    assert len(calls) == 1


def test_atomic_json_retries_a_windows_sharing_conflict(tmp_path, monkeypatch):
    path = tmp_path / "ledger.json"
    original = Path.replace
    attempts = []

    def replace(self, destination):
        attempts.append(destination)
        if len(attempts) == 1:
            error = PermissionError("sharing conflict")
            error.winerror = 32
            raise error
        return original(self, destination)

    monkeypatch.setattr(Path, "replace", replace)
    monkeypatch.setattr("Python.EA.common.sleep", lambda _: None)
    atomic_json(path, {"status": "complete"})
    assert read_json(path) == {"status": "complete"}
    assert attempts == [path, path]


def test_batch_resumes_after_isolating_partial_output(tmp_path, monkeypatch):
    root = tmp_path.resolve()
    ctx = reproduce_all.Recipe(root)
    monkeypatch.setattr(reproduce_all, "git_state", lambda: {})
    standalone = root / "runs/paper_e17/summary.json"
    standalone.parent.mkdir(parents=True)
    standalone.write_text("original", encoding="utf-8")
    run_root = root / ctx.runs
    a_dir, b_dir = ctx.runs / "a", ctx.runs / "b"
    a = ctx.step("a", ("E01",), ("one",), outputs=(a_dir / "result",), owned=(a_dir,))
    b = ctx.step("b", ("E02",), ("two",), inputs=a.outputs, outputs=(b_dir / "result",), owned=(b_dir,))
    seen = []

    def run(cmd, **kwargs):
        seen.append(cmd[0])
        assert kwargs["env"]["EWFC_RUNS_DIR"] == str(run_root)
        destination = run_root / ("a" if cmd[0] == "one" else "b")
        destination.mkdir()
        if seen == ["one", "two"]:
            (destination / "partial").touch()
            raise subprocess.CalledProcessError(1, cmd)
        (destination / "result").touch()

    monkeypatch.setattr(reproduce_all.subprocess, "run", run)
    with pytest.raises(subprocess.CalledProcessError):
        reproduce_all.execute(ctx, [a, b])
    state = reproduce_all.execute(ctx, [a, b], resume=True)
    assert seen == ["one", "two", "two"]
    assert state["experiments"] == ["E01", "E02"]
    assert list((run_root / "_failed").glob("b/*/b/partial"))
    with pytest.raises(ValueError, match="already exists"):
        reproduce_all.execute(ctx, [a, b])
    assert standalone.read_text(encoding="utf-8") == "original"
    assert seen == ["one", "two", "two"]


def test_batch_child_uses_an_explicit_output_directory(tmp_path, monkeypatch):
    ctx = reproduce_all.Recipe(tmp_path, "runs/another_batch")
    output = ctx.runs / "resolved.txt"
    script = (f"import sys; sys.path.insert(0, {str(ROOT)!r}); "
              "from Python.EA.common import RUNS; "
              "(RUNS / 'resolved.txt').write_text(str(RUNS), encoding='utf-8')")
    task = ctx.step("probe", ("E01",), (sys.executable, "-c", script), outputs=(output,))
    monkeypatch.setattr(reproduce_all, "git_state", lambda: {})
    reproduce_all.execute(ctx, [task])
    assert (ctx.root / output).read_text(encoding="utf-8") == str(ctx.root / ctx.runs)


def test_batch_audit_reads_scoped_outputs(tmp_path):
    ctx = reproduce_all.Recipe(tmp_path, "runs/custom")
    archive = ctx.root / "Python/EA/experiments"
    paper = ctx.runs / "paper_e17/per_seed.csv"
    csv_path = ctx.runs / "e23_final_quality/e23_maze_seeds_0_29/per_seed.csv"
    row = {"symmetry": "8", "input_periodic": "True", "seed": "1"}
    for path in (archive / "e34_input_periodic/per_seed.csv", archive / "e23_maze_seeds_0_29/per_seed.csv",
                 ctx.root / paper, ctx.root / csv_path):
        path.parent.mkdir(parents=True)
        write_csv(path, [row])
    tasks = [ctx.step("simulated", ("E17", "E23"), (), outputs=(paper, csv_path))]
    report = audit(ctx.root, tasks, ctx.runs)
    assert report["matched"] == [paper.as_posix(), csv_path.as_posix()]
    assert report["differences"] == {}
