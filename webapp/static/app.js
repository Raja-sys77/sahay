/* SAHAY web app. Plain JavaScript, no build step, no network beyond this server. */
"use strict";

const TOKEN = document.querySelector('meta[name="sahay-token"]').content;
const PROCS = ["p_capture", "p_vision", "p_gesture", "p_audio", "p_io", "p_brain"];
const $ = (id) => document.getElementById(id);
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const hhmmss = (t) => (t ? new Date(t * 1000).toLocaleTimeString([], { hour12: false }) : "--:--:--");
const parseTs = (v) => (typeof v === "number" ? v : v ? Date.parse(v) / 1000 : 0);

let last = null;
let auditRows = [];
let auditFilter = "all";

/* ------------------------------------------------------------------ tabs */
document.querySelectorAll(".tab").forEach((btn) =>
  btn.addEventListener("click", () => {
    document.querySelectorAll(".tab").forEach((b) => b.classList.toggle("is-active", b === btn));
    document.querySelectorAll(".view").forEach((v) => v.classList.toggle("is-active", v.id === "view-" + btn.dataset.tab));
    if (btn.dataset.tab === "system") refreshRuntime();
    if (btn.dataset.tab === "live") drawLidar(last && last.lidar);
  })
);

/* ------------------------------------------------------------------ API */
async function post(path, body) {
  const res = await fetch(path, {
    method: "POST",
    headers: { "Content-Type": "application/json", "X-Sahay-Token": TOKEN },
    body: JSON.stringify(body || {}),
  });
  let data = {};
  try { data = await res.json(); } catch (_) { /* keep empty */ }
  if (!res.ok || data.ok === false) throw new Error(data.error || `request failed (${res.status})`);
  return data;
}

function banner(text, bad) {
  const el = $("banner");
  if (!text) { el.hidden = true; return; }
  el.textContent = text;
  el.classList.toggle("is-bad", !!bad);
  el.hidden = false;
}

/* ------------------------------------------------------------------ stream */
function connect() {
  const es = new EventSource("/api/stream");
  const link = $("link");
  es.onopen = () => { link.className = "link is-up"; $("link-text").textContent = "connected"; };
  es.onerror = () => { link.className = "link is-down"; $("link-text").textContent = "reconnecting"; };
  const handle = (ev) => {
    try { render(JSON.parse(ev.data)); } catch (e) { console.error(e); }
  };
  es.addEventListener("state", handle);
  es.addEventListener("full", handle);
}

/* ------------------------------------------------------------------ render */
function render(body) {
  last = body;
  const s = body.state || {};
  renderMode(s);
  renderStrip(s, body);
  renderPrompt(s);
  renderTalk(s);
  drawLidar(body.lidar);
  renderSystem(s, body);
  if (body.audit) { auditRows = body.audit; renderAudit(); }
  if (body.runtime) renderRuntimeStatus(body.runtime);
}

function setMode(label, detail, tone) {
  $("mode").dataset.tone = tone;
  $("mode-label").textContent = label;
  $("mode-detail").textContent = detail || "";
}

const FAULT_WORDS = { no_frames: "camera sends no frames", init_failed: "a module failed to load", esp32_disconnect: "ESP32 hub disconnected", fatal: "fatal error" };

function causeText(cause, brain) {
  const failed = Object.entries((brain && brain.boot_checks) || {}).filter(([, v]) => !v.ok).map(([k]) => k);
  if (failed.length && cause !== "override_pressed") return `boot check failed: ${failed.join(", ")}; restart needed`;
  if (!cause) return "";
  if (cause === "override_pressed") return "STOP pressed";
  if (cause.startsWith("watchdog_dead:")) return `process stopped responding (${cause.split(":")[1]}); restart needed`;
  if (cause.startsWith("self_test_failed:")) return `boot check failed: ${cause.split(":")[1]}`;
  if (cause.startsWith("fault:")) { const p = cause.split(":"); return `${FAULT_WORDS[p[2]] || p[2]} (${p[1]})`; }
  return cause;
}

