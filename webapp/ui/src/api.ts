// Types and transport for the SAHAY web app. Everything comes from webapp/server.py.

export interface Heartbeat { at: number; loop_hz: number | null }
export interface BootCheck { ok: boolean; proc: string; detail: string }
export interface BrainView {
  safe_idle: boolean;
  safe_idle_cause: string | null;
  fsm: string;
  prompt: string | null;
  tier: number | null;
  reprompts: number;
  boot_checks: Record<string, BootCheck>;
  boot_pending: string[];
}
export interface Persons { at: number; count: number; boxes: number[][]; zone: string | null }
export interface Face { at: number; label: string; name?: string | null; score?: number; zone?: string | null; checks?: number }
export interface Hazard { at: number; hazard_id: string; zone: string | null; kind: string; area_cm2?: number; bbox: number[]; conf?: number | null }
export interface Heard { at: number; type: "voice_command" | "confirm_input"; source?: string; text?: string; intent?: string; slots?: Record<string, unknown>; channel?: string; value?: string; conf?: number }
export interface Said { at: number; text: string }
export interface DeviceCommand { at: number; type: string; [k: string]: unknown }
export interface Fault { at: number; proc: string; what: string; detail?: string }

export interface LiveState {
  live: boolean;
  reason?: string;
  now: number;
  running?: boolean;
  profile?: string;
  brain?: BrainView;
  persons?: Persons | null;
  face?: Face | null;
  hazards?: Hazard[];
  latest?: Record<string, Record<string, unknown>>;
  processes?: Record<string, Heartbeat>;
  heard?: Heard[];
  said?: Said[];
  commands?: DeviceCommand[];
  faults?: Fault[];
}
export interface LidarView {
  at: number; stale: boolean; bins_mm: (number | null)[]; reference_mm: (number | null)[] | null;
  range_mm: number; clusters: { x_mm: number; y_mm: number; width_mm: number }[];
  present: boolean; sectors_deg: Record<string, [number, number]>; model: string;
}
export interface Board { platform?: string; temp_c_max?: number; ram_used_mb?: number; ram_total_mb?: number; load_1m?: number; cpus?: number }
export interface RuntimeStatus {
  managed: boolean; running: boolean; pid?: number; exit_code?: number | null; started_at?: number;
  command?: string; options?: Record<string, unknown>; log?: string[];
}
export type AuditRow = Record<string, unknown> & { ts?: number | string; event?: string; action?: string };
export interface Snapshot { state: LiveState; lidar: LidarView | null; board: Board; runtime: RuntimeStatus; audit?: AuditRow[] }
export interface Person { id: string; name: string; role: string; consented_on?: string; has_embedding: boolean }
export interface AppInfo { platform: string; git_commit: string; profile_default: string; wake: string[]; phrases: string[] }
export interface ConfigView { [section: string]: Record<string, unknown> }

const TOKEN = (document.querySelector('meta[name="sahay-token"]') as HTMLMetaElement | null)?.content ?? "";

export async function getJSON<T>(path: string): Promise<T> {
  const res = await fetch(path, { cache: "no-store" });
  if (!res.ok) throw new Error(`${path}: ${res.status}`);
  return (await res.json()) as T;
}

export async function post<T = Record<string, unknown>>(path: string, body: unknown = {}): Promise<T & { ok: boolean; note?: string }> {
  const res = await fetch(path, {
    method: "POST",
    headers: { "Content-Type": "application/json", "X-Sahay-Token": TOKEN },
    body: JSON.stringify(body),
  });
  let data: Record<string, unknown> = {};
  try { data = await res.json(); } catch { /* empty body */ }
  if (!res.ok || data.ok === false) throw new Error(String(data.error ?? `request failed (${res.status})`));
  return data as T & { ok: boolean; note?: string };
}

export const control = {
  stop: () => post("/api/control", { action: "stop" }),
  resume: () => post("/api/control", { action: "resume" }),
  command: (text: string) => post("/api/control", { action: "command", text }),
};

export const runtime = {
  start: (opts: Record<string, unknown>) => post<RuntimeStatus>("/api/runtime/start", opts),
  stop: () => post<RuntimeStatus>("/api/runtime/stop"),
};

export function tsOf(v: unknown): number {
  if (typeof v === "number") return v;
  if (typeof v === "string") { const t = Date.parse(v); return Number.isNaN(t) ? 0 : t / 1000; }
  return 0;
}
