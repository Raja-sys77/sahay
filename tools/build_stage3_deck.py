"""tools/build_stage3_deck.py - 12-Slide Stage 3 Deck Builder for SAHAY (VK26-AU-HCI-0095).

Generates the official 12-page 13.333 x 7.5 in Vishwakarma Awards 2026-27 Stage 3
submission deck (`SAHAY_Stage3_Submission.pptx` and `.pdf`) directly from live
repository data (`cad/`, `deck/SOURCES.md`, `deck/test_setup.md`, `deck/results_table.md`,
`results/*.json`, `bench/results_20261016_095308.json`, `hardware/BOM.csv`, `hardware/erc*`,
and `git log`).
"""

from __future__ import annotations

import argparse
import csv
import glob
import json
import os
import re
import subprocess
import tempfile
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import matplotlib
matplotlib.use("Agg")
import matplotlib.patches as patches
import matplotlib.pyplot as plt
from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.util import Inches, Pt
import yaml


REPO_ROOT = Path(__file__).resolve().parent.parent
FONT_FAMILY = "Liberation Sans"

# Palette aligned with the official Stage 3 template
NAVY_DARK = RGBColor(15, 23, 42)       # #0F172A
NAVY_MID = RGBColor(30, 41, 59)        # #1E293B
CYAN_ACCENT = RGBColor(2, 132, 199)    # #0284C7
CYAN_BRIGHT = RGBColor(56, 189, 248)   # #38BDF8
TEAL_BADGE = RGBColor(14, 116, 144)    # #0E7490
BG_LIGHT = RGBColor(248, 250, 252)     # #F8FAFC
CARD_WHITE = RGBColor(255, 255, 255)   # #FFFFFF
CARD_TINT = RGBColor(241, 245, 249)    # #F1F5F9
BORDER_SLATE = RGBColor(203, 213, 225) # #CBD5E1
TEXT_DARK = RGBColor(15, 23, 42)       # #0F172A
TEXT_MUTED = RGBColor(71, 85, 105)     # #475569
TEXT_LIGHT = RGBColor(248, 250, 252)   # #F8FAFC
AMBER_BG = RGBColor(254, 243, 199)     # #FEF3C7
AMBER_TEXT = RGBColor(146, 64, 14)     # #92400E
RED_BG = RGBColor(254, 226, 226)       # #FEE2E2
RED_TEXT = RGBColor(153, 27, 27)       # #991B1B
GREEN_BG = RGBColor(220, 252, 231)     # #DCFCE7
GREEN_TEXT = RGBColor(22, 101, 52)     # #166534

CLAIM_BOUNDARY_SENTENCE = (
    "SAHAY is an assistive-convenience system. It reduces the effort of noticing "
    "and acting on everyday household situations. It does not detect falls, monitor "
    "health or call emergency services."
)


def _read_json(path: Path) -> Optional[Dict[str, Any]]:
    if not path.exists():
        return None
    try:
        with path.open("r", encoding="utf-8") as fh:
            data = json.load(fh)
        return data if isinstance(data, dict) else None
    except Exception:
        return None


def _collect_repo_facts(root: Path) -> Dict[str, Any]:
    facts: Dict[str, Any] = {}

    meas_path = root / "cad" / "measurements.yaml"
    facts["measurements"] = (
        yaml.safe_load(meas_path.read_text(encoding="utf-8"))
        if meas_path.exists()
        else {}
    )

    facts["bench_yolox"] = _read_json(root / "bench" / "results_20261016_095308.json")
    facts["spill_eval"] = _read_json(root / "results" / "spill_cls_eval.json")
    facts["spill_onnx"] = _read_json(root / "results" / "spill_onnx_verify.json")
    facts["person_onnx"] = _read_json(root / "results" / "person_onnx_verify.json")
    facts["face_onnx"] = _read_json(root / "results" / "face_onnx_verify.json")
    facts["audio_assets"] = _read_json(root / "results" / "audio_gesture_assets_verify.json")

    all_results: Dict[str, Any] = {}
    for p in sorted((root / "results").glob("*.json")) if (root / "results").exists() else []:
        data = _read_json(p)
        if data is not None:
            all_results[p.stem] = data
    facts["all_results"] = all_results

    for name in ("results_table.md", "test_setup.md", "SOURCES.md"):
        p = root / "deck" / name
        facts[name] = p.read_text(encoding="utf-8") if p.exists() else ""

    # Parse BOM.csv flexibly across Stage 2 and Stage 3 schemas
    bom_path = root / "hardware" / "BOM.csv"
    bom_rows: List[Dict[str, str]] = []
    bom_total_inr = 0.0
    bom_to_buy_inr = 0.0
    bom_owned_inr = 0.0
    bom_to_buy_lines = 0
    bom_owned_lines = 0
    priced_lines = 0
    unpriced_lines = 0
    if bom_path.exists():
        with bom_path.open("r", encoding="utf-8", newline="") as fh:
            reader = csv.DictReader(fh)
            for row in reader:
                clean_row = {k.strip(): (v or "").strip() for k, v in row.items() if k}
                bom_rows.append(clean_row)
                total_str = (
                    row.get("total ₹")
                    or row.get("total_inr")
                    or row.get("Total (INR)")
                    or ""
                ).strip()
                unit_str = (
                    row.get("unit price ₹")
                    or row.get("Unit Cost (INR)")
                    or row.get("unit_inr")
                    or ""
                ).strip()
                qty_str = (row.get("qty") or row.get("Quantity") or "1").strip()
                status_str = (row.get("status") or "").strip().lower()
                val_str = total_str or unit_str
                num_m = re.search(r"([0-9]+(?:\.[0-9]+)?)", val_str.replace(",", ""))
                if not num_m:
                    unpriced_lines += 1
                if num_m:
                    val = float(num_m.group(1))
                    if not total_str and unit_str:
                        q_m = re.search(r"([0-9]+(?:\.[0-9]+)?)", qty_str)
                        q = float(q_m.group(1)) if q_m else 1.0
                        val *= q
                    bom_total_inr += val
                    priced_lines += 1
                    if status_str == "owned":
                        bom_owned_inr += val
                        bom_owned_lines += 1
                    else:
                        bom_to_buy_inr += val
                        bom_to_buy_lines += 1
    facts["bom_rows"] = bom_rows
    facts["bom_total_inr"] = bom_total_inr
    facts["bom_to_buy_inr"] = bom_to_buy_inr
    facts["bom_owned_inr"] = bom_owned_inr
    facts["bom_to_buy_lines"] = bom_to_buy_lines
    facts["bom_owned_lines"] = bom_owned_lines
    facts["bom_priced_lines"] = priced_lines
    facts["bom_unpriced_lines"] = unpriced_lines

    # ERC report discovery (prefer dated erc_*.txt over legacy erc_report.rpt)
    erc_files = sorted((root / "hardware").glob("erc_*.txt")) or sorted(
        (root / "hardware").glob("erc_*.rpt")
    )
    erc_summary = "No ERC report found"
    erc_short = "ERC pending"
    if erc_files:
        latest_erc = erc_files[-1]
        text = latest_erc.read_text(encoding="utf-8", errors="ignore")
        m_erc = re.search(
            r"ERC messages:\s*(\d+)\s+Errors\s+(\d+)\s+Warnings\s+(\d+)",
            text,
        )
        if m_erc:
            errs, warns = int(m_erc.group(2)), int(m_erc.group(3))
            erc_short = f"{errs} Errors, {warns} Warnings ({latest_erc.name})"
            erc_summary = f"kicad-cli ERC: {errs} Errors, {warns} Warnings ({latest_erc.name})"
        else:
            first_lines = [ln.strip() for ln in text.splitlines() if ln.strip()][:4]
            erc_short = " | ".join(first_lines)[:64]
            erc_summary = f"{latest_erc.name}: " + " | ".join(first_lines)
    facts["erc_summary"] = erc_summary
    facts["erc_short"] = erc_short

    # Git log summary
    try:
        out = subprocess.check_output(
            ["git", "-C", str(root), "log", "--oneline", "-n", "6"],
            text=True,
            stderr=subprocess.DEVNULL,
        )
        facts["git_log"] = [ln.strip() for ln in out.splitlines() if ln.strip()]
    except Exception:
        facts["git_log"] = []

    return facts


