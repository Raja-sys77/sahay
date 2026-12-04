import { useEffect, useRef, useState } from "react";
import { Cpu, HardDrive, ListChecks, Play, Square, Terminal, TriangleAlert } from "lucide-react";
import { getJSON, runtime as rt, type Fault, type RuntimeStatus, type Snapshot } from "../api";
import { clock, pretty } from "../derive";
import type { History } from "../store";
import { useToast } from "../components/overlays";
import { Badge, Card, Dot, Empty, Sparkline, Switch } from "../components/ui";

const PROCS = ["p_capture", "p_vision", "p_gesture", "p_audio", "p_io"];
const PROC_INFO: Record<string, string> = {
  p_capture: "camera + microphone", p_vision: "people, faces, floor", p_gesture: "thumbs-up / open palm",
  p_audio: "speech in and out", p_io: "LiDAR, device link",
};

function group<T extends { at: number }>(rows: T[]): { row: T; n: number }[] {
  const out: { row: T; n: number; key: string }[] = [];
  for (const r of rows) {
    const key = JSON.stringify({ ...r, at: 0 });
    const last = out[out.length - 1];
    if (last && last.key === key) { last.n += 1; last.row = r; } else out.push({ row: r, n: 1, key });
  }
  return out.slice(-14).reverse();
}