function renderMode(s) {
  const b = s.brain || {};
  if (!s.live) {
    setMode("Offline", s.reason || "runtime not running", "muted");
  } else if (b.safe_idle && b.safe_idle_cause === "booting") {
    const total = Object.keys(b.boot_checks || {}).length + (b.boot_pending || []).length;
    const done = Object.values(b.boot_checks || {}).filter((c) => c.ok).length;
    setMode("Starting", `boot checks ${done}/${total}`, "warn");
  } else if (b.safe_idle) {
    setMode("SAFE-IDLE", causeText(b.safe_idle_cause, b), "bad");
  } else {
    setMode("Active", `${s.profile || ""} profile`, "ok");
  }
  $("btn-resume").disabled = !(s.live && b.safe_idle && b.safe_idle_cause === "override_pressed");
}

function stat(id, text, cls) {
  const el = $(id);
  el.textContent = text;
  el.className = "stat-v" + (cls ? " is-" + cls : "");
}

function renderStrip(s, body) {
  const now = s.now || Date.now() / 1000;
  const p = s.persons;
  if (!s.live) {
    ["s-people", "s-face", "s-hazards", "s-lidar", "s-fsm"].forEach((id) => stat(id, "-"));
  } else {
    const n = p && now - p.at < 6 ? p.count || 0 : 0;
    stat("s-people", n ? `${n} in view${p.zone ? " · " + p.zone : ""}` : "none in view");
    const f = s.face;
    stat("s-face", f ? `${f.name || f.label}${f.score != null ? " · " + Number(f.score).toFixed(2) : ""}` : "-",
      f && f.label === "unknown" ? "warn" : null);
    const hz = s.hazards || [];
    stat("s-hazards", hz.length ? `${hz.length} · ${hz.map((h) => h.zone || "no zone").join(", ")}` : "none", hz.length ? "bad" : null);
    const l = body.lidar;
    stat("s-lidar", !l ? "off" : l.stale ? "no recent scan" : l.present ? "person present" : "clear", l && l.present ? "warn" : null);
    const fsm = (s.brain || {}).fsm || "-";
    stat("s-fsm", { IDLE: "idle", PROMPTING: "waiting for answer", ACTUATING: "acting", CONFIRMED: "confirmed", DECLINED: "declined", ABANDONED: "no answer", CANCELLED: "cancelled" }[fsm] || fsm,
      fsm === "PROMPTING" ? "warn" : null);
  }
  const bd = body.board || {};
  const parts = [];
  if (bd.temp_c_max != null) parts.push(`${bd.temp_c_max} °C`);
  if (bd.ram_used_mb != null) parts.push(`${(bd.ram_used_mb / 1024).toFixed(1)}/${(bd.ram_total_mb / 1024).toFixed(1)} GB`);
  stat("s-board", parts.join(" · ") || "-", bd.temp_c_max > 80 ? "bad" : null);
}

function renderPrompt(s) {
  const b = s.brain || {};
  const card = $("prompt-card");
  const asking = s.live && b.prompt && b.fsm === "PROMPTING";
  card.classList.toggle("is-asking", !!asking);
  const txt = $("p-text");
  if (s.live && b.prompt) {
    txt.textContent = `“${b.prompt}”`;
    txt.classList.remove("is-idle");
    $("p-tier").textContent = `Tier ${b.tier}`;
    $("p-meta").innerHTML = [
      `<span class="pill ${asking ? "warn" : ""}">${esc(b.fsm.toLowerCase())}</span>`,
      `<span class="pill">re-prompts: ${b.reprompts || 0}</span>`,
    ].join("");
  } else {
    txt.textContent = s.live ? "No question pending." : "SAHAY is not running.";
    txt.classList.add("is-idle");
    $("p-tier").textContent = "";
    $("p-meta").innerHTML = "";
  }
}

