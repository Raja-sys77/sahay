"""tests/test_io_and_results.py - Deterministic tests for ESP32Link, LidarProcessor,
results table generation, and Stage 3 deck compliance (M-C).
"""

from __future__ import annotations

import json
import math
import re
from pathlib import Path
from typing import Any, Dict, List

import numpy as np
from pptx import Presentation

from board.actuation.authz import TokenAuthority, serialize_token
from board.io.esp32_link import ESP32Link
from board.io.lidar import LidarProcessor
from tools.build_stage3_deck import CLAIM_BOUNDARY_SENTENCE, FONT_FAMILY, build_deck
from tools.make_results_table import OFFLINE_TEXT, generate_results_markdown

REPO_ROOT = Path(__file__).resolve().parent.parent
BANNED_RE = re.compile(r"\b(fake|mock|simulate|simulated|synthetic|placeholder|dummy)\b", re.IGNORECASE)


class _StubSerialPort:
    """In-memory serial port stub local to tests/."""

    def __init__(self) -> None:
        self.writes: List[Dict[str, Any]] = []
        self._rx_bytes: bytearray = bytearray()
        self.closed: bool = False

    @property
    def in_waiting(self) -> int:
        return len(self._rx_bytes)

    def push_rx(self, line: str) -> None:
        self._rx_bytes.extend((line.rstrip("\n") + "\n").encode("utf-8"))

    def read(self, n: int) -> bytes:
        chunk = bytes(self._rx_bytes[:n])
        del self._rx_bytes[:n]
        return chunk

    def write(self, data: bytes) -> int:
        for ln in data.decode("utf-8").splitlines():
            if ln.strip():
                self.writes.append(json.loads(ln))
        return len(data)

    def flush(self) -> None:
        pass

    def close(self) -> None:
        self.closed = True


class _StubClock:
    def __init__(self, start: float = 1000.0) -> None:
        self.now = start

    def __call__(self) -> float:
        return self.now


def test_esp32_link_ping_authz_override_and_timeout(tmp_path: Path) -> None:
    clock = _StubClock(1000.0)
    ser = _StubSerialPort()
    authz = TokenAuthority(secret_key=b"test_secret_key_32bytes_12345678", default_ttl_s=10.0)

    link = ESP32Link(
        cfg={"esp32": {"port": "/dev/null", "baud": 115200, "ping_s": 1.0, "ack_timeout_s": 0.5}, "ir_codes_dir": str(tmp_path)},
        serial_port=ser,
        authz=authz,
        clock=clock,
    )
    link.start()
    assert len(ser.writes) == 1
    assert ser.writes[0]["cmd"] == "ping"
    ping_id = ser.writes[0]["id"]

    ser.push_rx(json.dumps({"evt": "pong", "id": ping_id}))
    link.step(now=1000.2)
    assert link._last_pong_ts == 1000.2

    # Missing token rejected
    ok, reason = link.execute_command({"type": "lamp", "cmd_id": 10, "data": {"on": True}}, now=clock())
    assert ok is False
    assert reason == "unauthorized"
    evts = link.events()
    assert any(e["type"] == "io_ack" and e["data"]["ok"] is False and e["data"]["err"] == "unauthorized" for e in evts)

    # Valid single-use token accepted once, replay rejected
    tok_lamp = serialize_token(authz.issue_token("p1", "lamp_on", tier=1, current_time=clock()))
    ok, reason = link.execute_command({"type": "lamp", "cmd_id": 11, "data": {"on": True}, "token": tok_lamp}, now=clock())
    assert ok is True
    assert reason == "ok"
    assert ser.writes[-1] == {"cmd": "lamp", "on": True, "id": 11}

    ok_replay, reason_replay = link.execute_command({"type": "lamp", "cmd_id": 12, "data": {"on": True}, "token": tok_lamp}, now=clock())
    assert ok_replay is False
    assert reason_replay == "unauthorized"

    # Valid IR send token accepted
    tok_ir = serialize_token(authz.issue_token("p2", "ir_send", tier=1, current_time=clock()))
    ok_ir, reason_ir = link.execute_command({"type": "ir_send", "cmd_id": 13, "data": {"code": "ac_24c"}, "token": tok_ir}, now=clock())
    assert ok_ir is True
    assert reason_ir == "ok"
    assert ser.writes[-1] == {"cmd": "ir_send", "code": "ac_24c", "id": 13}

    # Host ack timeout emits fault when time advances past ack_timeout_s (0.5 s)
    clock.now = 1001.0
    link.step(now=clock.now)
    faults = [e for e in link.events() if e["type"] == "fault"]
    assert any(f["data"]["what"] == "esp32_ack_timeout" for f in faults)

    # Override line sets override_active and emits event; safe_idle blocks actuation
    link.process_line(json.dumps({"evt": "override", "pressed": True}), now=1001.1)
    assert link.override_active is True
    ovr_evts = [e for e in link.events() if e["type"] == "override"]
    assert ovr_evts and ovr_evts[0]["data"]["pressed"] is True

    link.set_safe_idle(True)
    tok_lamp2 = serialize_token(authz.issue_token("p3", "lamp_on", tier=1, current_time=clock()))
    ok_idle, reason_idle = link.execute_command({"type": "lamp", "cmd_id": 14, "data": {"on": True}, "token": tok_lamp2}, now=clock())
    assert ok_idle is False
    assert reason_idle == "safe_idle"
    link.stop()