export function SystemPage({ snap, history }: { snap: Snapshot | null; history: History }) {
  const toast = useToast();
  const s = snap?.state ?? { live: false, now: Date.now() / 1000 };
  const [status, setStatus] = useState<RuntimeStatus | null>(null);
  const [busy, setBusy] = useState(false);
  const [opts, setOpts] = useState({ profile: "demo", source: "camera", path: "", no_esp32: true, no_lidar: true, no_gesture: false, person_backend: "", audio_path: "", loop_file: false });
  const logRef = useRef<HTMLPreElement>(null);

  useEffect(() => {
    let alive = true;
    const tick = () => getJSON<RuntimeStatus>("/api/runtime").then((r) => alive && setStatus(r)).catch(() => undefined);
    tick();
    const id = window.setInterval(tick, 1500);
    return () => { alive = false; window.clearInterval(id); };
  }, []);
  useEffect(() => { const el = logRef.current; if (el) el.scrollTop = el.scrollHeight; }, [status?.log?.length]);

  const externallyRunning = s.live && !status?.running;
  async function start() {
    setBusy(true);
    try {
      const body: Record<string, unknown> = { ...opts };
      if (!opts.person_backend) delete body.person_backend;
      if (!opts.audio_path) delete body.audio_path;
      await rt.start(body);
      toast("ok", "Starting SAHAY. Start-up checks take a few seconds.");
    } catch (e) { toast("error", (e as Error).message); }
    setBusy(false);
  }
  async function stop() {
    setBusy(true);
    try { await rt.stop(); toast("ok", "SAHAY stopped cleanly."); } catch (e) { toast("error", (e as Error).message); }
    setBusy(false);
  }

  const procs = s.processes ?? {};
  const b = s.brain;
  const checks = [
    ...Object.entries(b?.boot_checks ?? {}).map(([k, v]) => ({ k, ok: v.ok as boolean | null, detail: `${v.proc}: ${v.detail}` })),
    ...(b?.boot_pending ?? []).map((k) => ({ k, ok: null as boolean | null, detail: "pending" })),
  ];
  const board = snap?.board ?? {};
  const set = <K extends keyof typeof opts>(k: K, v: (typeof opts)[K]) => setOpts((o) => ({ ...o, [k]: v }));

  return (
    <div className="stack">
      <div className="grid g-main">
        <Card title="Runtime" icon={<Terminal size={16} />}
          actions={status?.running ? <Badge tone="green"><Dot tone="green" pulse />running · pid {status.pid}</Badge>
            : externallyRunning ? <Badge tone="orange">running (started elsewhere)</Badge>
            : <Badge>{status?.exit_code != null ? `stopped · exit ${status.exit_code}` : "stopped"}</Badge>}>
          <div className="grid g-2" style={{ gap: 14 }}>
            <label className="field">Profile
              <select className="select" value={opts.profile} onChange={(e) => set("profile", e.target.value)}>
                <option value="demo">demo</option><option value="prod">prod</option>
              </select>
            </label>
            <label className="field">Camera
              <select className="select" value={opts.source} onChange={(e) => set("source", e.target.value)}>
                <option value="camera">live camera</option><option value="file">recorded file</option>
              </select>
            </label>
            {opts.source === "file" && <label className="field" style={{ gridColumn: "1 / -1" }}>Video or image in the checkout
              <input className="input" value={opts.path} onChange={(e) => set("path", e.target.value)} placeholder="docs/private/test_media/vtest.avi" /></label>}
            <label className="field">Person detector
              <select className="select" value={opts.person_backend} onChange={(e) => set("person_backend", e.target.value)}>
                <option value="">from config (TensorRT on the Jetson)</option><option value="onnxruntime">ONNX Runtime (PC, logged)</option>
              </select>
            </label>
            <label className="field">Audio instead of the microphone
              <input className="input" value={opts.audio_path} onChange={(e) => set("audio_path", e.target.value)} placeholder="optional 16 kHz WAV" />
            </label>
          </div>
          <div style={{ marginTop: 10 }}>
            {([["no_esp32", "No ESP32 hub", "Phase 2: lamp and IR commands are logged as not executed"], ["no_lidar", "No LiDAR", "Run without the floor-pod LiDAR"], ["no_gesture", "No gestures", "Skip the MediaPipe gesture process"], ["loop_file", "Loop the recorded file", "Replay the video from the start when it ends"]] as const).map(([k, t, d]) => (
              <div className="toggle-row" key={k}><div><b>{t}</b><small>{d}</small></div><Switch label={t} checked={opts[k] as boolean} onChange={(v) => set(k, v)} /></div>
            ))}
          </div>
          <div style={{ display: "flex", gap: 10, marginTop: 14 }}>
            <button className="btn btn-primary" disabled={busy || !!status?.running || externallyRunning} onClick={start}><Play size={15} />Start SAHAY</button>
            <button className="btn" disabled={busy || !status?.running} onClick={stop}><Square size={14} />Stop</button>
          </div>
          {status?.command && <p className="mono faint" style={{ fontSize: 12, marginBottom: 0, overflowWrap: "anywhere" }}>python {status.command}</p>}
        </Card>
        <Card title="Log" icon={<Terminal size={16} />} sub="Output of the runtime started from this page">
          <pre className="log" ref={logRef}>{status?.log?.length ? status.log.join("\n") : "No runtime started from this page yet."}</pre>
        </Card>
      </div>

      <Card title="Processes" icon={<Cpu size={16} />} sub="Each process sends a heartbeat every second; a process silent for 3 s puts SAHAY in safe idle.">
        <div className="proc-grid">
          {PROCS.map((n) => {
            const p = procs[n];
            const age = p ? s.now - p.at : null;
            const ok = s.live && age != null && age < 3;
            return (
              <div className="proc" key={n}>
                <div className="proc-top"><Dot tone={!s.live ? undefined : ok ? "green" : "red"} />{n.replace("p_", "")}</div>
                <div className="proc-sub"><span>{PROC_INFO[n]}</span></div>
                <div className="proc-sub"><span>{n === "p_gesture" && p?.loop_hz === 0 ? "idle until a question" : p?.loop_hz != null ? `${p.loop_hz.toFixed(1)} Hz` : "–"}</span><span>{age != null && s.live ? `${age.toFixed(1)} s ago` : "no heartbeat"}</span></div>
                <Sparkline data={history.loop[n] ?? []} color={ok ? "var(--green)" : "var(--text-3)"} height={28} min={0} />
              </div>
            );
          })}
        </div>
      </Card>

      <div className="grid g-3">
        <Card title="Start-up checks" icon={<ListChecks size={16} />}>
          {checks.length === 0 ? <Empty>{s.live ? "Waiting for the first check." : "Not running."}</Empty> : (
            <ul className="checks">
              {checks.map((c) => (
                <li key={c.k}><span>{pretty(c.k)}<small>{c.detail}</small></span>
                  <Badge tone={c.ok == null ? "orange" : c.ok ? "green" : "red"}>{c.ok == null ? "pending" : c.ok ? "pass" : "fail"}</Badge></li>
              ))}
            </ul>
          )}
        </Card>
        <Card title="Board" icon={<HardDrive size={16} />} sub={board.platform === "jetson" ? "Jetson Orin Nano" : "lab PC (numbers are not Jetson numbers)"}>
          <dl className="kv" style={{ marginBottom: 8 }}>
            <dt>Temperature</dt><dd>{board.temp_c_max != null ? `${board.temp_c_max} °C` : "–"}</dd>
            <dt>Memory</dt><dd>{board.ram_used_mb != null ? `${board.ram_used_mb} / ${board.ram_total_mb} MB` : "–"}</dd>
            <dt>Load (1 min)</dt><dd>{board.load_1m != null ? `${board.load_1m} on ${board.cpus} cores` : "–"}</dd>
          </dl>
          <div className="section-label" style={{ marginTop: 6 }}>Temperature, last 3 min</div>
          <Sparkline data={history.temp} color="var(--orange)" height={40} />
          <div className="section-label">Memory use %</div>
          <Sparkline data={history.ram} color="var(--indigo)" height={40} min={0} max={100} />
        </Card>
        <Card title="Faults" icon={<TriangleAlert size={16} />}>
          {(s.faults ?? []).length === 0 ? <Empty>No faults.</Empty> : (
            <ul className="checks">
              {group<Fault>(s.faults ?? []).map(({ row, n }, i) => (
                <li key={i}><span>{row.proc}: {pretty(row.what)}<small>{row.detail}</small></span>
                  <span className="faint mono nowrap" style={{ fontSize: 12 }}>{n > 1 ? `×${n} · ` : ""}{clock(row.at)}</span></li>
              ))}
            </ul>
          )}
          <div className="section-label">Commands sent to devices</div>
          {(s.commands ?? []).length === 0 ? <Empty>None.</Empty> : (
            <ul className="checks">
              {group(s.commands ?? []).map(({ row, n }, i) => {
                const { at, type, ...rest } = row;
                return <li key={i}><span>{type}<small>{JSON.stringify(rest)}</small></span><span className="faint mono nowrap" style={{ fontSize: 12 }}>{n > 1 ? `×${n} · ` : ""}{clock(at)}</span></li>;
              })}
            </ul>
          )}
        </Card>
      </div>
    </div>
  );
}
