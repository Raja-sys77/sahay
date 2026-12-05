#!/usr/bin/env python3
"""tools/make_deck_assets.py - Build every image the Stage 3 deck needs, from repo data only.

    python3 tools/make_deck_assets.py            # writes deck/assets/

Each generated image states the file(s) it was drawn from. Numbers come only from
results/*.json, hardware/BOM.csv and git history; anything not yet measured is drawn as
NOT MEASURED. The schematic and CAD renders are copied from their own exports
(hardware/sahay_schematic.png, cad/v2/out/renders/). No photo or video is made here:
those must be real footage of the prototype (Stage 3 rule).
"""

from __future__ import annotations

import csv
import glob
import json
import shutil
import subprocess
import sys
from decimal import Decimal
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.patches import FancyArrowPatch, FancyBboxPatch  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "deck" / "assets"
sys.path.insert(0, str(ROOT))

INK = "#14213d"
MUTED = "#5c677d"
ACCENT = "#1f7a8c"
SOFT = "#e8f1f2"
WARN = "#b5179e"
GREY = "#d9dde3"
PHASE2 = "#f4e9d8"
W, H, DPI = 12.0, 6.75, 160  # 1920 x 1080 px

plt.rcParams.update({"font.family": "DejaVu Sans", "font.size": 12, "text.color": INK})


def _fig(title: str, source: str):
    fig = plt.figure(figsize=(W, H), dpi=DPI)
    fig.patch.set_facecolor("white")
    fig.text(0.04, 0.93, title, fontsize=24, fontweight="bold", color=INK)
    fig.text(0.04, 0.025, f"Source: {source}", fontsize=10, color=MUTED)
    return fig


def _save(fig, name: str) -> Path:
    path = OUT / name
    fig.savefig(path, dpi=DPI, facecolor="white")
    plt.close(fig)
    return path


def _box(ax, x, y, w, h, text, fc=SOFT, ec=ACCENT, fs=11, bold=False, ls="-"):
    ax.add_patch(FancyBboxPatch((x, y), w, h, boxstyle="round,pad=0.008,rounding_size=0.012",
                                fc=fc, ec=ec, lw=1.6, ls=ls))
    ax.text(x + w / 2, y + h / 2, text, ha="center", va="center", fontsize=fs,
            fontweight="bold" if bold else "normal", color=INK, wrap=True)


def _arrow(ax, a, b, color=INK, style="-|>", ls="-"):
    ax.add_patch(FancyArrowPatch(a, b, arrowstyle=style, mutation_scale=14, lw=1.4, color=color, ls=ls))


def _canvas(fig):
    ax = fig.add_axes([0.03, 0.07, 0.94, 0.82])
    ax.set_xlim(0, 1)
    ax.set_ylim(0, 1)
    ax.axis("off")
    return ax


def _table(fig, header, rows, colw, fs=11.5, top=0.86, colors=None):
    """Draw a wrapped-text table in figure coordinates; row height follows the wrapped text."""
    import textwrap

    left, width = 0.04, 0.92
    xs = [left]
    for w in colw[:-1]:
        xs.append(xs[-1] + w * width)
    chars = [max(8, int(w * width * 1920 / (fs * 0.62 * DPI / 72 * 1.0))) for w in colw]
    line_h = fs * 1.55 / 72 * DPI / 1080
    y = top
    fig.patches.append(FancyBboxPatch((left, y - line_h * 1.6), width, line_h * 1.6, boxstyle="square,pad=0",
                                      fc=INK, ec=INK, transform=fig.transFigure, figure=fig))
    for x, h in zip(xs, header):
        fig.text(x + 0.008, y - line_h * 0.8, h, fontsize=fs, fontweight="bold", color="white", va="center")
    y -= line_h * 1.6
    for i, row in enumerate(rows):
        wrapped = [textwrap.wrap(str(c), chars[j]) or [""] for j, c in enumerate(row)]
        n = max(len(w) for w in wrapped)
        h = line_h * (n + 0.35)
        if i % 2:
            fig.patches.append(FancyBboxPatch((left, y - h), width, h, boxstyle="square,pad=0", fc="#f4f6f8",
                                              ec="none", transform=fig.transFigure, figure=fig))
        for j, (x, lines) in enumerate(zip(xs, wrapped)):
            col = colors(i, j) if colors else INK
            fig.text(x + 0.008, y - line_h * 0.3, "\n".join(lines), fontsize=fs, color=col, va="top",
                     linespacing=1.25)
        y -= h
    return y