function renderTalk(s) {
  const items = [];
  (s.said || []).forEach((x) => items.push({ at: x.at, kind: "said", who: "SAHAY said", text: x.text }));
  (s.heard || []).forEach((x) => {
    const how = x.source === "dashboard" ? "typed" : x.channel || "voice";
    if (x.type === "confirm_input") {
      items.push({ at: x.at, kind: "heard", who: `Answer · ${how}`, text: `${x.value}${x.conf != null ? `  (${Number(x.conf).toFixed(2)})` : ""}` });
    } else {
      items.push({ at: x.at, kind: "heard", who: `Command · ${how}`, text: `${x.text}  →  ${x.intent}` });
    }
  });
  items.sort((a, b) => a.at - b.at);
  const ol = $("talk");
  if (!items.length) { ol.innerHTML = '<li class="empty">Nothing heard or said yet.</li>'; return; }
  const html = items.slice(-30).map((i) =>
    `<li><span class="t">${hhmmss(i.at)}</span><div class="bubble ${i.kind}"><span class="who">${esc(i.who)}</span>${esc(i.text)}</div></li>`).join("");
  if (ol.dataset.sig !== html) {
    const atBottom = ol.scrollTop + ol.clientHeight >= ol.scrollHeight - 8;
    ol.innerHTML = html;
    ol.dataset.sig = html;
    if (atBottom) ol.scrollTop = ol.scrollHeight;
  }
}

/* ------------------------------------------------------------------ LiDAR */
function drawLidar(view) {
  const cv = $("lidar");
  const ctx = cv.getContext("2d");
  const W = cv.width, H = cv.height, cx = W / 2, cy = H / 2;
  ctx.clearRect(0, 0, W, H);
  const tag = $("l-tag");
  if (!view) {
    tag.textContent = "no data"; tag.className = "tag";
    ctx.fillStyle = "#5d6672"; ctx.font = "14px system-ui"; ctx.textAlign = "center";
    ctx.fillText("No LiDAR data (not connected or --no-lidar)", cx, cy);
    return;
  }
  tag.textContent = view.stale ? "stale" : view.present ? "person present" : "clear";
  tag.className = "tag " + (view.stale ? "is-warn" : view.present ? "is-warn" : "is-ok");
  const range = view.range_mm || 4000;
  const scale = (W / 2 - 18) / range;
  const toXY = (deg, d) => {
    const r = (deg * Math.PI) / 180;
    // device frame: 0 deg straight ahead (up on screen), angles clockwise seen from above
    return [cx + d * Math.sin(r) * scale, cy - d * Math.cos(r) * scale];
  };
  // walkway sectors
  Object.entries(view.sectors_deg || {}).forEach(([name, [a, b]]) => {
    let end = b < a ? b + 360 : b;
    ctx.beginPath(); ctx.moveTo(cx, cy);
    for (let d = a; d <= end; d += 2) { const [x, y] = toXY(d, range); ctx.lineTo(x, y); }
    ctx.closePath(); ctx.fillStyle = "rgba(79,179,191,0.10)"; ctx.fill();
    const [lx, ly] = toXY((a + end) / 2, range * 0.82);
    ctx.fillStyle = "rgba(79,179,191,0.8)"; ctx.font = "12px system-ui"; ctx.textAlign = "center"; ctx.fillText(name, lx, ly);
  });
  // range rings every metre
  ctx.strokeStyle = "#232a33"; ctx.fillStyle = "#5d6672"; ctx.font = "11px system-ui"; ctx.textAlign = "left";
  for (let m = 1000; m <= range; m += 1000) {
    ctx.beginPath(); ctx.arc(cx, cy, m * scale, 0, 2 * Math.PI); ctx.stroke();
    ctx.fillText(`${m / 1000} m`, cx + 4, cy - m * scale + 12);
  }
  ctx.beginPath(); ctx.moveTo(cx, cy - range * scale); ctx.lineTo(cx, cy + range * scale); ctx.moveTo(cx - range * scale, cy); ctx.lineTo(cx + range * scale, cy); ctx.stroke();
  const dots = (bins, color, size) => {
    if (!bins) return;
    ctx.fillStyle = color;
    bins.forEach((d, i) => { if (d == null || d > range) return; const [x, y] = toXY(i + 0.5, d); ctx.fillRect(x - size / 2, y - size / 2, size, size); });
  };
  dots(view.reference_mm, "#3a4452", 3);
  dots(view.bins_mm, view.stale ? "#5d6672" : "#4fb3bf", 3);
  (view.clusters || []).forEach((c) => {
    // cluster xy comes from board/io/lidar.py: x = d cos(a), y = d sin(a)
    const deg = (Math.atan2(c.y_mm, c.x_mm) * 180) / Math.PI;
    const d = Math.hypot(c.x_mm, c.y_mm);
    const [x, y] = toXY(deg, d);
    ctx.beginPath(); ctx.arc(x, y, Math.max(6, (c.width_mm / 2) * scale), 0, 2 * Math.PI);
    ctx.strokeStyle = "#e2b34a"; ctx.lineWidth = 2; ctx.stroke(); ctx.lineWidth = 1;
  });
  // the device
  ctx.fillStyle = "#e6e9ee"; ctx.beginPath(); ctx.arc(cx, cy, 5, 0, 2 * Math.PI); ctx.fill();
  ctx.fillStyle = "#8b95a3"; ctx.textAlign = "center"; ctx.fillText("SAHAY", cx, cy + 18);
}

