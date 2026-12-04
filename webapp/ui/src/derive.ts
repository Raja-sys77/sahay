// Turns raw runtime state into what a person should read. No numbers are invented here:
// everything shown is a value from the snapshot or the audit log.
import { tsOf, type AuditRow, type LiveState } from "./api";

export type Tone = "ok" | "warn" | "bad" | "muted";

export interface Mode { tone: Tone; title: string; detail: string; eyebrow: string }

const FAULT_WORDS: Record<string, string> = {
  no_frames: "The camera is not sending frames",
  init_failed: "A module failed to load",
  esp32_disconnect: "The ESP32 hub disconnected",
  fatal: "A fatal error stopped SAHAY",
};

export function failedChecks(s: LiveState): string[] {
  return Object.entries(s.brain?.boot_checks ?? {}).filter(([, c]) => !c.ok).map(([k]) => k);
}

export function mode(s: LiveState | undefined): Mode {
  if (!s || !s.live) {
    return { tone: "muted", eyebrow: "Offline", title: "SAHAY is not running", detail: s?.reason ? cap(s.reason) + "." : "Start it from System, or run board/runtime/main.py." };
  }
  const b = s.brain;
  if (!b) return { tone: "muted", eyebrow: "Connecting", title: "Waiting for the brain", detail: "" };
  const failed = failedChecks(s);
  if (b.safe_idle && b.safe_idle_cause === "booting") {
    const total = Object.keys(b.boot_checks).length + b.boot_pending.length;
    const done = Object.values(b.boot_checks).filter((c) => c.ok).length;
    return { tone: "warn", eyebrow: "Starting up", title: "Running start-up checks", detail: `${done} of ${total} checks passed. SAHAY stays safe and does nothing until all pass.` };
  }
  if (b.safe_idle) {
    const c = b.safe_idle_cause ?? "";
    let detail = c;
    if (failed.length && c !== "override_pressed") detail = `Start-up check failed: ${failed.map(pretty).join(", ")}. Fix the cause and restart SAHAY.`;
    else if (c === "override_pressed") detail = "STOP is pressed. Every permission is revoked and nothing can act until it is released.";
    else if (c.startsWith("watchdog_dead:")) detail = `${c.split(":")[1]} stopped responding. A restart is needed.`;
    else if (c.startsWith("self_test_failed:")) detail = `Start-up check failed: ${pretty(c.split(":")[1])}.`;
    else if (c.startsWith("fault:")) { const [, proc, what] = c.split(":"); detail = `${FAULT_WORDS[what] ?? pretty(what)} (${proc}).`; }
    return { tone: "bad", eyebrow: "Safe idle", title: "SAHAY has stopped acting", detail };
  }
  if (b.fsm === "PROMPTING") return { tone: "warn", eyebrow: "Waiting for an answer", title: "Asking the resident", detail: b.prompt ?? "" };
  return { tone: "ok", eyebrow: `Active · ${s.profile ?? ""} profile`, title: "Watching the room", detail: "SAHAY is running normally. Tier 1 actions always wait for a spoken yes or a thumbs-up." };
}

export function pretty(s: string): string { return s.replace(/_/g, " "); }
export function cap(s: string): string { return s ? s[0].toUpperCase() + s.slice(1) : s; }

export function clock(t: number | undefined): string {
  if (!t) return "--:--:--";
  return new Date(t * 1000).toLocaleTimeString([], { hour12: false });
}
export function ago(now: number, t: number | undefined): string {
  if (!t) return "never";
  const d = Math.max(0, now - t);
  if (d < 2) return "just now";
  if (d < 60) return `${Math.round(d)} s ago`;
  if (d < 3600) return `${Math.round(d / 60)} min ago`;
  return `${Math.round(d / 3600)} h ago`;
}

// ------------------------------------------------------------------ audit rows
export type AuditKind = "decision" | "safety" | "operator" | "boot" | "device" | "other";
export interface AuditView { kind: AuditKind; tone: "green" | "orange" | "red" | "blue" | ""; title: string; outcome: string; detail: string; t: number }

export function auditKind(r: AuditRow): AuditKind {
  const e = String(r.event ?? "");
  if (e === "operator_request") return "operator";
  if (e.startsWith("boot") || e === "bad_self_test") return "boot";
  if (e === "io_executed" || e === "io_not_executed") return "device";
  if (r.action === "enter_safe_idle" || r.action === "safe_idle_cleared" || e === "brain_stall") return "safety";
  if (r.action) return "decision";
  return "other";
}

export function auditView(r: AuditRow): AuditView {
  const t = tsOf(r.ts);
  const e = String(r.event ?? "");
  const kind = auditKind(r);
  const s = (k: string) => (r[k] == null ? "" : String(r[k]));
  if (e === "operator_request") {
    const what = r.action === "command" ? `Command “${s("text")}” from the web app` : `${cap(s("action"))} from the web app`;
    return { kind, t, tone: r.accepted ? "blue" : "red", title: what, outcome: r.accepted ? "accepted" : "rejected",
      detail: r.accepted ? (r.intent ? `→ ${pretty(s("intent"))} ${JSON.stringify(r.slots ?? {})}` : "") : s("reason") };
  }
  if (e === "boot_check") return { kind, t, tone: r.ok ? "green" : "red", title: `Start-up check: ${pretty(s("check"))}`, outcome: r.ok ? "pass" : "fail", detail: `${s("proc")} · ${s("detail")}` };
  if (e === "boot_check_skipped") return { kind, t, tone: "orange", title: `Start-up check: ${pretty(s("check"))}`, outcome: "skipped", detail: s("reason") };
  if (e === "boot_waiting") return { kind, t, tone: "orange", title: "Still starting", outcome: "waiting", detail: `pending: ${((r.pending as string[]) ?? []).join(", ")}` };
  if (e === "io_executed") return { kind, t, tone: "green", title: `Device carried out ${s("cmd")}`, outcome: "executed", detail: `command #${s("cmd_id")}` };
  if (e === "io_not_executed") return { kind, t, tone: "orange", title: `Device did not carry out ${s("cmd")}`, outcome: "not executed", detail: s("result") };
  if (e === "brain_stall") return { kind, t, tone: "orange", title: "Decision loop stalled", outcome: `${s("seconds")} s`, detail: "Watchdog waited for queued heartbeats" };
  if (e === "operator_request" || e) return { kind, t, tone: "", title: cap(pretty(e)), outcome: "", detail: "" };
  const outcome = s("outcome");
  const tone: AuditView["tone"] = ({ confirmed: "green", silent_tier2: "green", announced_tier3: "green", cleared: "green", blocked: "red", cancelled: "orange", declined: "orange", abandoned: "orange" } as Record<string, AuditView["tone"]>)[outcome] ?? "";
  const bits = [r.zone ? `zone ${s("zone")}` : "", r.tier != null ? `Tier ${s("tier")}` : "", r.confirmed_by && r.confirmed_by !== "none" ? `confirmed by ${s("confirmed_by")}` : "", s("result")].filter(Boolean);
  const titles: Record<string, string> = { enter_safe_idle: "Entered safe idle", safe_idle_cleared: "Left safe idle", lamp_on: "Lamp on", lamp_off: "Lamp off", ir_send: "AC command", announce: "Announcement" };
  return { kind, t, tone, title: titles[s("action")] ?? cap(pretty(s("action"))), outcome: pretty(outcome), detail: bits.join(" · ") };
}