# --------------------------------------------------------------------------- diagrams
def architecture() -> Path:
    fig = _fig("SAHAY Stage 3 system architecture",
               "board/runtime/main.py, board/runtime/procs.py, hardware/sahay.kicad_sch (Layout B)")
    ax = _canvas(fig)
    _box(ax, 0.01, 0.62, 0.17, 0.33, "WALL HEAD\n\nUSB camera\nUSB microphone\nUSB speaker", fs=12, bold=False)
    _box(ax, 0.01, 0.20, 0.17, 0.30, "FLOOR POD\n\nJetson Orin Nano 8 GB\n2D LiDAR (USB)\nscan plane ~200 mm", fs=12)
    _arrow(ax, (0.18, 0.78), (0.25, 0.78))
    ax.text(0.215, 0.81, "USB in\nraceway", ha="center", fontsize=9, color=MUTED)
    _arrow(ax, (0.18, 0.35), (0.25, 0.35))
    # six processes
    ax.add_patch(FancyBboxPatch((0.25, 0.08), 0.52, 0.88, boxstyle="round,pad=0.01", fc="white", ec=INK, lw=1.2))
    ax.text(0.51, 0.93, "Jetson Orin Nano: six processes, heartbeats every 1 s", ha="center", fontsize=12, fontweight="bold")
    procs = [
        (0.27, 0.72, "p_capture\ncamera + mic\nshared-memory frames"),
        (0.44, 0.72, "p_vision\nYOLOX-tiny\n(TensorRT FP16)\nYuNet + SFace faces\nspill: floor change"),
        (0.61, 0.72, "p_gesture\nMediaPipe gestures\n(only while a\nprompt waits)"),
        (0.27, 0.46, "p_audio\nVosk grammar ASR\nPiper TTS (pre-rendered)"),
        (0.44, 0.46, "p_io\nLiDAR presence\nESP32 link: Phase 2"),
        (0.61, 0.46, "p_brain\nseverity policy\nconfirm-before-act\nsingle-use tokens"),
    ]
    for x, y, t in procs:
        _box(ax, x, y, 0.15, 0.18, t, fs=9.5)
    _box(ax, 0.27, 0.13, 0.49, 0.22,
         "Safety layer\nwatchdog: no heartbeat for 3 s -> SAFE-IDLE\nboot self-test: frame, engines, Vosk, prompts\n"
         "SAFE-IDLE revokes every token; every decision is audited", fc="#fdf0f7", ec=WARN, fs=10)
    # outputs
    _box(ax, 0.81, 0.70, 0.18, 0.22, "Spoken prompts\n\"Water on the floor near\nthe door. Shall I turn on\nthe light?\"", fs=10)
    _box(ax, 0.81, 0.42, 0.18, 0.20, "Answers\nvoice: yes / no\ngesture: thumbs-up /\nopen palm", fs=10)
    _box(ax, 0.81, 0.14, 0.18, 0.20, "Audit log + live\ndashboard\n(read-only)", fs=10)
    _arrow(ax, (0.77, 0.80), (0.81, 0.80))
    _arrow(ax, (0.81, 0.52), (0.77, 0.52))
    _arrow(ax, (0.77, 0.24), (0.81, 0.24))
    ax.text(0.51, 0.025, "ESP32 hub (IR to AC, LED ring, hardware STOP): Phase 2, not built",
            ha="center", fontsize=10, color=MUTED, style="italic")
    return _save(fig, "02_architecture.png")


def safety_flow() -> Path:
    fig = _fig("Confirm before act: what SAHAY does after it sees a hazard",
               "board/interaction/confirm_fsm.py, board/brain/adapter.py, tests/test_fsm_authz.py (TEST-T1-SAFETY-01)")
    ax = _canvas(fig)
    _box(ax, 0.02, 0.42, 0.15, 0.18, "Floor hazard seen\n(spill layer 1,\nstays for PERSIST_S)", fs=10)
    _box(ax, 0.22, 0.42, 0.17, 0.18, "Tier 1: ask first\n(spoken prompt)", fs=10, bold=True)
    _arrow(ax, (0.17, 0.51), (0.22, 0.51))
    rows = [
        (0.80, "\"yes\" or thumbs-up", "single-use token issued\n-> action, spoken + audited", ACCENT),
        (0.56, "silence", "one re-prompt; silence again\n-> NO ACTION (audited)", INK),
        (0.32, "\"no\" or open palm", "NO ACTION (audited)", INK),
        (0.08, "fault or dead\nprocess", "SAFE-IDLE: every token\nrevoked, nothing can act", WARN),
    ]
    for y, ans, res, col in rows:
        _box(ax, 0.46, y, 0.17, 0.13, ans, fs=10.5, ec=col)
        _box(ax, 0.70, y, 0.28, 0.13, res, fs=10.5, ec=col, fc="white")
        _arrow(ax, (0.39, 0.51), (0.46, y + 0.065), color=col)
        _arrow(ax, (0.635, y + 0.065), (0.695, y + 0.065), color=col)
    ax.text(0.02, 0.22, "Invariant, tested on every build:\nno Tier 1 action without a\nconfirmed answer.",
            fontsize=11, color=INK, fontweight="bold")
    return _save(fig, "06_safety_flow.png")