def _make_empty_room_scan(dist_mm: float = 3000.0) -> List[List[float]]:
    return [[float(a), dist_mm, 15.0] for a in range(360)]


def _inject_object(scan: List[List[float]], angles: range, dist_mm: float) -> List[List[float]]:
    out = [list(pt) for pt in scan]
    ang_set = {a % 360 for a in angles}
    for pt in out:
        if int(pt[0]) % 360 in ang_set:
            pt[1] = dist_mm
    return out


def test_lidar_processor_binning_moving_presence_and_obstacle(tmp_path: Path) -> None:
    clock = _StubClock(2000.0)
    proc = LidarProcessor(
        cfg={
            "lidar": {
                "enabled": True,
                "ref_path": str(tmp_path / "lidar_ref.npy"),
                "LIDAR_RANGE_MM": 4000.0,
                "LIDAR_DIFF_MM": 150.0,
                "OBSTACLE_MIN_MM": 80.0,
                "OBSTACLE_PERSIST_S": 5.0,
                "walkway_sectors_deg": [[350, 30]],
                "zone_for_sector": {"walkway": [350, 30]},
                "presence_hold_s": 3.0,
            }
        },
        clock=clock,
    )

    # 360-deg binning checks median per degree
    noisy_scan = [[10.2, 1000.0, 15.0], [10.4, 1050.0, 15.0], [10.8, 1200.0, 15.0]]
    bins = proc.bin_scan(noisy_scan)
    assert bins.shape == (360,)
    assert math.isclose(float(bins[10]), 1050.0, abs_tol=1e-6)

    empty = _make_empty_room_scan(3000.0)
    proc.build_reference([empty, empty], save_path=tmp_path / "lidar_ref.npy")
    assert (tmp_path / "lidar_ref.npy").exists()

    # Moving person at 180..186 deg moving closer (>100 mm in 1 s) -> lidar_presence True
    scan_t0 = _inject_object(empty, range(180, 187), 1600.0)
    scan_t1 = _inject_object(empty, range(180, 187), 1300.0)
    proc.process(scan_t0, ts=2000.0)
    evts_t1 = proc.process(scan_t1, ts=2001.0)
    pres_on = [e for e in evts_t1 if e["type"] == "lidar_presence"]
    assert pres_on and pres_on[0]["data"]["present"] is True

    # Empty room after presence_hold_s (3.0 s) -> lidar_presence False
    evts_clear = proc.process(empty, ts=2005.0)
    pres_off = [e for e in evts_clear if e["type"] == "lidar_presence"]
    assert pres_off and pres_off[0]["data"]["present"] is False

    # Static obstacle in walkway (angles 5..14 deg at 1200 mm -> ~200 mm wide)
    obst_scan = _inject_object(empty, range(5, 15), 1200.0)
    evts_ob0 = proc.process(obst_scan, ts=2010.0)
    assert not any(e["type"] == "lidar_obstacle" for e in evts_ob0)

    evts_ob5 = proc.process(obst_scan, ts=2015.2)
    ob_emit = [e for e in evts_ob5 if e["type"] == "lidar_obstacle"]
    assert ob_emit and ob_emit[0]["data"]["zone"] == "walkway"
    assert ob_emit[0]["data"].get("cleared") is None

    # Removing obstacle emits cleared: True
    evts_ob_clr = proc.process(empty, ts=2016.0)
    ob_cleared = [e for e in evts_ob_clr if e["type"] == "lidar_obstacle"]
    assert ob_cleared and ob_cleared[0]["data"].get("cleared") is True