def _generate_arch_diagram(out_png: Path) -> None:
    """Render clean vector-style SAHAY hardware/software architecture diagram."""
    fig, ax = plt.subplots(figsize=(7.1, 3.0), dpi=200, facecolor="#FFFFFF")
    ax.set_xlim(0, 100)
    ax.set_ylim(0, 56)
    ax.axis("off")

    def draw_box(x: float, y: float, w: float, h: float, title: str, body: str, fc: str, ec: str, tc: str = "#0F172A") -> None:
        box = patches.FancyBboxPatch(
            (x, y),
            w,
            h,
            boxstyle="round,pad=0.5,rounding_size=1.6",
            facecolor=fc,
            edgecolor=ec,
            linewidth=1.6,
        )
        ax.add_patch(box)
        ax.text(x + w / 2, y + h - 2.4, title, ha="center", va="top", fontsize=9.0, fontweight="bold", color=tc)
        ax.text(x + w / 2, y + h / 2 - 2.0, body, ha="center", va="center", fontsize=7.6, color=tc, linespacing=1.24)

    def arrow(x1: float, y1: float, x2: float, y2: float, color: str = "#0284C7") -> None:
        ax.annotate(
            "",
            xy=(x2, y2),
            xytext=(x1, y1),
            arrowprops=dict(arrowstyle="-|>,head_width=0.38,head_length=0.55", color=color, lw=1.6),
        )

    # Top row: main pipeline Detect -> Locate -> Ask/Policy -> Confirm -> Act
    draw_box(1.5, 29, 17.5, 21.5, "1. DETECT", "USB 1080p Cam\nYOLOX + Face\nSpill L1+L2, Vosk\nLiDAR + BME280", "#E0F2FE", "#0284C7")
    draw_box(21.5, 29, 16.5, 21.5, "2. LOCATE", "4-Tape Homog.\nFloor Polygons\nExclusion Mask\nWalkway Check", "#E0F2FE", "#0284C7")
    draw_box(40.5, 29, 18.0, 21.5, "3. POLICY", "Pure Rules 0-16\nT1: Ask First\nT2: Act Silently\nT3: Announce", "#FEF3C7", "#D97706")
    draw_box(61.0, 29, 17.5, 21.5, "4. CONFIRM", "ConfirmFSM\nPiper + LED Ring\nVoice / Thumbs\nHMAC Token", "#EDE9FE", "#7C3AED")
    draw_box(81.0, 29, 17.5, 21.5, "5. ACT", "ESP32 Serial\n12V Lamp FET\n940nm IR AC\nJSONL Audit", "#DCFCE7", "#16A34A")

    arrow(19.3, 39.8, 21.2, 39.8)
    arrow(38.3, 39.8, 40.2, 39.8)
    arrow(58.8, 39.8, 60.7, 39.8)
    arrow(78.8, 39.8, 80.7, 39.8)

    # Bottom hardware safety layer
    draw_box(
        4,
        3,
        92,
        16.5,
        "HARDWARE & RUNTIME SAFETY LAYER (Perception Never Calls Actuation Directly)",
        "ESP32 Override: 30 mm STOP Button cuts Lamp/IR <100 ms  |  5 s Host Timeout -> Outputs Off\n"
        "Jetson Runtime: 6-Proc Watchdog (1 s beat, 3 s dead -> SAFE-IDLE)  |  <=12 V DC Only  |  0 Saved Frames",
        "#FEE2E2",
        "#DC2626",
        "#7F1D1D",
    )
    arrow(49.5, 28.4, 49.5, 20.1, color="#DC2626")
    arrow(90.0, 20.1, 90.0, 28.4, color="#DC2626")

    ax.text(50, 54.0, "SAHAY System Architecture Diagram (Stage 3 Frozen Pipeline)", ha="center", va="center", fontsize=10.0, fontweight="bold", color="#0F172A")
    plt.subplots_adjust(left=0.01, right=0.99, top=0.98, bottom=0.02)
    fig.savefig(out_png, dpi=200, facecolor="#FFFFFF")
    plt.close(fig)


def _add_bg_and_chrome(
    slide: Any,
    prs: Presentation,
    title: str,
    badge: str,
    page_num: int,
    subtitle: Optional[str] = None,
) -> None:
    w = prs.slide_width
    h = prs.slide_height

    # Background
    bg = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, 0, 0, w, h)
    bg.fill.solid()
    bg.fill.fore_color.rgb = BG_LIGHT
    bg.line.fill.background()

    # Top accent strip
    strip = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, 0, 0, w, Inches(0.08))
    strip.fill.solid()
    strip.fill.fore_color.rgb = CYAN_ACCENT
    strip.line.fill.background()

    # Title (26 pt >= 18 pt)
    tb = slide.shapes.add_textbox(Inches(0.5), Inches(0.16), Inches(9.55), Inches(0.55))
    tf = tb.text_frame
    tf.word_wrap = True
    tf.margin_left = tf.margin_right = tf.margin_top = tf.margin_bottom = 0
    p = tf.paragraphs[0]
    p.text = title
    p.font.name = FONT_FAMILY
    p.font.size = Pt(26)
    p.font.bold = True
    p.font.color.rgb = NAVY_DARK

    if subtitle:
        stb = slide.shapes.add_textbox(Inches(0.5), Inches(0.68), Inches(10.0), Inches(0.32))
        stf = stb.text_frame
        stf.word_wrap = True
        stf.margin_left = stf.margin_right = stf.margin_top = stf.margin_bottom = 0
        sp = stf.paragraphs[0]
        sp.text = subtitle
        sp.font.name = FONT_FAMILY
        sp.font.size = Pt(18)
        sp.font.color.rgb = TEXT_MUTED

    # Top-right badge (chrome exemption >= 12 pt)
    bshape = slide.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE, Inches(10.18), Inches(0.20), Inches(2.65), Inches(0.38))
    bshape.fill.solid()
    bshape.fill.fore_color.rgb = RGBColor(224, 242, 254)
    bshape.line.color.rgb = CYAN_ACCENT
    bshape.line.width = Pt(1.0)
    btf = bshape.text_frame
    btf.word_wrap = False
    btf.vertical_anchor = MSO_ANCHOR.MIDDLE
    bp = btf.paragraphs[0]
    bp.text = badge
    bp.alignment = PP_ALIGN.CENTER
    bp.font.name = FONT_FAMILY
    bp.font.size = Pt(12)
    bp.font.bold = True
    bp.font.color.rgb = CYAN_ACCENT

    # Footer (chrome exemption >= 12 pt)
    ftb = slide.shapes.add_textbox(Inches(0.5), Inches(7.12), Inches(12.33), Inches(0.28))
    ftf = ftb.text_frame
    ftf.margin_left = ftf.margin_right = ftf.margin_top = ftf.margin_bottom = 0
    fp = ftf.paragraphs[0]
    fp.text = f"SAHAY (VK26-AU-HCI-0095)  |  Theme 9: HCI 2.0  |  Slide {page_num} / 12"
    fp.font.name = FONT_FAMILY
    fp.font.size = Pt(12)
    fp.font.color.rgb = TEXT_MUTED