def roadmap() -> Path:
    fig = _fig("Roadmap: what is built now, what comes next",
               "hardware/BOM.csv sections, hardware/sahay.kicad_sch (Phase 2 block), firmware/esp32/")
    ax = _canvas(fig)
    cols = [
        ("Stage 3 prototype (now)", SOFT, ACCENT, [
            "Jetson-only runtime, 6 processes",
            "Spill layer 1 (floor change)",
            "Faces: YuNet + SFace, consented enrolment",
            "Voice: Vosk grammar + Piper prompts",
            "Gestures: thumbs-up / open palm",
            "Live dashboard, audit log",
            "Wall head + floor pod CAD v2 (draft)",
        ]),
        ("Optional add-ons (parts listed)", "white", INK, [
            "12 V lamp via logic-level MOSFET on Jetson GPIO",
            "STOP button on Jetson GPIO (software-level)",
            "BME280 temperature on Jetson I2C",
        ]),
        ("Phase 2: ESP32 I/O hub", PHASE2, MUTED, [
            "IR learn + send to the AC",
            "WS2812 status ring",
            "Hardware STOP that cuts outputs",
            "Firmware written, compiles (results/pio_build_20261204.txt)",
            "Spill classifier (layer 2) after real-floor data",
        ]),
    ]
    for i, (title, fc, ec, items) in enumerate(cols):
        x = 0.02 + i * 0.33
        ax.add_patch(FancyBboxPatch((x, 0.05), 0.30, 0.88, boxstyle="round,pad=0.01", fc=fc, ec=ec, lw=1.6))
        ax.text(x + 0.15, 0.87, title, ha="center", fontsize=14, fontweight="bold")
        import textwrap

        y = 0.78
        for it in items:
            lines = textwrap.wrap(it, 34)
            ax.text(x + 0.02, y, "- " + "\n  ".join(lines), fontsize=11.5, va="top", linespacing=1.3)
            y -= 0.05 * len(lines) + 0.035
    return _save(fig, "09_roadmap.png")


# --------------------------------------------------------------------------- data charts
def _latest(pattern: str):
    files = sorted(glob.glob(str(ROOT / "results" / pattern)))
    return (Path(files[-1]), json.loads(Path(files[-1]).read_text())) if files else (None, None)


def latency() -> Path:
    path, d = _latest("engine_parity_yolox_tiny_416_fp16_*.json")
    fig = _fig("Person detector on the Jetson: TensorRT vs CPU",
               f"results/{path.name} (platform {d['platform']})" if d else "NOT MEASURED")
    ax = fig.add_axes([0.10, 0.16, 0.55, 0.68])
    if d:
        labels = ["TensorRT FP16\n(GPU)", "ONNX Runtime\n(CPU)"]
        p50 = [d["trt_ms"]["p50"], d["onnx_cpu_ms"]["p50"]]
        p95 = [d["trt_ms"]["p95"], d["onnx_cpu_ms"]["p95"]]
        xs = [0, 1]
        ax.bar([x - 0.18 for x in xs], p50, 0.34, color=ACCENT, label="p50")
        ax.bar([x + 0.18 for x in xs], p95, 0.34, color=GREY, label="p95")
        for x, a, b in zip(xs, p50, p95):
            ax.text(x - 0.18, a + 0.5, f"{a:.1f}", ha="center", fontsize=12, fontweight="bold")
            ax.text(x + 0.18, b + 0.5, f"{b:.1f}", ha="center", fontsize=12)
        ax.set_xticks(xs)
        ax.set_xticklabels(labels, fontsize=12)
        ax.set_ylabel("ms per call (YOLOX-tiny 416x416)")
        ax.legend(frameon=False)
        for s in ("top", "right"):
            ax.spines[s].set_visible(False)
        fig.text(0.70, 0.70, f"{d['onnx_cpu_ms']['p50'] / d['trt_ms']['p50']:.1f}x faster", fontsize=30,
                 fontweight="bold", color=ACCENT)
        fig.text(0.70, 0.62, f"min output correlation {d['min_corr']:.5f}\n"
                             f"over {d['trt_ms']['n']} inputs (engine built on this board)", fontsize=12)
        fig.text(0.70, 0.45, "Engine call only. Full-pipeline frame rate\nis NOT MEASURED yet.", fontsize=12,
                 color=WARN)
    return _save(fig, "04a_detector_latency.png")


