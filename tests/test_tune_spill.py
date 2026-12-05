"""tools/tune_spill.py and the calibration fixes needed before the first camera session."""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import cv2
import numpy as np
import yaml

from common.config import load_all_configs
from tools import calibrate_floor, tune_spill

ROOT = Path(__file__).resolve().parents[1]


def test_saving_tuned_values_keeps_the_rest_of_spill_yaml(tmp_path):
    shutil.copytree(ROOT / "config", tmp_path / "config")
    path = tmp_path / "config" / "spill.yaml"
    before = path.read_text(encoding="utf-8")
    tune_spill.save_values(path, {"DIFF_T": 23.0, "PERSIST_S": 2.5}, "tuned in a test")
    after = path.read_text(encoding="utf-8")
    assert yaml.safe_load(after)["DIFF_T"] == 23
    assert yaml.safe_load(after)["PERSIST_S"] == 2.5
    changed = [a for a, b in zip(before.splitlines(), after.splitlines()) if a != b]
    assert len(changed) == 2 and len(before.splitlines()) == len(after.splitlines())
    assert load_all_configs("demo", str(tmp_path / "config")).spill.DIFF_T == 23


def test_headless_run_takes_a_reference_from_a_still_floor(tmp_path, capsys, monkeypatch):
    monkeypatch.setattr(tune_spill, "ROOT", tmp_path)
    image = tmp_path / "floor.png"
    cv2.imwrite(str(image), np.full((720, 1280, 3), 128, dtype=np.uint8))
    shutil.copytree(ROOT / "config", tmp_path / "config")
    spill = tmp_path / "config" / "spill.yaml"
    tune_spill.save_values(spill, {"PERSIST_S": 0.5}, "test")
    spill.write_text(spill.read_text().replace("REF_FRAMES: 30", "REF_FRAMES: 2"))
    code = tune_spill.main(["--headless", "--seconds", "2", "--source", "file", "--path", str(image),
                            "--config-dir", str(tmp_path / "config")])
    assert code == 0
    assert "reference=yes candidates=0" in capsys.readouterr().out
    assert (tmp_path / "logs" / "tune" / "last_overlay.png").is_file()


def test_calibration_clicks_use_the_runtime_frame_size_and_check_markers(tmp_path, monkeypatch):
    shutil.copytree(ROOT / "config", tmp_path / "config")
    image = tmp_path / "floor.png"
    cv2.imwrite(str(image), np.zeros((1080, 1920, 3), dtype=np.uint8))
    sizes = []

    def _clicks(frame, prompts):
        sizes.append(frame.shape[:2])
        corners = [(100.0, 400.0), (540.0, 400.0), (540.0, 100.0), (100.0, 100.0)]
        return corners + [(320.0, 250.0)] * (len(prompts) - 4)

    monkeypatch.setattr(calibrate_floor, "_interactive_click_points", _clicks)
    common = ["--zones", str(tmp_path / "config" / "zones.yaml"), "--io", str(tmp_path / "config" / "io.yaml"),
              "--image", str(image)]
    assert calibrate_floor.main(common + ["--check-mm", "750,750", "--out-dir", str(tmp_path / "a")]) == 0
    assert calibrate_floor.main(common + ["--out-dir", str(tmp_path / "b")]) == 0
    assert sizes == [(720, 1280), (720, 1280)]
    checked = json.loads(next((tmp_path / "a").glob("calib_*.json")).read_text())
    unchecked = json.loads(next((tmp_path / "b").glob("calib_*.json")).read_text())
    assert checked["verified_on_check_points"] is True and checked["reprojection_mm"]["max"] < 1.0
    assert unchecked["verified_on_check_points"] is False and unchecked["within_target"] is None
