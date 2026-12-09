import json
import os
import subprocess
import sys
from pathlib import Path

import numpy as np
from PIL import Image

from Python.WFC.__main__ import load_sample

ROOT = Path(__file__).resolve().parents[3]


def run_cli(*args):
    # Pin both ends to UTF-8 so localized OS messages (e.g. Chinese Windows errors) decode on any locale.
    return subprocess.run([sys.executable, "-m", "Python.WFC", *map(str, args)], cwd=ROOT,
                          capture_output=True, encoding="utf-8", env=os.environ | {"PYTHONIOENCODING": "utf-8"})


def test_cli_batch_and_failure_artifacts(tmp_path):
    success = tmp_path / "success"
    process = run_cli("--seed-range", 0, 2, "--output", success)
    assert process.returncode == 0, process.stderr
    summary = json.loads((success / "summary.json").read_text())
    assert summary["runs"] == 2
    assert (success / "seed_0/output.npy").exists()
    assert (success / "seed_0/output.png").exists()
    failure = tmp_path / "failure"
    process = run_cli("--max-steps", 0, "--output", failure)
    assert process.returncode == 0, process.stderr
    assert json.loads((failure / "seed_0/result.json").read_text())["status"] == "step_limit"
    assert not (failure / "seed_0/output.npy").exists()
    assert not (failure / "seed_0/output.png").exists()
    assert run_cli("--output", failure).returncode != 0


def test_png_color_mapping_is_lossless(tmp_path):
    rgb = np.array([[[1, 2, 3], [4, 5, 6]], [[4, 5, 6], [1, 2, 3]]], dtype=np.uint8)
    path = tmp_path / "sample.png"
    Image.fromarray(rgb).save(path)
    grid, palette = load_sample(path)
    restored = np.array([palette[int(v)] for v in grid.flat]).reshape(rgb.shape)
    np.testing.assert_array_equal(restored, rgb)
