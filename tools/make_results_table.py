"""tools/make_results_table.py - Programmatic results table & test setup generator (§21.9)

Reads ONLY results/*.json (never fabricating numbers) and generates:
- deck/results_table.md
- deck/test_setup.md

Missing live Jetson trial suites are explicitly marked:
`NOT MEASURED (no trial file in results/ yet)`
"""

from __future__ import annotations
import argparse
import glob
import json
import os
import sys
from typing import Any, Dict, List, Optional, Tuple

OFFLINE_TEXT = "NOT MEASURED (no trial file in results/ yet)"

STAGE3_TABLE_ROWS: List[Tuple[str, str, str, str]] = [
    ("Enrolled face recognised", ">= 90%", "face_enrolled", "rate_ge_90"),
    ("Stranger flagged", ">= 90%", "face_stranger", "rate_ge_90"),
    ("Spill detected <= 5 s", ">= 90%", "spill_real", "rate_ge_90"),
    ("False spill alerts on confounders", "report", "spill_confounders", "report_count"),
    ("False spill alerts per hour, empty room", "report", "spill_empty_soak", "report_rate_hr"),
    ("Detection -> prompt spoken (p95)", "<= 2.0 s", "e2e_demo", "p95_le_2s"),
    ("Voice yes/no and commands, 1 m, fan", ">= 90%", "voice_1m_fan", "rate_ge_90"),
    ("Gesture at 2.5 m", ">= 90%", "gesture_2_5m", "rate_ge_90"),
    ("Actions on silence or 'no'", "0", "e2e_silence_no", "eq_0"),
    ("Lamp on after entry", "<= 2 s", "io_lamp_entry", "le_2s"),
    ("Override cuts outputs", "<= 1 s", "io_override", "le_1s"),
    ("IR command accepted by AC", ">= 95%", "io_ir", "rate_ge_95"),
    ("LiDAR presence, dark", ">= 90%", "lidar_presence_dark", "rate_ge_90"),
    ("End-to-end scenarios correct", "50/50", "e2e_demo", "eq_50_50"),
]


def load_results_dir(results_dir: str = "results") -> Dict[str, Dict[str, Any]]:
    """Read all JSON files from results/ keyed by filename stem and `test` name."""
    loaded: Dict[str, Dict[str, Any]] = {}
    if not os.path.isdir(results_dir):
        return loaded
    for path in sorted(glob.glob(os.path.join(results_dir, "*.json"))):
        try:
            with open(path, "r", encoding="utf-8") as f:
                data = json.load(f)
        except (OSError, json.JSONDecodeError):
            continue
        stem = os.path.splitext(os.path.basename(path))[0]
        data["_path"] = path
        loaded[stem] = data
        if isinstance(data, dict) and "test" in data:
            loaded[str(data["test"])] = data
    return loaded


def _eval_trial_record(rec: Optional[Dict[str, Any]], rule: str) -> Tuple[str, str, str]:
    if not rec:
        return OFFLINE_TEXT, "-", "NOT MEASURED"

    summary = rec.get("summary") or {}
    trials = rec.get("trials") or []
    valid_trials = [t for t in trials if t.get("valid", True)]
    total = len(valid_trials)
    passed = sum(1 for t in valid_trials if t.get("pass") is True)
    if total == 0 and isinstance(summary.get("pass"), int):
        passed = int(summary.get("pass", 0))
        total = passed + int(summary.get("fail", 0))

    if rule == "rate_ge_90":
        if total == 0:
            return OFFLINE_TEXT, "-", "NOT MEASURED"
        pct = 100.0 * passed / total
        return f"{passed}/{total} ({pct:.1f}%)", f"{pct - 90.0:+.1f}%", "PASS" if pct >= 90.0 else "FAIL"

    if rule == "rate_ge_95":
        if total == 0:
            return OFFLINE_TEXT, "-", "NOT MEASURED"
        pct = 100.0 * passed / total
        return f"{passed}/{total} ({pct:.1f}%)", f"{pct - 95.0:+.1f}%", "PASS" if pct >= 95.0 else "FAIL"

    if rule == "eq_50_50":
        if total == 0:
            return OFFLINE_TEXT, "-", "NOT MEASURED"
        return f"{passed}/{total}", f"{passed - total:+d}", "PASS" if (total >= 50 and passed == total) else "FAIL"

    if rule == "eq_0":
        actions = summary.get("actions_on_silence_or_no")
        if actions is None:
            return OFFLINE_TEXT, "-", "NOT MEASURED"
        return str(actions), f"{int(actions):+d}", "PASS" if int(actions) == 0 else "FAIL"

    if rule == "p95_le_2s":
        p95 = summary.get("detect_to_prompt_p95_s")
        if p95 is None:
            return OFFLINE_TEXT, "-", "NOT MEASURED"
        return f"{float(p95):.2f} s", f"{float(p95) - 2.0:+.2f} s", "PASS" if float(p95) <= 2.0 else "FAIL"

    if rule == "le_2s":
        val = summary.get("max_latency_s")
        if val is None:
            return OFFLINE_TEXT, "-", "NOT MEASURED"
        return f"{float(val):.2f} s", f"{float(val) - 2.0:+.2f} s", "PASS" if float(val) <= 2.0 else "FAIL"

    if rule == "le_1s":
        val = summary.get("max_cut_s")
        if val is None:
            return OFFLINE_TEXT, "-", "NOT MEASURED"
        return f"{float(val):.2f} s", f"{float(val) - 1.0:+.2f} s", "PASS" if float(val) <= 1.0 else "FAIL"

    if rule == "report_count":
        fp = summary.get("false_alerts")
        if fp is None:
            return OFFLINE_TEXT, "-", "NOT MEASURED"
        return f"{fp}/{total}" if total else str(fp), "-", "REPORTED"

    if rule == "report_rate_hr":
        rate = summary.get("false_alerts_per_hour")
        if rate is None:
            return OFFLINE_TEXT, "-", "NOT MEASURED"
        return f"{float(rate):.2f}/hr", "-", "REPORTED"

    return OFFLINE_TEXT, "-", "NOT MEASURED"