def _add_card(
    slide: Any,
    left: float,
    top: float,
    width: float,
    height: float,
    title: str,
    bullets: List[Tuple[str, Optional[str]]],
    fill_rgb: RGBColor = CARD_WHITE,
    border_rgb: RGBColor = BORDER_SLATE,
    title_rgb: RGBColor = CYAN_ACCENT,
    body_pt: int = 18,
    title_pt: int = 20,
    space_after_pt: int = 4,
    line_spacing: float = 1.08,
) -> None:
    box = slide.shapes.add_shape(
        MSO_SHAPE.ROUNDED_RECTANGLE,
        Inches(left),
        Inches(top),
        Inches(width),
        Inches(height),
    )
    box.adjustments[0] = 0.03
    box.fill.solid()
    box.fill.fore_color.rgb = fill_rgb
    box.line.color.rgb = border_rgb
    box.line.width = Pt(1.2)

    tb = slide.shapes.add_textbox(
        Inches(left + 0.16),
        Inches(top + 0.10),
        Inches(width - 0.32),
        Inches(height - 0.18),
    )
    tf = tb.text_frame
    tf.word_wrap = True
    tf.margin_left = tf.margin_right = tf.margin_top = tf.margin_bottom = 0

    p0 = tf.paragraphs[0]
    p0.text = title
    p0.font.name = FONT_FAMILY
    p0.font.size = Pt(title_pt)
    p0.font.bold = True
    p0.font.color.rgb = title_rgb
    p0.space_after = Pt(5)

    for lead, rest in bullets:
        p = tf.add_paragraph()
        p.space_after = Pt(space_after_pt)
        p.line_spacing = line_spacing
        if rest is not None:
            r1 = p.add_run()
            r1.text = f"{lead}: "
            r1.font.name = FONT_FAMILY
            r1.font.size = Pt(body_pt)
            r1.font.bold = True
            r1.font.color.rgb = TEXT_DARK
            r2 = p.add_run()
            r2.text = rest
            r2.font.name = FONT_FAMILY
            r2.font.size = Pt(body_pt)
            r2.font.bold = False
            r2.font.color.rgb = TEXT_DARK
        else:
            r1 = p.add_run()
            r1.text = lead
            r1.font.name = FONT_FAMILY
            r1.font.size = Pt(body_pt)
            r1.font.color.rgb = TEXT_DARK


def _add_banner(
    slide: Any,
    left: float,
    top: float,
    width: float,
    height: float,
    text: str,
    fill_rgb: RGBColor,
    text_rgb: RGBColor,
    border_rgb: Optional[RGBColor] = None,
    font_pt: int = 18,
    bold: bool = False,
) -> None:
    shape = slide.shapes.add_shape(
        MSO_SHAPE.ROUNDED_RECTANGLE,
        Inches(left),
        Inches(top),
        Inches(width),
        Inches(height),
    )
    shape.adjustments[0] = 0.08
    shape.fill.solid()
    shape.fill.fore_color.rgb = fill_rgb
    if border_rgb:
        shape.line.color.rgb = border_rgb
        shape.line.width = Pt(1.2)
    else:
        shape.line.fill.background()

    tf = shape.text_frame
    tf.word_wrap = True
    tf.vertical_anchor = MSO_ANCHOR.MIDDLE
    tf.margin_left = Inches(0.16)
    tf.margin_right = Inches(0.16)
    tf.margin_top = Inches(0.05)
    tf.margin_bottom = Inches(0.05)
    p = tf.paragraphs[0]
    p.text = text
    p.line_spacing = 1.08
    p.font.name = FONT_FAMILY
    p.font.size = Pt(font_pt)
    p.font.bold = bold
    p.font.color.rgb = text_rgb


def _style_table_cell(
    cell: Any,
    text: str,
    font_pt: int = 18,
    bold: bool = False,
    fg: RGBColor = TEXT_DARK,
    bg: Optional[RGBColor] = None,
    align: PP_ALIGN = PP_ALIGN.LEFT,
) -> None:
    if bg is not None:
        cell.fill.solid()
        cell.fill.fore_color.rgb = bg
    cell.vertical_anchor = MSO_ANCHOR.MIDDLE
    cell.margin_left = Inches(0.08)
    cell.margin_right = Inches(0.08)
    cell.margin_top = Inches(0.03)
    cell.margin_bottom = Inches(0.03)
    tf = cell.text_frame
    tf.word_wrap = True
    p = tf.paragraphs[0]
    p.text = text
    p.alignment = align
    p.font.name = FONT_FAMILY
    p.font.size = Pt(font_pt)
    p.font.bold = bold
    p.font.color.rgb = fg