/* ------------------------------------------------------------------ activity */
function auditKind(r) {
  const e = r.event || "";
  if (e === "operator_request") return "operator";
  if (e.startsWith("boot") || e === "bad_self_test") return "boot";
  if (["enter_safe_idle", "safe_idle_cleared"].includes(r.action) || ["brain_stall", "io_not_executed"].includes(e)) return "safety";
  if (r.action) return "decision";
  return "other";
}

function auditView(r) {
  const e = r.event;
  if (e === "operator_request") {
    const what = r.action === "command" ? `web app command “${r.text}”` : `web app ${r.action || "request"}`;
    return [what, r.accepted ? ["ok", "accepted"] : ["bad", "rejected"], r.accepted ? (r.intent ? `→ ${r.intent} ${JSON.stringify(r.slots || {})}` : "") : r.reason];
  }
  if (e === "boot_check") return [`boot check ${r.check}`, r.ok ? ["ok", "pass"] : ["bad", "fail"], `${r.proc}: ${r.detail || ""}`];
  if (e === "boot_check_skipped") return [`boot check ${r.check}`, ["warn", "skipped"], r.reason];
  if (e === "boot_waiting") return ["still starting", ["warn", "waiting"], `pending: ${(r.pending || []).join(", ")}`];
  if (e === "io_not_executed") return [`device command ${r.cmd}`, ["warn", "not executed"], r.result];
  if (e === "brain_stall") return ["decision loop stalled", ["warn", `${r.seconds} s`], "watchdog waited for queued heartbeats"];
  if (e) return [e, ["", ""], JSON.stringify(r).slice(0, 160)];
  const tone = { confirmed: "ok", silent_tier2: "ok", announced: "ok", cleared: "ok", blocked: "bad", cancelled: "warn", declined: "warn", abandoned: "warn" }[r.outcome] || "";
  const detail = [r.zone && `zone ${r.zone}`, r.tier != null && `tier ${r.tier}`, r.confirmed_by && r.confirmed_by !== "none" && `by ${r.confirmed_by}`,
    r.executed === false && r.outcome === "confirmed" ? "NOT executed" : null, r.result && `result: ${r.result}`].filter(Boolean).join(" · ");
  return [String(r.action || "").replace(/_/g, " "), [tone, r.outcome || ""], detail];
}

function renderAudit() {
  const rows = auditRows.filter((r) => auditFilter === "all" || auditKind(r) === auditFilter).slice().reverse();
  const tb = document.querySelector("#audit tbody");
  if (!rows.length) { tb.innerHTML = '<tr><td colspan="4" class="empty">No matching records.</td></tr>'; return; }
  tb.innerHTML = rows.map((r) => {
    const [what, [tone, outcome], detail] = auditView(r);
    return `<tr><td class="mono">${hhmmss(parseTs(r.ts))}</td><td>${esc(what)}</td><td>${outcome ? `<span class="pill ${tone}">${esc(outcome)}</span>` : ""}</td><td>${esc(detail || "")}</td></tr>`;
  }).join("");
}

$("filters").addEventListener("click", (ev) => {
  const btn = ev.target.closest(".chip");
  if (!btn) return;
  auditFilter = btn.dataset.filter;
  document.querySelectorAll("#filters .chip").forEach((b) => b.classList.toggle("is-active", b === btn));
  renderAudit();
});