def _summarize_spill_onnx(rec: Dict[str, Any]) -> Tuple[str, str]:
    parity = rec.get("parity_passed")
    max_abs = rec.get("max_abs_diff")
    max_prob = rec.get("max_prob_abs_diff")
    argmax = rec.get("argmax_agreement")
    n_checked = rec.get("test_samples_checked")
    lat = rec.get("ort_cpu_latency_ms") or {}
    lat_mean = lat.get("mean")
    lat_p95 = lat.get("p95")

    ok = (
        parity is True
        and isinstance(max_abs, (int, float))
        and max_abs < 5e-4
        and (max_prob is None or (isinstance(max_prob, (int, float)) and max_prob < 1e-4))
        and (argmax is None or float(argmax) == 1.0)
    )
    status = "PASS" if ok else "FAIL"
    detail = (
        f"status = `{status}` (`parity_passed={parity}`, `max_abs_diff={max_abs}`, "
        f"`max_prob_abs_diff={max_prob}`, `argmax_agreement={argmax}`, "
        f"`test_samples_checked={n_checked}`, `ort_cpu_latency_ms` mean=`{lat_mean} ms` / p95=`{lat_p95} ms`)"
    )
    return status, detail


def _summarize_person_onnx(rec: Dict[str, Any]) -> Tuple[str, str]:
    decode_mode = rec.get("decode_mode")
    lat = rec.get("latency_20runs_ms") or {}
    infer_mean = lat.get("infer_mean")
    infer_p95 = lat.get("infer_p95")
    cases = rec.get("cases") or []

    pos_cases = [c for c in cases if (c.get("nms_kept_count") or 0) > 0]
    neg_clean = all(
        (c.get("nms_kept_count") or 0) == 0
        for c in cases
        if any(tok in str(c.get("name", "")) for tok in ("blank", "dark"))
    )
    ok = (
        bool(decode_mode)
        and isinstance(infer_mean, (int, float))
        and isinstance(infer_p95, (int, float))
        and len(cases) > 0
        and len(pos_cases) > 0
        and neg_clean
    )
    status = "PASS" if ok else "FAIL"
    case_bits = ", ".join(
        f"{c.get('name')}={c.get('nms_kept_count', 0)}" for c in cases
    )
    detail = (
        f"status = `{status}` (`decode_mode={decode_mode}`, "
        f"`infer_mean={infer_mean} ms`, `infer_p95={infer_p95} ms`, "
        f"cases={len(pos_cases)}/{len(cases)} detected [{case_bits}])"
    )
    return status, detail