def results_table() -> Path:
    from tools.make_results_table import STAGE3_TABLE_ROWS, _eval_trial_record, load_results_dir

    data = load_results_dir(str(ROOT / "results"))
    rows = []
    for label, target, key, rule in STAGE3_TABLE_ROWS:
        measured, variance, status = _eval_trial_record(data.get(key), rule)
        if status == "NOT MEASURED" and key in ("io_override", "io_ir"):
            status = "PHASE 2 (ESP32 not built)"
        rows.append([label, target, "NOT MEASURED" if "NOT MEASURED" in measured else measured, status])
    fig = _fig("Stage 3 results (spec §21.9 targets)",
               "tools/make_results_table.py over results/*.json; a row stays NOT MEASURED until its trial file exists")
    def col(i, j):
        st = rows[i][3]
        if j != 3:
            return INK
        return ACCENT if st in ("PASSED", "EXCEEDED", "PASS") else (MUTED if st == "NOT MEASURED" or st.startswith("PHASE 2") else WARN)

    _table(fig, ["Parameter", "Target", "Measured", "Status"], rows, [0.44, 0.14, 0.24, 0.18], fs=11, colors=col)
    return _save(fig, "04b_results_table.png")


def bom() -> Path:
    rows = list(csv.DictReader(open(ROOT / "hardware" / "BOM.csv", encoding="utf-8")))
    sections = ["PROTOTYPE", "OPTIONAL", "PHASE 2", "OWNED"]
    tot, unv = {}, {}
    for s in sections:
        sel = [r for r in rows if r["section"] == s]
        tot[s] = sum((Decimal(r["total ₹"]) for r in sel if r["total ₹"]), Decimal(0))
        unv[s] = sum(1 for r in sel if r["price status"] != "VERIFIED")
    fig = _fig("Bill of materials by section (₹, incl. GST where listed)",
               "hardware/BOM.csv (every price has a dated link; tools/bom_totals.py checks the totals)")
    ax = fig.add_axes([0.14, 0.16, 0.46, 0.68])
    vals = [float(tot[s]) for s in sections[:3]]
    ax.barh(sections[:3][::-1], vals[::-1], color=[PHASE2, GREY, ACCENT])
    for i, (s, v) in enumerate(zip(sections[:3][::-1], vals[::-1])):
        ax.text(v + 40, i, f"₹{v:,.0f}" + (f"  (+{unv[s]} unpriced)" if unv[s] else ""), va="center", fontsize=12)
    ax.set_xlabel("₹")
    for s in ("top", "right"):
        ax.spines[s].set_visible(False)
    fig.text(0.66, 0.70, f"Prototype build:\n₹{float(tot['PROTOTYPE'] + tot['OPTIONAL']):,.0f}",
             fontsize=22, fontweight="bold", color=ACCENT)
    fig.text(0.66, 0.56, "PROTOTYPE + OPTIONAL sections.\nPHASE 2 overlaps OPTIONAL\n(shared lamp, BME280, breadboard).",
             fontsize=12)
    fig.text(0.66, 0.36, f"Owned already (replacement value):\n₹{float(tot['OWNED']):,.0f}, mostly the Jetson.\n"
                         f"{unv['OWNED']} owned items: model still to confirm.", fontsize=12, color=MUTED)
    return _save(fig, "09b_bom_by_section.png")