/* ------------------------------------------------------------------ system */
function renderSystem(s, body) {
  const now = s.now || Date.now() / 1000;
  const procs = s.processes || {};
  const names = PROCS.filter((p) => p !== "p_brain" || procs[p]).concat(Object.keys(procs).filter((p) => !PROCS.includes(p)));
  let healthy = 0;
  $("procs").querySelector("tbody").innerHTML = names.map((n) => {
    const p = procs[n];
    if (!s.live || !p) return `<tr><td>${n}</td><td><span class="pill">${s.live ? "no heartbeat" : "-"}</span></td><td>-</td><td>-</td></tr>`;
    const age = now - p.at;
    const ok = age < 3;
    if (ok) healthy += 1;
    return `<tr><td>${n}</td><td><span class="pill ${ok ? "ok" : "bad"}">${ok ? "alive" : "silent"}</span></td><td>${p.loop_hz != null ? Number(p.loop_hz).toFixed(1) + " Hz" : "-"}</td><td>${age.toFixed(1)} s ago</td></tr>`;
  }).join("");
  $("proc-tag").textContent = s.live ? `${healthy} alive` : "";

  const b = s.brain || {};
  const checks = Object.entries(b.boot_checks || {}).map(([k, v]) => `<li><span>${esc(k)}</span><span class="pill ${v.ok ? "ok" : "bad"}" title="${esc(v.detail)}">${v.ok ? "pass" : "fail"}</span></li>`)
    .concat((b.boot_pending || []).map((k) => `<li><span>${esc(k)}</span><span class="pill warn">pending</span></li>`));
  $("checks").innerHTML = s.live && checks.length ? checks.join("") : '<li class="empty">Not started.</li>';

  const bd = body.board || {};
  $("board-tag").textContent = bd.platform || "";
  const kv = [["Platform", bd.platform], ["Max temperature", bd.temp_c_max != null ? `${bd.temp_c_max} °C` : null],
    ["Memory", bd.ram_used_mb != null ? `${bd.ram_used_mb} / ${bd.ram_total_mb} MB` : null], ["Load (1 min)", bd.load_1m != null ? `${bd.load_1m} on ${bd.cpus} cores` : null]];
  $("board").innerHTML = kv.filter(([, v]) => v != null).map(([k, v]) => `<dt>${k}</dt><dd>${esc(v)}</dd>`).join("");

  // Identical consecutive entries (e.g. "lamp not executed" on every SAFE-IDLE entry) are shown once with a count.
  const list = (id, rows, fmt) => {
    const groups = [];
    rows.forEach((r) => {
      const key = JSON.stringify(Object.fromEntries(Object.entries(r).filter(([k]) => k !== "at")));
      const g = groups[groups.length - 1];
      if (g && g.key === key) { g.n += 1; g.row = r; } else groups.push({ key, n: 1, row: r });
    });
    $(id).innerHTML = groups.length
      ? groups.slice(-12).reverse().map((g) => fmt(g.row) .replace(/<\/li>$/, g.n > 1 ? ` <span class="pill">×${g.n}</span></li>` : "</li>")).join("")
      : '<li class="empty">None.</li>';
  };
  list("faults", s.faults || [], (f) => `<li><span class="t">${hhmmss(f.at)}</span>${esc(f.proc)}: ${esc(f.what)}${f.detail ? " · " + esc(f.detail) : ""}</li>`);
  list("devcmds", s.commands || [], (c) => `<li><span class="t">${hhmmss(c.at)}</span>${esc(c.type)} ${esc(JSON.stringify(Object.fromEntries(Object.entries(c).filter(([k]) => !["at", "type"].includes(k)))))}</li>`);
}

/* ------------------------------------------------------------------ runtime control */
function renderRuntimeStatus(rt) {
  const live = last && last.state && last.state.live;
  const tag = $("rt-tag");
  if (rt.running) { tag.textContent = `running · pid ${rt.pid}`; tag.className = "tag is-ok"; }
  else if (live) { tag.textContent = "running (started elsewhere)"; tag.className = "tag is-warn"; }
  else { tag.textContent = rt.exit_code != null ? `stopped · exit ${rt.exit_code}` : "stopped"; tag.className = "tag"; }
  $("rt-start").disabled = !!(rt.running || live);
  $("rt-stop").disabled = !rt.running;
  $("rt-cmd").textContent = rt.command ? "python " + rt.command : "";
}