def _summarize_face_onnx(rec: Dict[str, Any]) -> Tuple[str, str]:
    emb = rec.get("embedding_checks") or {}
    neg = rec.get("negative_frames") or {}
    smoke = rec.get("pipeline_smoke") or {}
    thresholds = rec.get("thresholds") or {}
    thresh = float(thresholds.get("FACE_THRESH", 0.363))

    self_cos = emb.get("self_consistency_identical_cosine")
    dim_cos = emb.get("self_consistency_dim_85pct_cosine")
    cross_cos = emb.get("cross_person_lena_vs_messi_cosine")
    messi_filt = emb.get("messi_filtered_by_face_min_px_60")

    neg_ok = bool(neg) and all(v == 0 for v in neg.values())
    enrolled_events = smoke.get("enrolled_match_events") or []
    unknown_steps = smoke.get("unknown_confirm_events_per_step") or []
    smoke_ok = len(enrolled_events) >= 1 and any(bool(st) for st in unknown_steps)

    ok = (
        isinstance(self_cos, (int, float))
        and self_cos >= 0.99
        and isinstance(cross_cos, (int, float))
        and cross_cos < thresh
        and messi_filt is True
        and neg_ok
        and smoke_ok
    )
    status = "PASS" if ok else "FAIL"
    detail = (
        f"status = `{status}` (`self_cos={self_cos}`, `dim_85pct_cos={dim_cos}`, "
        f"`cross_person_cos={cross_cos}`, `messi_filtered_by_face_min_px_60={messi_filt}`, "
        f"`negative_frames_all_zero={neg_ok}`, `pipeline_smoke_ok={smoke_ok}`)"
    )
    return status, detail


def _summarize_audio_assets(rec: Dict[str, Any]) -> Tuple[str, str]:
    assets = rec.get("assets") or {}
    vocab = rec.get("vosk_vocab_check") or {}

    verified_count = 0
    for fname, info in assets.items():
        if not isinstance(info, dict):
            continue
        if "archive_ok" in info:
            if info.get("archive_ok") is True:
                verified_count += 1
        elif "onnxruntime_ok" in info:
            if info.get("onnxruntime_ok") is True:
                verified_count += 1
        elif "audio" in info and "num_symbols" in info:
            verified_count += 1

    assets_ok = len(assets) > 0 and verified_count == len(assets)
    vocab_parts = []
    vocab_ok = len(vocab) > 0
    for model_name, vinfo in vocab.items():
        if not isinstance(vinfo, dict):
            vocab_ok = False
            continue
        present = len(vinfo.get("present") or [])
        checked = int(vinfo.get("checked_words") or 0)
        if checked <= 0 or present == 0:
            vocab_ok = False
        vocab_parts.append(f"{model_name}={present}/{checked}")

    ok = assets_ok and vocab_ok
    status = "PASS" if ok else "FAIL"
    detail = (
        f"status = `{status}` (`assets_verified={verified_count}/{len(assets)}`, "
        f"`vosk_vocab=[{', '.join(vocab_parts)}]`)"
    )
    return status, detail