def test_generate_results_markdown_real_schemas_and_fail_status(tmp_path: Path) -> None:
    table_md, setup_md = generate_results_markdown(str(REPO_ROOT / "results"))

    # All 14 live board trials preserve NOT MEASURED (Jetson 10.11.58.25 offline)
    assert table_md.count(OFFLINE_TEXT) == 14
    assert OFFLINE_TEXT in setup_md

    # Real spill_cls_eval.json held_out_test + evening_light_domain_shift_test metrics
    assert "91.08%" in table_md
    assert "0.8833" in table_md
    assert "370" in table_md
    assert "88.11%" in table_md
    assert "0.8580" in table_md

    # Real PASS status derived from verify JSON schemas (never silent 'ok')
    assert "Spill ONNX Parity" in table_md and "status = `PASS`" in table_md
    assert "YOLOX-Nano ONNX Verify" in table_md
    assert "YuNet + SFace ONNX Verify" in table_md
    assert "Vosk / Piper / Gesture Assets" in table_md
    assert "status = `ok`" not in table_md

    # Verify FAIL detection when parity_passed is False
    (tmp_path / "spill_onnx_verify.json").write_text(
        json.dumps({"parity_passed": False, "max_abs_diff": 0.02, "test_samples_checked": 10}),
        encoding="utf-8",
    )
    fail_md, _ = generate_results_markdown(str(tmp_path))
    assert "status = `FAIL`" in fail_md


def test_build_deck_12_slides_fonts_claim_boundary_and_clean_copy(tmp_path: Path) -> None:
    pptx_path, _ = build_deck(root=REPO_ROOT, out_dir=tmp_path, convert_pdf=False)
    assert pptx_path.exists()

    # The .pptx is a build product and *.pptx is gitignored, so a fresh clone never has
    # deck/SAHAY_Stage3_Submission.pptx. Check the one we just built instead (review R-01).
    assert pptx_path.stat().st_size > 10_000
    committed_pdf = REPO_ROOT / "deck" / "SAHAY_Stage3_Submission.pdf"
    assert committed_pdf.exists() and committed_pdf.stat().st_size > 10_000

    prs = Presentation(str(pptx_path))
    assert len(prs.slides) == 12

    all_text_parts: List[str] = []
    for slide_idx, slide in enumerate(prs.slides, start=1):
        for shape in slide.shapes:
            if shape.has_text_frame:
                txt = shape.text_frame.text.strip()
                all_text_parts.append(txt)
                # Explicit chrome exemptions on slides 2-12:
                # 1) bottom page-number footer ("SAHAY (VK26-AU-HCI-0095) ... Slide X / 12")
                # 2) small top-right header badge (top < 0.5 in, left > 9.5 in)
                is_footer_chrome = txt.startswith("SAHAY (VK26-AU-HCI-0095)") and f"Slide {slide_idx} / 12" in txt
                is_badge_chrome = (shape.top.inches < 0.50 and shape.left.inches > 9.50)
                min_pt = 12.0 if (is_footer_chrome or is_badge_chrome) else 18.0

                for p in shape.text_frame.paragraphs:
                    if p.font.size is not None:
                        assert p.font.size.pt >= min_pt, (
                            f"Slide {slide_idx} text {p.text!r} has font {p.font.size.pt}pt < {min_pt}pt"
                        )
                    if p.font.name is not None:
                        assert p.font.name == FONT_FAMILY
                    for r in p.runs:
                        if r.font.size is not None:
                            assert r.font.size.pt >= min_pt, (
                                f"Slide {slide_idx} run {r.text!r} has font {r.font.size.pt}pt < {min_pt}pt"
                            )
                        if r.font.name is not None:
                            assert r.font.name == FONT_FAMILY

            if shape.has_table:
                for row in shape.table.rows:
                    for cell in row.cells:
                        all_text_parts.append(cell.text_frame.text.strip())
                        for p in cell.text_frame.paragraphs:
                            if p.font.size is not None:
                                assert p.font.size.pt >= 18.0
                            if p.font.name is not None:
                                assert p.font.name == FONT_FAMILY
                            for r in p.runs:
                                if r.font.size is not None:
                                    assert r.font.size.pt >= 18.0
                                if r.font.name is not None:
                                    assert r.font.name == FONT_FAMILY

    joined = "\n".join(all_text_parts)
    assert "VK26-AU-HCI-0095" in joined
    assert CLAIM_BOUNDARY_SENTENCE in joined
    assert "0 Errors, 0 Warnings" in joined
    assert "6 real public datasets" in joined
    assert not BANNED_RE.search(joined), f"Banned word found in deck text: {BANNED_RE.findall(joined)}"