def timeline() -> Path:
    out = subprocess.run(["git", "-C", str(ROOT), "log", "--format=%cs"], capture_output=True, text=True, check=True)
    counts: dict = {}
    for d in out.stdout.split():
        counts[d] = counts.get(d, 0) + 1
    days = sorted(counts)
    fig = _fig("Build log: commits per day", "git log of this repository (real commit dates)")
    ax = fig.add_axes([0.07, 0.18, 0.88, 0.66])
    ax.bar(range(len(days)), [counts[d] for d in days], color=ACCENT)
    ax.set_xticks(range(len(days)))
    ax.set_xticklabels(days, rotation=35, ha="right", fontsize=10)
    ax.set_ylabel("commits")
    for i, d in enumerate(days):
        ax.text(i, counts[d] + 0.5, str(counts[d]), ha="center", fontsize=10)
    for s in ("top", "right"):
        ax.spines[s].set_visible(False)
    return _save(fig, "07_build_log.png")


OBSTACLES = [
    # (problem found, fix, commit that fixed it) - every hash is checked against git below
    ("Face detector YuNet 2023mar fails on the board's OpenCV 4.5.4",
     "Switched to YuNet 2022mar; measured the smallest face size it accepts", "303f75c"),
    ("A pip OpenCV would shadow JetPack's OpenCV", "Board requirements without pip OpenCV; mediapipe installed --no-deps", "03da6c6"),
    ("TensorRT could silently fall back to slow CPU inference", "cuda-python TensorRT runner; fallback only as a logged config choice", "4eda96c"),
    ("A process that failed to load kept heartbeating", "Boot self-test; init failure = fault + process stops", "0f17e97"),
    ("Speaking a prompt blocked heartbeats -> false SAFE-IDLE", "Non-blocking playback; Vosk reset kept on the main loop", "3866c1b"),
    ("Slow model loading at boot latched 'dead process'", "Not declared dead before the boot self-test passes", "d07d02a"),
    ("First Jetson boot: speech and gesture crashed at start", "Fixed start-up bugs; boot_check.py added", "c7af1a6"),
    ("Shutdown deadlocked; odd frame sizes crashed capture", "Clean shutdown; capture scales other sizes", "afbfd44"),
]


def obstacles() -> Path:
    good = []
    for prob, fix, h in OBSTACLES:
        ok = subprocess.run(["git", "-C", str(ROOT), "cat-file", "-e", f"{h}^{{commit}}"]).returncode == 0
        if ok:
            good.append([prob, fix, h])
    fig = _fig("Technical obstacles found and fixed", "git history: each row cites the commit that fixed it")
    _table(fig, ["Problem found", "Fix", "Commit"], good, [0.44, 0.44, 0.12], fs=11.5)
    return _save(fig, "08_obstacles.png")


TRIALS = [  # spec §21.2-21.7 (planned counts, not results)
    ("Faces", "enrolled walk-in 20 per person; strangers 20; entry/exit 20; evening 10+10"),
    ("Spill", "real spills 20 (water, tea, milk); confounders 20; empty room 60 min; glossy tile 10"),
    ("Voice", "yes/no 20 each at 1 m and 3 m, fan on; 5 commands x 20; TV 10 min; self-hearing ~200"),
    ("Gesture", "thumbs-up and open palm 20 each at 1.5 m and 2.5 m; random hand movement 20"),
    ("LiDAR", "presence with lights off 20; obstacle in walkway 10; 30 min empty"),
    ("End to end", "spill -> gesture yes 15; voice yes 10; silence 10; \"no\" 5; confounder 5"),
]


def test_plan() -> Path:
    fig = _fig("Test methodology: trials run on the Jetson in the demo room",
               "SAHAY Stage 3 spec §21 (planned counts); results are written as results/<test>_<time>.json")
    _table(fig, ["Area", "Trials (planned)"], [list(r) for r in TRIALS], [0.14, 0.86], fs=13)
    fig.text(0.04, 0.12, "Every trial is kept, including failures; a trial spoiled by an outside cause is marked invalid, never deleted.",
             fontsize=11, color=MUTED)
    return _save(fig, "03_test_plan.png")


# --------------------------------------------------------------------------- copies
def copies() -> list:
    done = []
    sch = ROOT / "hardware" / "sahay_schematic.png"
    if sch.exists():
        shutil.copy2(sch, OUT / "02b_schematic.png")
        done.append(OUT / "02b_schematic.png")
    for f in sorted((ROOT / "cad" / "v2" / "out" / "renders").glob("*.png")):
        dst = OUT / f"cad_{f.name}"
        shutil.copy2(f, dst)
        done.append(dst)
    return done


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    made = [architecture(), safety_flow(), roadmap(), latency(), results_table(), bom(), timeline(),
            obstacles(), test_plan()] + copies()
    for p in made:
        print(p.relative_to(ROOT))
    return 0


if __name__ == "__main__":
    sys.exit(main())