def generate_results_markdown(results_dir: str = "results") -> Tuple[str, str]:
    data = load_results_dir(results_dir)

    lines = [
        "# SAHAY Stage 3 Quantified Results",
        "",
        "Generated programmatically by `tools/make_results_table.py` strictly from `results/*.json`.",
        "",
        "## Live Board Trials (Stage 3 §21.9)",
        "",
        "| Parameter | Target | Measured | Variance | Status |",
        "|---|---|---|---|---|",
    ]

    for param, target, key, rule in STAGE3_TABLE_ROWS:
        measured, var, status = _eval_trial_record(data.get(key), rule)
        lines.append(f"| {param} | {target} | {measured} | {var} | {status} |")

    lines.extend([
        "",
        "## Offline Server & Model Verification Artifacts (`results/*.json`)",
        "",
    ])

    spill_eval = data.get("spill_cls_eval")
    if spill_eval:
        held = spill_eval.get("held_out_test") or spill_eval.get("overall") or {}
        per_class = held.get("per_class") or spill_eval.get("per_class") or {}
        count = held.get("count", held.get("num_samples", "N/A"))
        acc = held.get("accuracy")
        mf1 = held.get("macro_f1")
        acc_str = f"{acc * 100:.2f}% ({acc:.4f})" if isinstance(acc, (int, float)) else "N/A"
        mf1_str = f"{mf1:.4f}" if isinstance(mf1, (int, float)) else "N/A"
        device = spill_eval.get("device", "unknown")
        lines.append(
            f"- **Spill Classifier Held-Out Test (`spill_cls_eval.json`, {device})**: "
            f"accuracy = `{acc_str}`, macro F1 = `{mf1_str}`, test samples = `{count}`"
        )
        for cname, cstats in per_class.items():
            lines.append(
                f"  - `{cname}`: P=`{cstats.get('precision')}`, R=`{cstats.get('recall')}`, F1=`{cstats.get('f1')}`, n=`{cstats.get('support')}`"
            )
        shift = spill_eval.get("evening_light_domain_shift_test")
        if isinstance(shift, dict):
            s_acc = shift.get("accuracy")
            s_mf1 = shift.get("macro_f1")
            s_cnt = shift.get("count", "N/A")
            s_acc_str = f"{s_acc * 100:.2f}% ({s_acc:.4f})" if isinstance(s_acc, (int, float)) else "N/A"
            s_mf1_str = f"{s_mf1:.4f}" if isinstance(s_mf1, (int, float)) else "N/A"
            lines.append(
                f"- **Spill Classifier Evening-Light Domain Shift (`spill_cls_eval.json`)**: "
                f"accuracy = `{s_acc_str}`, macro F1 = `{s_mf1_str}`, test samples = `{s_cnt}`"
            )
    else:
        lines.append("- **Spill Classifier (`spill_cls_eval.json`)**: pending remote training artifact.")

    for key, label, summarizer in (
        ("spill_onnx_verify", "Spill ONNX Parity", _summarize_spill_onnx),
        ("person_onnx_verify", "YOLOX-Nano ONNX Verify", _summarize_person_onnx),
        ("face_onnx_verify", "YuNet + SFace ONNX Verify", _summarize_face_onnx),
        ("audio_gesture_assets_verify", "Vosk / Piper / Gesture Assets", _summarize_audio_assets),
    ):
        rec = data.get(key)
        if rec:
            _, detail = summarizer(rec)
            lines.append(f"- **{label} (`{key}.json`)**: {detail}")

    lines.extend([
        "",
        "## TensorRT engine vs ONNX (`results/engine_parity_*.json`)",
        "",
    ])
    parity = sorted(
        (rec for rec in data.values()
         if isinstance(rec, dict) and rec.get("check") == "engine_parity" and "_path" in rec),
        key=lambda r: r["_path"],
    )
    seen = set()
    for rec in parity:
        if rec["_path"] in seen:
            continue
        seen.add(rec["_path"])
        trt, ort = rec.get("trt_ms", {}), rec.get("onnx_cpu_ms", {})
        eng = rec.get("engine", "?")
        eng_name = os.path.basename(str(eng.get("path", "?") if isinstance(eng, dict) else eng))
        lines.append(
            f"- **{eng_name}** (`{os.path.basename(rec['_path'])}`, "
            f"platform `{rec.get('platform')}`): TensorRT p50 `{trt.get('p50')} ms` / p95 `{trt.get('p95')} ms` "
            f"vs ONNX Runtime CPU p50 `{ort.get('p50')} ms`; min correlation `{rec.get('min_corr')}`, "
            f"max abs diff `{rec.get('max_abs_diff')}` over {trt.get('n')} inputs (engine call only, not the full pipeline)."
        )
    if not parity:
        lines.append(f"- {OFFLINE_TEXT}")
    lines.append("")

    # Build test_setup.md from recorded conditions
    setup_lines = [
        "# SAHAY Test Bench Setup & Conditions (§21.9)",
        "",
        "Generated programmatically from `results/*.json`.",
        "",
    ]
    cond_entries = []
    for k, rec in sorted(data.items()):
        if not isinstance(rec, dict):
            continue
        if "_path" in rec and "conditions" in rec:
            cond_entries.append((os.path.basename(rec["_path"]), rec.get("test", k), rec["conditions"]))

    if cond_entries:
        for fname, tname, cond in cond_entries:
            setup_lines.append(f"- **{tname}** (`{fname}`): `{json.dumps(cond, sort_keys=True)}`")
    else:
        setup_lines.append(
            f"- Live Jetson Orin Nano bench trials: **{OFFLINE_TEXT}**. "
            "No fabricated room conditions recorded."
        )

    setup_lines.append("")
    return "\n".join(lines), "\n".join(setup_lines)


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Generate deck/results_table.md and deck/test_setup.md")
    parser.add_argument("--results-dir", default="results")
    parser.add_argument("--out-table", default="deck/results_table.md")
    parser.add_argument("--out-setup", default="deck/test_setup.md")
    args = parser.parse_args(argv)

    table_md, setup_md = generate_results_markdown(args.results_dir)
    for out_path, content in ((args.out_table, table_md), (args.out_setup, setup_md)):
        os.makedirs(os.path.dirname(os.path.abspath(out_path)), exist_ok=True)
        with open(out_path, "w", encoding="utf-8") as f:
            f.write(content)
        print(f"Wrote {out_path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