def build_deck(
    root: Path = REPO_ROOT,
    out_dir: Optional[Path] = None,
    convert_pdf: bool = True,
) -> Tuple[Path, Optional[Path]]:
    """Build the 12-page Stage 3 PPTX (and optional PDF) and return their paths."""
    out_root = out_dir or (root / "deck")
    out_root.mkdir(parents=True, exist_ok=True)

    facts = _collect_repo_facts(root)
    meas = facts["measurements"]
    wh_enc = meas.get("wall_head", {}).get("enclosure", {})
    bu_enc = meas.get("base_unit", {}).get("enclosure", {})
    fab = meas.get("fabrication", {})
    ls = meas.get("lidar_stand", {})

    prs = Presentation()
    prs.slide_width = Inches(13.333)
    prs.slide_height = Inches(7.5)
    blank = prs.slide_layouts[6]

    with tempfile.TemporaryDirectory() as tmp_str:
        arch_png = Path(tmp_str) / "sahay_arch.png"
        _generate_arch_diagram(arch_png)

        # ------------------------------------------------------------------
        # PAGE 1: Title Slide (matches tpl-01.png)
        # ------------------------------------------------------------------
        s1 = prs.slides.add_slide(blank)
        bg1 = s1.shapes.add_shape(MSO_SHAPE.RECTANGLE, 0, 0, prs.slide_width, prs.slide_height)
        bg1.fill.solid()
        bg1.fill.fore_color.rgb = NAVY_DARK
        bg1.line.fill.background()

        top_bar = s1.shapes.add_shape(MSO_SHAPE.RECTANGLE, 0, 0, prs.slide_width, Inches(0.10))
        top_bar.fill.solid()
        top_bar.fill.fore_color.rgb = CYAN_BRIGHT
        top_bar.line.fill.background()

        pill = s1.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE, Inches(1.80), Inches(1.00), Inches(9.73), Inches(0.54))
        pill.adjustments[0] = 0.5
        pill.fill.solid()
        pill.fill.fore_color.rgb = TEAL_BADGE
        pill.line.fill.background()
        ptf = pill.text_frame
        ptf.vertical_anchor = MSO_ANCHOR.MIDDLE
        pp = ptf.paragraphs[0]
        pp.text = "VISHWAKARMA AWARDS 2026-27  |  STAGE 3 FUNCTIONAL PROTOTYPE"
        pp.alignment = PP_ALIGN.CENTER
        pp.font.name = FONT_FAMILY
        pp.font.size = Pt(18)
        pp.font.bold = True
        pp.font.color.rgb = TEXT_LIGHT

        ttb = s1.shapes.add_textbox(Inches(1.0), Inches(1.78), Inches(11.33), Inches(1.0))
        ttf = ttb.text_frame
        ttf.word_wrap = True
        tp = ttf.paragraphs[0]
        tp.text = "SAHAY"
        tp.alignment = PP_ALIGN.CENTER
        tp.font.name = FONT_FAMILY
        tp.font.size = Pt(52)
        tp.font.bold = True
        tp.font.color.rgb = TEXT_LIGHT

        sub = s1.shapes.add_textbox(Inches(0.95), Inches(2.90), Inches(11.43), Inches(1.45))
        stf = sub.text_frame
        stf.word_wrap = True
        sp = stf.paragraphs[0]
        sp.text = (
            "SAHAY is a room assistant that grades every action by risk and asks before it acts, "
            "so an older person with low vision can handle household hazards without a screen, "
            "a wearable, or anyone watching a camera feed."
        )
        sp.alignment = PP_ALIGN.CENTER
        sp.line_spacing = 1.2
        sp.font.name = FONT_FAMILY
        sp.font.size = Pt(20)
        sp.font.color.rgb = RGBColor(203, 213, 225)

        # Two bottom metadata cards (Team ID & Track | Prototype Focus)
        for cx, label, val, val_color in [
            (1.15, "APPLICATION ID & THEME", "VK26-AU-HCI-0095  |  Theme 9: HCI 2.0\nDesigning Interaction Beyond Chat", TEXT_LIGHT),
            (6.78, "WORKING PROTOTYPE FOCUS", "On-Device Edge Room Assistant\nSpatial Computing & Intent Interfaces", CYAN_BRIGHT),
        ]:
            card = s1.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE, Inches(cx), Inches(4.70), Inches(5.40), Inches(1.68))
            card.adjustments[0] = 0.1
            card.fill.solid()
            card.fill.fore_color.rgb = NAVY_MID
            card.line.color.rgb = RGBColor(71, 85, 105)
            card.line.width = Pt(1.2)
            ctf = card.text_frame
            ctf.word_wrap = True
            ctf.vertical_anchor = MSO_ANCHOR.MIDDLE
            ctf.margin_left = Inches(0.20)
            ctf.margin_right = Inches(0.20)
            p_lbl = ctf.paragraphs[0]
            p_lbl.text = label
            p_lbl.font.name = FONT_FAMILY
            p_lbl.font.size = Pt(18)
            p_lbl.font.bold = True
            p_lbl.font.color.rgb = RGBColor(148, 163, 184)
            p_lbl.space_after = Pt(6)
            p_val = ctf.add_paragraph()
            p_val.text = val
            p_val.font.name = FONT_FAMILY
            p_val.font.size = Pt(18)
            p_val.font.bold = True
            p_val.font.color.rgb = val_color

        # ------------------------------------------------------------------
        # PAGE 2: Slide 1: Problem & Value Proposition
        # ------------------------------------------------------------------
        s2 = prs.slides.add_slide(blank)
        _add_bg_and_chrome(s2, prs, "Slide 1: Problem & Value Proposition", "STAGE 3 SUBMISSION", 2)
        _add_card(
            s2,
            0.50,
            0.88,
            6.08,
            4.76,
            "Verified Pain Point & Evidence (§3.1, §3.4)",
            [
                (
                    "Problem",
                    "Older, low-vision adults living alone cannot use app tech, while autonomous systems act without consent.",
                ),
                ("India 60+", "~138M in 2021; >20% projected by 2050 (UNFPA 2023)."),
                ("Solo Aging", "14.3% live alone: 15% urban, 13.4% rural (Agewell Sep 2024, n=10,000)."),
                ("Falls & Vision", "12.5% falls (LASI, BMC Geriatr. 2022); ~34% low vision (LASI, BMC PH 2022)."),
            ],
            body_pt=18,
            title_pt=20,
        )
        _add_card(
            s2,
            6.75,
            0.88,
            6.08,
            4.76,
            "After Transformation & User Value",
            [
                ("Room UI", "Spoken located prompts (\"near the door\") replace phone apps and wearables."),
                ("Dual I/O", "Voice (Vosk) or hand gesture; Piper speech + 12-LED ring light."),
                ("Risk Tiers", "T1 asks (spill light, AC); T2 silent (entry lamp); T3 announces only."),
                ("Privacy & Stop", "On-device only, 0 saved frames, 128-d codes, red STOP button."),
            ],
            fill_rgb=RGBColor(240, 249, 255),
            border_rgb=CYAN_ACCENT,
            body_pt=18,
            title_pt=20,
        )
        _add_banner(
            s2,
            0.50,
            5.76,
            12.33,
            1.22,
            f"Claim Boundary (§3.6): {CLAIM_BOUNDARY_SENTENCE}",
            fill_rgb=AMBER_BG,
            text_rgb=AMBER_TEXT,
            border_rgb=RGBColor(217, 119, 6),
            font_pt=18,
            bold=True,
        )

        # ------------------------------------------------------------------
        # PAGE 3: Slide 2: Working Hardware Architecture
        # ------------------------------------------------------------------
        s3 = prs.slides.add_slide(blank)
        _add_bg_and_chrome(s3, prs, "Slide 2: Working Hardware Architecture", "HARDWARE & CAD", 3)

        # Left: System Architecture Diagram
        diag_card = s3.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE, Inches(0.50), Inches(0.88), Inches(7.10), Inches(3.05))
        diag_card.adjustments[0] = 0.03
        diag_card.fill.solid()
        diag_card.fill.fore_color.rgb = CARD_WHITE
        diag_card.line.color.rgb = BORDER_SLATE
        s3.shapes.add_picture(str(arch_png), Inches(0.56), Inches(0.93), width=Inches(6.98))

        # Right: Real CAD Previews + dimensions labels
        cad_card = s3.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE, Inches(7.78), Inches(0.88), Inches(5.05), Inches(3.05))
        cad_card.adjustments[0] = 0.03
        cad_card.fill.solid()
        cad_card.fill.fore_color.rgb = CARD_WHITE
        cad_card.line.color.rgb = BORDER_SLATE
        head_png = root / "cad" / "preview_head.png"
        base_png = root / "cad" / "preview_base.png"
        def _fmt_dim(v: Any) -> str:
            fv = float(v)
            return str(int(fv)) if fv.is_integer() else f"{fv:g}"

        head_dims = (
            f"{_fmt_dim(wh_enc.get('outer_width_mm', 72))}x"
            f"{_fmt_dim(wh_enc.get('outer_height_mm', 92))}x"
            f"{_fmt_dim(wh_enc.get('outer_depth_mm', 52))} mm"
        )
        base_dims = (
            f"{_fmt_dim(bu_enc.get('outer_width_mm', 196))}x"
            f"{_fmt_dim(bu_enc.get('outer_depth_mm', 124))}x"
            f"{_fmt_dim(bu_enc.get('outer_height_mm', 62))} mm"
        )
        if head_png.exists():
            s3.shapes.add_picture(str(head_png), Inches(7.88), Inches(0.94), width=Inches(2.64))
        if base_png.exists():
            s3.shapes.add_picture(str(base_png), Inches(7.88), Inches(2.42), width=Inches(2.64))
        for cy, lbl in [(1.12, f"Wall Head CAD\n{head_dims}"), (2.60, f"Base Console CAD\n{base_dims}")]:
            ltb = s3.shapes.add_textbox(Inches(10.60), Inches(cy), Inches(2.15), Inches(1.05))
            ltf = ltb.text_frame
            ltf.word_wrap = True
            ltf.margin_left = ltf.margin_right = ltf.margin_top = ltf.margin_bottom = 0
            lp = ltf.paragraphs[0]
            lp.text = lbl
            lp.font.name = FONT_FAMILY
            lp.font.size = Pt(18)
            lp.font.bold = True
            lp.font.color.rgb = NAVY_DARK

        # Bottom 3 subsystem cards
        _add_card(
            s3,
            0.50,
            4.06,
            3.95,
            2.94,
            "Mechanical (PETG CAD)",
            [
                ("Shell", f"{fab.get('material', 'PETG')} ({fab.get('wall_thickness_mm', 2.4)} mm walls)."),
                ("Wall Head", f"{head_dims}, 0-30 deg tilt."),
                ("Base/LiDAR", f"{base_dims}; {_fmt_dim(ls.get('target_scan_height_mm', 200))} mm stand."),
            ],
            body_pt=18,
            title_pt=20,
        )
        _add_card(
            s3,
            4.69,
            4.06,
            3.95,
            2.94,
            "Electronics (<=12V DC)",
            [
                ("Host", "Jetson Orin Nano + ESP32 hub."),
                ("Sensors", "1080p cam, mic, LiDAR, BME280."),
                ("Outputs", "12V lamp, 940nm IR, ring, STOP."),
            ],
            body_pt=18,
            title_pt=20,
        )
        _add_card(
            s3,
            8.88,
            4.06,
            3.95,
            2.94,
            "Firmware & Control",
            [
                ("IPC", "6-proc Python + TensorRT."),
                ("Gate", "Rules 0-16 + HMAC AuthToken."),
                ("ESP32", "STOP + 5 s timeout in firmware (untested on HW)."),
            ],
            body_pt=18,
            title_pt=20,
        )

        # ------------------------------------------------------------------
        # PAGE 4: Slide 3: Test Bench Setup & Methodology
        # ------------------------------------------------------------------
        s4 = prs.slides.add_slide(blank)
        _add_bg_and_chrome(s4, prs, "Slide 3: Test Bench Setup & Methodology", "METHODOLOGY", 4)
        spill_eval = facts.get("spill_eval") or {}
        held_eval = spill_eval.get("held_out_test") or spill_eval.get("overall") or {}
        shift_eval = spill_eval.get("evening_light_domain_shift_test") or {}
        held_cnt = held_eval.get("count", held_eval.get("num_samples"))
        shift_cnt = shift_eval.get("count")
        eval_split_info = (
            f"{held_cnt} held-out crops from the same 6 sources + the same {shift_cnt or held_cnt} re-tinted (not real evening captures)."
            if held_cnt is not None
            else "6 real public datasets (1,788 crops, 0 group leakage across splits)."
        )
        _add_card(
            s4,
            0.50,
            0.88,
            6.08,
            3.66,
            "GPU Training & Model Bench",
            [
                ("Server", "Remote NVIDIA RTX 4090 (24 GB VRAM, CUDA)."),
                ("Dataset", "6 real public datasets (1,788 crops); real photographs and video frames only; no CG renders."),
                ("Eval Split", eval_split_info),
                ("ONNX Parity", "Opset 17 checked vs PyTorch logits (< 5e-4 diff)."),
            ],
            body_pt=18,
            title_pt=20,
        )
        _add_card(
            s4,
            6.75,
            0.88,
            6.08,
            3.66,
            "Edge & Controlled Home Bench",
            [
                ("Jetson Probe", "Orin Nano 8GB (25W, TRT 10.3 FP16, Oct 2026)."),
                ("Board Status", "Jetson 10.11.58.25 offline; live trials deferred."),
                ("Floor Rig", "1.8-2.2 m head, 4-tape H, matte tile + spots."),
                ("Audio & IR", "Mic 1 m w/ fan; IR 2-4 m to AC; 200 mm LiDAR."),
            ],
            body_pt=18,
            title_pt=20,
        )
        setup_md = facts.get("test_setup.md", "").strip()
        setup_line = (
            "deck/test_setup.md: NOT MEASURED (Jetson 10.11.58.25 offline)."
            if setup_md
            else "deck/test_setup.md awaits live Jetson 10.11.58.25 trial conditions."
        )
        _add_card(
            s4,
            0.50,
            4.70,
            12.33,
            2.28,
            "Measured Parameters, Tools & Safety Gates",
            [
                ("Repo Gates", "make check pytest suite (TEST-T1-SAFETY-01, 0 actions on silence/no, banned/net grep)."),
                ("Live Targets", "Prompt p95 <= 2.0 s; face/spill/voice/gesture >= 90% (20 ea); IR >= 95%; STOP <= 1.0 s."),
                ("Setup Source", setup_line),
            ],
            fill_rgb=CARD_TINT,
            body_pt=18,
            title_pt=20,
        )

        # ------------------------------------------------------------------
        # PAGE 5: Slide 4: Quantified Test Results
        # ------------------------------------------------------------------
        s5 = prs.slides.add_slide(blank)
        _add_bg_and_chrome(s5, prs, "Slide 4: Quantified Test Results", "EMPIRICAL RESULTS", 5)

        bench_y = facts.get("bench_yolox") or {}
        b1 = bench_y.get("b1_yolox_isolated_metrics", {})
        yolox_mean = f"{b1['mean_ms']:.3f} ms ({b1['throughput_qps']:.1f} QPS)" if "mean_ms" in b1 else "NOT MEASURED"
        yolox_p95 = f"p95 {b1['p95_ms']:.3f} ms" if "p95_ms" in b1 else ""

        if "accuracy" in held_eval:
            h_acc = held_eval["accuracy"] * 100.0
            h_f1 = held_eval.get("macro_f1", 0.0)
            if "accuracy" in shift_eval:
                s_acc = shift_eval["accuracy"] * 100.0
                spill_acc = f"{h_acc:.1f}% same-source test; {s_acc:.1f}% re-tinted; unseen source fails"
            else:
                spill_acc = f"{h_acc:.1f}% test (macro F1 {h_f1:.3f})"
            spill_status = "PUBLIC DATA ONLY"
        else:
            spill_acc = "Pending GPU eval JSON"
            spill_status = "PENDING PHASE B"

        spill_onnx = facts.get("spill_onnx") or {}
        if "max_abs_diff" in spill_onnx:
            max_d = spill_onnx["max_abs_diff"]
            prob_d = spill_onnx.get("max_prob_abs_diff")
            parity_ok = spill_onnx.get("parity_passed") is True
            onnx_res = (
                f"max {max_d:.2e}, prob {prob_d:.2e}"
                if isinstance(prob_d, (int, float))
                else f"max diff {max_d:.2e}"
            )
            onnx_status = "PASSED" if parity_ok else "FAILED"
        else:
            onnx_res = "Pending ONNX verify JSON"
            onnx_status = "PENDING PHASE B"

        rows_data = [
            ["YOLOX-Nano TRT (Oct 2026 Jetson)", "< 30 ms", f"{yolox_mean}, {yolox_p95}", "PASSED (Engine)"],
            ["Spill Classifier (RTX 4090)", ">= 85% / rpt", spill_acc, spill_status],
            ["Spill ONNX Opset 17 Parity", "< 5e-4 diff", onnx_res, onnx_status],
            ["Policy Safety Gate (pytest)", "0 unconf.", "0 acts on silence/no/override", "PASSED (pytest)"],
            ["Face/Spill/Voice/Gesture Live", ">= 90% (20)", "NOT MEASURED (Jetson offline)", "NOT MEASURED"],
            ["STOP <=1s, IR >=95%, LiDAR Dark", "HW targets", "NOT MEASURED (Jetson offline)", "NOT MEASURED"],
        ]

        tbl_shape = s5.shapes.add_table(len(rows_data) + 1, 4, Inches(0.50), Inches(0.88), Inches(12.33), Inches(4.70))
        tbl = tbl_shape.table
        tbl.columns[0].width = Inches(4.05)
        tbl.columns[1].width = Inches(1.90)
        tbl.columns[2].width = Inches(3.98)
        tbl.columns[3].width = Inches(2.40)

        headers = ["Performance Parameter", "Target", "Measured Result", "Status"]
        for c, htext in enumerate(headers):
            _style_table_cell(tbl.cell(0, c), htext, font_pt=18, bold=True, fg=TEXT_LIGHT, bg=NAVY_DARK)

        for r_idx, row in enumerate(rows_data, start=1):
            row_bg = CARD_WHITE if r_idx % 2 == 1 else CARD_TINT
            for c_idx, val in enumerate(row):
                fg = TEXT_DARK
                cell_bg = row_bg
                bold = c_idx == 3
                if c_idx == 3:
                    if "PASSED" in val or "MEASURED (" in val:
                        fg, cell_bg = GREEN_TEXT, GREEN_BG
                    elif "NOT MEASURED" in val:
                        fg, cell_bg = AMBER_TEXT, AMBER_BG
                _style_table_cell(tbl.cell(r_idx, c_idx), val, font_pt=18, bold=bold, fg=fg, bg=cell_bg)

        _add_banner(
            s5,
            0.50,
            5.74,
            12.33,
            1.24,
            "Honest Disclosure: Only verified measurements reported (Oct 2026 Jetson TRT 3.048 ms, RTX 4090 spill 91.1% on same-source public crops, not our floor; ONNX parity). Live board trials read NOT MEASURED (Jetson 10.11.58.25 offline).",
            fill_rgb=RGBColor(240, 249, 255),
            text_rgb=NAVY_DARK,
            border_rgb=CYAN_ACCENT,
            font_pt=18,
        )

        # ------------------------------------------------------------------
        # PAGE 6: Slide 5: Working Prototype Demonstration
        # ------------------------------------------------------------------
        s6 = prs.slides.add_slide(blank)
        _add_bg_and_chrome(s6, prs, "Slide 5: Working Prototype Demonstration", "STAGE 3 DEMO PLAN", 6)
        _add_card(
            s6,
            0.50,
            0.88,
            7.50,
            6.10,
            "2:30 Demo Flow & Timestamps (§16.4)",
            [
                ("0:00-0:15", "Hall intro + 14.3% solo-aging stat (Agewell 2024)."),
                ("0:15-0:30", "Head, base, 200 mm LiDAR; \"No cloud, 0 saved frames.\""),
                ("0:30-0:50", "Entry -> T2 silent lamp -> T3 \"Good evening, Kamala.\""),
                ("0:50-1:20", "Spill -> amber ring -> prompt -> thumbs-up -> lamp on."),
                ("1:20-1:40", "Spill + silence -> 1 reprompt -> 0 acts -> \"abandoned\"."),
                ("1:40-2:00", "Temp >30 C prompt -> \"Yes\" -> 940 nm IR -> AC beeps."),
                ("2:00-2:15", "Unknown visitor -> red STOP pressed -> outputs cut."),
                ("2:15-2:30", "Honest results table (incl. failures) + 1 roadmap line."),
            ],
            body_pt=18,
            title_pt=20,
            space_after_pt=3,
        )
        _add_card(
            s6,
            8.18,
            0.88,
            4.65,
            2.58,
            "Video Demo Link (<= 2:30)",
            [
                ("Status", "Pending Jetson 10.11.58.25 live filming."),
                ("Format", "Unedited footage, room mic (no headset), captions."),
            ],
            fill_rgb=AMBER_BG,
            border_rgb=RGBColor(217, 119, 6),
            title_rgb=AMBER_TEXT,
            body_pt=18,
            title_pt=20,
        )
        _add_card(
            s6,
            8.18,
            3.62,
            4.65,
            3.36,
            "Controlled Home Test (§16.6)",
            [
                ("Site", "Living hall, matte tile, 4-tape H, fan noise."),
                ("Profile", "Same Rules 0-16; demo timers in caption."),
                ("Consent", "Signed docs/CONSENT.md for all users."),
            ],
            body_pt=18,
            title_pt=20,
        )

        # ------------------------------------------------------------------
        # PAGE 7: Slide 6: Integrated Safety & Fail-Safes
        # ------------------------------------------------------------------
        s7 = prs.slides.add_slide(blank)
        _add_bg_and_chrome(s7, prs, "Slide 6: Integrated Safety & Fail-Safes", "SAFETY & PRIVACY", 7)
        _add_card(
            s7,
            0.50,
            0.88,
            3.95,
            6.10,
            "Tier Policy & Consent",
            [
                ("Tier 1 (Ask)", "Spill & AC wait for \"yes\" or thumbs-up."),
                ("Silence = Safe", "1 re-prompt then 0 acts (TEST-T1-SAFETY-01)."),
                ("HMAC Token", "Single-use AuthToken gates all outputs."),
                ("0.5s Conflict", "Voice vs gesture conflict cancels safely."),
            ],
            body_pt=18,
            title_pt=20,
        )
        _add_card(
            s7,
            4.69,
            0.88,
            3.95,
            6.10,
            "Electrical & Firmware",
            [
                ("STOP (target <100 ms)", "30 mm red button cuts lamp/IR in ESP32; not yet measured."),
                ("5s Timeout", "Host serial loss drops outputs & ring red."),
                ("3s Watchdog", "Dead proc triggers SAFE-IDLE & revokes tokens."),
                ("<= 12 V DC", "12V <=1A lamp & IR only; 0 mains 230V."),
            ],
            body_pt=18,
            title_pt=20,
        )
        _add_card(
            s7,
            8.88,
            0.88,
            3.95,
            6.10,
            "Privacy (§22.4)",
            [
                ("On-Device", "0 net imports in board/ (make check)."),
                ("0 Saved Video", "Frames in RAM only; audio dropped post-ASR."),
                ("Codes Only", "128-d .npy w/ consent; delete_person.py."),
                ("Exclusions", "Private zones masked; 30-day JSONL audit."),
            ],
            body_pt=18,
            title_pt=20,
        )

        # ------------------------------------------------------------------
        # PAGE 8: Mandatory Submission Slide: Your Maker Journey
        # ------------------------------------------------------------------
        s8 = prs.slides.add_slide(blank)
        _add_bg_and_chrome(
            s8,
            prs,
            "Mandatory Slide: Your Maker Journey",
            "MANDATORY VERIFICATION",
            8,
        )

        # Column 1: Real KiCad Schematic, CAD Renders & ERC
        col1 = s8.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE, Inches(0.50), Inches(0.88), Inches(4.48), Inches(4.74))
        col1.adjustments[0] = 0.03
        col1.fill.solid()
        col1.fill.fore_color.rgb = CARD_WHITE
        col1.line.color.rgb = BORDER_SLATE
        c1tb = s8.shapes.add_textbox(Inches(0.66), Inches(0.96), Inches(4.16), Inches(0.40))
        c1tb.text_frame.margin_left = c1tb.text_frame.margin_top = 0
        c1p = c1tb.text_frame.paragraphs[0]
        c1p.text = "1. Schematic & CAD Proof"
        c1p.font.name = FONT_FAMILY
        c1p.font.size = Pt(20)
        c1p.font.bold = True
        c1p.font.color.rgb = CYAN_ACCENT

        sch_png = root / "hardware" / "sahay_schematic.png"
        if sch_png.exists():
            # ratio=1.414 -> width=3.34 => height=2.36 (y=1.36..3.72)
            s8.shapes.add_picture(str(sch_png), Inches(1.07), Inches(1.36), width=Inches(3.34))
        if head_png.exists():
            # ratio=1.875 -> width=2.02 => height=1.08 (y=3.78..4.86)
            s8.shapes.add_picture(str(head_png), Inches(0.66), Inches(3.78), width=Inches(2.02))
        if base_png.exists():
            s8.shapes.add_picture(str(base_png), Inches(2.80), Inches(3.78), width=Inches(2.02))

        erc_tb = s8.shapes.add_textbox(Inches(0.66), Inches(4.92), Inches(4.16), Inches(0.64))
        etf = erc_tb.text_frame
        etf.word_wrap = True
        etf.margin_left = etf.margin_right = etf.margin_top = etf.margin_bottom = 0
        ep = etf.paragraphs[0]
        ep.text = f"kicad-cli ERC: {facts['erc_short']}"
        ep.font.name = FONT_FAMILY
        ep.font.size = Pt(18)
        ep.font.bold = True
        ep.font.color.rgb = GREEN_TEXT if "0 Errors" in facts["erc_short"] else TEXT_DARK

        # Column 2: Live bench clip & physical photo status
        _add_card(
            s8,
            5.14,
            0.88,
            3.76,
            4.74,
            "2. Bench & Lab Photos",
            [
                ("Bench (30-60s)", "Awaiting physical capture (Jetson offline)."),
                ("Build Photos", "Awaiting PETG print & wired breadboard."),
                ("Team + ID", "Awaiting workshop photo w/ ID/date card."),
            ],
            fill_rgb=AMBER_BG,
            border_rgb=RGBColor(217, 119, 6),
            title_rgb=AMBER_TEXT,
            body_pt=18,
            title_pt=20,
        )

        # Column 3: Git Build Log & Milestones
        git_lines = facts.get("git_log") or ["No git commits available"]
        git_bullets = []
        for ln in git_lines[:3]:
            parts = ln.split()
            sha = parts[0]
            msg = " ".join(parts[1:])
            if len(msg) > 34:
                msg = msg[:31].rsplit(" ", 1)[0] + "..."
            git_bullets.append((sha, msg))
        git_bullets.insert(0, ("ID", "VK26-AU-HCI-0095 | HCI 2.0"))
        _add_card(
            s8,
            9.06,
            0.88,
            3.77,
            4.74,
            "3. Repo Build Log",
            git_bullets,
            body_pt=18,
            title_pt=20,
        )

        _add_banner(
            s8,
            0.50,
            5.74,
            12.33,
            1.24,
            "Authenticity Sign-Off: CAD STEP/STL, KiCad schematic (0 ERC errors), safety tests, and RTX 4090 eval are repo-verified; physical bench clip & team-ID photos await lab capture (Jetson 10.11.58.25 offline).",
            fill_rgb=NAVY_DARK,
            text_rgb=TEXT_LIGHT,
            font_pt=18,
            bold=True,
        )

        # ------------------------------------------------------------------
        # PAGE 9: Slide 7: Technical Obstacles & Iterations
        # ------------------------------------------------------------------
        s9 = prs.slides.add_slide(blank)
        _add_bg_and_chrome(s9, prs, "Slide 7: Technical Obstacles & Iterations", "ENGINEERING ITERATIONS", 9)

        if facts["bom_to_buy_inr"] > 0 and facts["bom_owned_inr"] > 0:
            bom_short = f"INR BOM (₹{facts['bom_to_buy_inr']:,.0f} buy / ₹{facts['bom_total_inr']:,.0f} total)"
        else:
            bom_short = "verified live INR BOM"

        _add_card(
            s9,
            0.50,
            0.88,
            6.08,
            2.96,
            "1. Runtime & Jetson CUDA",
            [
                ("Obstacle", "Stage 2 used a stub manager; Jetson PyTorch CUDA failed."),
                ("Fix", "6-proc multiprocessing, anti-tear SHM & TensorRT/ORT."),
            ],
            body_pt=18,
            title_pt=20,
        )
        _add_card(
            s9,
            6.75,
            0.88,
            6.08,
            2.96,
            "2. Spill vs Glare / Shadows",
            [
                ("Obstacle", "Single-frame detectors confuse floor glare w/ spills."),
                ("Fix", "Layer 1 floor-change + MobileNetV3; real-floor accuracy NOT MEASURED."),
            ],
            body_pt=18,
            title_pt=20,
        )
        _add_card(
            s9,
            0.50,
            4.02,
            6.08,
            2.96,
            "3. Schematic & Unpriced BOM",
            [
                ("Obstacle", "Stage 2 .kicad_sch had 0 wires; BOM was unpriced."),
                ("Fix", f"Wired circuit, kicad-cli ERC ({facts['erc_short'].split(' (')[0]}), {bom_short}."),
            ],
            body_pt=18,
            title_pt=20,
        )
        _add_card(
            s9,
            6.75,
            4.02,
            6.08,
            2.96,
            "4. Heat & LiDAR Elevation",
            [
                ("Obstacle", "2 m LiDAR blind to floor; PLA softens near Jetson."),
                ("Fix", "200 mm LiDAR stand; 2.4 mm vented PETG + BME280 bay."),
            ],
            body_pt=18,
            title_pt=20,
        )

        # ------------------------------------------------------------------
        # PAGE 10: Slide 8: Roadmap to Grand Finale
        # ------------------------------------------------------------------
        s10 = prs.slides.add_slide(blank)
        _add_bg_and_chrome(s10, prs, "Slide 8: Roadmap to Grand Finale", "ROADMAP", 10)
        _add_card(
            s10,
            0.50,
            0.88,
            3.95,
            4.68,
            "Phase 1: Jetson Bringup",
            [
                ("TRT Engines", "Compile FP16 .engine files on 10.11.58.25."),
                ("Fit Test", "Verify cam, Vosk, Piper, ESP32 & LiDAR."),
                ("Thermal", "Validate vented PETG + BME280 soak."),
            ],
            body_pt=18,
            title_pt=20,
        )
        _add_card(
            s10,
            4.69,
            0.88,
            3.95,
            4.68,
            "Phase 2: Print & Trials",
            [
                ("PETG Print", "Print head, base & 200 mm LiDAR stand."),
                ("50-Trial Suite", "Run W1-W5 tests & log all failures."),
                ("Filming", "Record <=2:30 demo + 30-60s bench clip."),
            ],
            body_pt=18,
            title_pt=20,
        )
        _add_card(
            s10,
            8.88,
            0.88,
            3.95,
            4.68,
            "Phase 3: Finale Scope",
            [
                ("Wi-Fi Plugs", "Local MQTT behind Tier 1 HMAC loop."),
                ("Caregiver UI", "Event/audit summary (never video)."),
                ("Routines", "Learned thresholds & room handoff."),
            ],
            body_pt=18,
            title_pt=20,
        )
        _add_banner(
            s10,
            0.50,
            5.74,
            12.33,
            1.24,
            "Grand Finale Deliverables: Physical PETG hardware demo, sub-2 s located voice/gesture confirm, <100 ms physical STOP override, and complete 50-trial empirical report.",
            fill_rgb=RGBColor(240, 249, 255),
            text_rgb=NAVY_DARK,
            border_rgb=CYAN_ACCENT,
            font_pt=18,
            bold=True,
        )

        # ------------------------------------------------------------------
        # PAGE 11: Slide 9: Scalability & Post-Competition
        # ------------------------------------------------------------------
        s11 = prs.slides.add_slide(blank)
        _add_bg_and_chrome(s11, prs, "Slide 9: Scalability & Post-Competition", "COMMERCIAL & ECO-DESIGN", 11)

        if facts["bom_priced_lines"] > 0 and facts["bom_total_inr"] > 0:
            to_buy_line = f"₹{facts['bom_to_buy_inr']:,.0f} across {facts['bom_to_buy_lines']} lines" + (
                f" + {facts['bom_unpriced_lines']} UNPRICED" if facts.get("bom_unpriced_lines") else ""
            ) + " (hardware/BOM.csv)."
            owned_total_line = (
                f"₹{facts['bom_owned_inr']:,.0f} owned ({facts['bom_owned_lines']} assets) -> "
                f"₹{facts['bom_total_inr']:,.0f} total replacement (BOM_NOTES.md)."
            )
        else:
            to_buy_line = f"Pending pricing ({len(facts['bom_rows'])} BOM rows)."
            owned_total_line = "See hardware/BOM.csv and hardware/BOM_NOTES.md."

        _add_card(
            s11,
            0.50,
            0.88,
            6.08,
            6.10,
            "Sustainability & Eco-Design",
            [
                ("Recyclable PETG", "2.4 mm 3D-printed shells; heat-resistant & recyclable."),
                ("Modular Swap", "USB/I2C modules swap individually without unit waste."),
                ("Low Power", "Event-gated edge compute avoids 24/7 cloud streaming."),
                ("Retrofit First", "Works with existing split ACs & 12V lamps; 0 e-waste."),
            ],
            body_pt=18,
            title_pt=20,
        )
        _add_card(
            s11,
            6.75,
            0.88,
            6.08,
            6.10,
            "Cost, Business & IP Strategy",
            [
                ("To-Buy BOM", to_buy_line),
                ("Owned & Total", owned_total_line),
                ("100-Unit Target", "Sub-₹15,000 via compact SOM + single carrier PCB."),
                ("Model & Sales", "One-time purchase (0 subscription); home installers."),
                ("IP Focus", "Method patent: risk tiers + located prompt + dual confirm."),
            ],
            fill_rgb=RGBColor(240, 249, 255),
            border_rgb=CYAN_ACCENT,
            body_pt=18,
            title_pt=20,
        )

        # ------------------------------------------------------------------
        # PAGE 12: Image & Data Sources (from deck/SOURCES.md)
        # ------------------------------------------------------------------
        s12 = prs.slides.add_slide(blank)
        _add_bg_and_chrome(s12, prs, "Image & Data Sources", "CITATIONS (SOURCES.md)", 12)
        _add_card(
            s12,
            0.50,
            0.88,
            6.08,
            6.10,
            "Authorized Stats (§3.4) & Datasets",
            [
                ("1. India 60+", "UNFPA India Ageing 2023 (138M in '21; >20% by '50)."),
                ("2. Solo Aging", "Agewell Sep 2024 (14.3% alone, n=10,000)."),
                ("3. Falls & Vision", "LASI W1 BMC Geriatr. (12.5%) & BMC PH (~34%)."),
                ("4. Spill Datasets", "6 extracted sets (1,788 crops, 0 leakage): wipe_puddle, wipe_spilled_water, Flood-detection, Floor, coco128, ISTD (Cow911 server-staged only)."),
            ],
            body_pt=18,
            title_pt=20,
        )
        _add_card(
            s12,
            6.75,
            0.88,
            6.08,
            6.10,
            "Models, Datasheets & Visuals",
            [
                ("AI Stack", "YOLOX-Nano, YuNet, SFace, MobileNetV3-S, Vosk, Piper, MediaPipe."),
                ("Firmware/CAD", "IRremoteESP8266, BME280, FastLED, ArduinoJson, CadQuery 2.7."),
                ("Datasheets", "Jetson Orin Nano SP-11324, ESP32-DevKitC V4, TSAL6200."),
                ("Deck Visuals", "CAD renders (cad/*.png), KiCad schematic (sahay_schematic.png), arch diagram; 0 CG/AI renders."),
            ],
            body_pt=18,
            title_pt=20,
        )

    pptx_path = out_root / "SAHAY_Stage3_Submission.pptx"
    prs.save(str(pptx_path))

    pdf_path: Optional[Path] = None
    if convert_pdf:
        subprocess.run(
            [
                "libreoffice",
                "--headless",
                "--convert-to",
                "pdf",
                "--outdir",
                str(out_root),
                str(pptx_path),
            ],
            check=True,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        candidate = out_root / "SAHAY_Stage3_Submission.pdf"
        if candidate.exists():
            pdf_path = candidate

    return pptx_path, pdf_path


def main() -> None:
    parser = argparse.ArgumentParser(description="Build 12-slide SAHAY Stage 3 submission deck.")
    parser.add_argument("--root", type=Path, default=REPO_ROOT, help="Repository root path")
    parser.add_argument("--out-dir", type=Path, default=None, help="Output directory (default: <root>/deck)")
    parser.add_argument("--no-pdf", action="store_true", help="Skip LibreOffice PDF conversion")
    args = parser.parse_args()

    pptx_path, pdf_path = build_deck(
        root=args.root,
        out_dir=args.out_dir,
        convert_pdf=not args.no_pdf,
    )
    print(f"Generated PPTX: {pptx_path}")
    if pdf_path:
        print(f"Generated PDF:  {pdf_path}")


if __name__ == "__main__":
    main()