async function refreshRuntime() {
  try {
    const r = await fetch("/api/runtime");
    const rt = await r.json();
    renderRuntimeStatus(rt);
    if (rt.log && rt.log.length) {
      const el = $("rt-log");
      const atBottom = el.scrollTop + el.clientHeight >= el.scrollHeight - 8;
      el.textContent = rt.log.join("\n");
      if (atBottom) el.scrollTop = el.scrollHeight;
    }
  } catch (_) { /* stream shows the connection state */ }
}
setInterval(() => { if ($("view-system").classList.contains("is-active")) refreshRuntime(); }, 2000);

const rtForm = $("rt-form");
rtForm.source.addEventListener("change", () => { rtForm.querySelector(".rt-path").hidden = rtForm.source.value !== "file"; });
rtForm.addEventListener("submit", async (ev) => {
  ev.preventDefault();
  const f = rtForm;
  const body = { profile: f.profile.value, source: f.source.value, path: f.path.value.trim(), no_esp32: f.no_esp32.checked, no_lidar: f.no_lidar.checked, no_gesture: f.no_gesture.checked };
  try { await post("/api/runtime/start", body); banner(""); refreshRuntime(); }
  catch (e) { banner(`Could not start SAHAY: ${e.message}`, true); }
});
$("rt-stop").addEventListener("click", async () => {
  $("rt-stop").disabled = true;
  try { await post("/api/runtime/stop"); refreshRuntime(); }
  catch (e) { banner(`Could not stop SAHAY: ${e.message}`, true); }
});

/* ------------------------------------------------------------------ controls */
$("btn-stop").addEventListener("click", async () => {
  try {
    const r = await post("/api/control", { action: "stop" });
    banner(r.note ? `STOP queued: ${r.note}` : "STOP sent: SAHAY goes to SAFE-IDLE and revokes every permission.", false);
  } catch (e) { banner(`STOP failed: ${e.message}`, true); }
});
$("btn-resume").addEventListener("click", async () => {
  if (!confirm("Release STOP? SAHAY resumes after its stable period if nothing else is wrong.")) return;
  try { await post("/api/control", { action: "resume" }); banner(""); }
  catch (e) { banner(`Resume failed: ${e.message}`, true); }
});

function cmdResult(text, tone) {
  const el = $("cmd-result");
  el.textContent = text;
  el.className = "hint" + (tone ? " is-" + tone : "");
}
$("cmd-form").addEventListener("submit", async (ev) => {
  ev.preventDefault();
  const text = $("cmd-input").value.trim();
  if (!text) return;
  $("cmd-input").value = "";  // clear at once so the next command never joins this one
  try {
    const r = await post("/api/control", { action: "command", text });
    cmdResult(r.note ? `Queued, but ${r.note}.` : `Sent “${text}”. The decision appears in the conversation and activity log.`, r.note ? "warn" : "ok");
  } catch (e) { $("cmd-input").value = text; cmdResult(e.message, "bad"); }
});

async function loadCommands() {
  try {
    const c = await (await fetch("/api/commands")).json();
    $("chips").innerHTML = (c.phrases || []).map((p) => `<button type="button" class="chip">${esc(p)}</button>`).join("");
    if (c.wake && c.wake.length) $("wake").textContent = c.wake[0];
  } catch (_) { /* chips are optional */ }
}
$("chips").addEventListener("click", (ev) => {
  const chip = ev.target.closest(".chip");
  if (!chip) return;
  $("cmd-input").value = chip.textContent.replace(/\{[^}]+\}/, "24");
  $("cmd-input").focus();
});

/* ------------------------------------------------------------------ camera reconnect */
$("video").addEventListener("error", () => setTimeout(() => { $("video").src = "/video?t=" + Date.now(); }, 2000));

loadCommands();
drawLidar(null);
connect();
