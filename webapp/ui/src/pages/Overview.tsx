import { Cpu, Droplets, MessageSquare, Radar, ScanFace, ShieldCheck, Thermometer, Users } from "lucide-react";
import type { AuditRow, Snapshot } from "../api";
import { ago, mode } from "../derive";
import type { History } from "../store";
import { CameraView, Conversation, LidarLegend, LidarMap, QuestionCard } from "../components/live";
import { Timeline } from "../components/timeline";
import { Card, Dot, Stat } from "../components/ui";

export function Hero({ snap, onStop, onResume, onStart }: { snap: Snapshot | null; onStop: () => void; onResume: () => void; onStart: () => void }) {
  const s = snap?.state;
  const m = mode(s);
  const b = s?.brain;
  const stopped = !!(s?.live && b?.safe_idle && b.safe_idle_cause === "override_pressed");
  return (
    <section className="hero" data-tone={m.tone}>
      <div>
        <div className="hero-eyebrow"><Dot tone={m.tone === "ok" ? "green" : m.tone === "warn" ? "orange" : m.tone === "bad" ? "red" : undefined} pulse={m.tone !== "muted"} />{m.eyebrow}</div>
        <div className="hero-title">{m.title}</div>
        <div className="hero-detail">{m.detail}</div>
      </div>
      <div className="hero-actions">
        {!s?.live && <button className="btn btn-primary btn-lg" onClick={onStart}>Start SAHAY</button>}
        {s?.live && !stopped && <button className="btn btn-danger btn-lg" onClick={onStop}>Stop</button>}
        {stopped && <button className="btn btn-primary btn-lg" onClick={onResume}>Release stop</button>}
      </div>
    </section>
  );
}

export function Overview({ snap, audit, history, info, nav, onStop, onResume }: {
  snap: Snapshot | null; audit: AuditRow[]; history: History; info: { wake: string; phrases: string[] };
  nav: (p: string) => void; onStop: () => void; onResume: () => void;
}) {
  const s = snap?.state ?? { live: false, now: Date.now() / 1000 };
  const now = s.now;
  const persons = s.persons && now - s.persons.at < 6 ? s.persons : null;
  const face = s.face;
  const hazards = s.hazards ?? [];
  const lidar = snap?.lidar ?? null;
  const board = snap?.board ?? {};
  return (
    <div className="stack">
      <Hero snap={snap} onStop={onStop} onResume={onResume} onStart={() => nav("system")} />

      <div className="grid g-4">
        <Stat label="People in view" icon={<Users size={15} />} value={s.live ? persons?.count ?? 0 : "–"}
          foot={!s.live ? "not running" : persons?.count ? (persons.zone ? `in ${persons.zone}` : "in view, outside every zone") : "nobody in view"} spark={history.people} sparkColor="var(--blue)" />
        <Stat label="Last face" icon={<ScanFace size={15} />}
          value={face ? (face.name ?? (face.label === "unknown" ? "Stranger" : face.label)) : "–"}
          foot={face ? `${face.label}${face.score != null ? ` · match ${face.score.toFixed(2)}` : ""} · ${ago(now, face.at)}` : "no face seen yet"} />
        <Stat label="Floor hazards" icon={<Droplets size={15} />} value={s.live ? hazards.length : "–"}
          foot={hazards.length ? hazards.map((h) => h.zone ?? "no zone").join(", ") : "floor clear"} />
        <Stat label="Board" icon={<Thermometer size={15} />} value={board.temp_c_max != null ? board.temp_c_max.toFixed(0) : "–"} unit="°C"
          foot={board.ram_used_mb != null ? `${(board.ram_used_mb / 1024).toFixed(1)} of ${((board.ram_total_mb ?? 0) / 1024).toFixed(1)} GB memory · ${board.platform}` : ""}
          spark={history.temp} sparkColor="var(--orange)" />
      </div>

      <div className="grid g-main">
        <div className="stack">
          <Card title="Camera" icon={<Cpu size={16} />} actions={<button className="btn btn-sm" onClick={() => nav("live")}>Open live view</button>}>
            <CameraView live={!!s.live} compact />
          </Card>
          <Card title="Recent decisions" icon={<ShieldCheck size={16} />} actions={<button className="btn btn-sm" onClick={() => nav("activity")}>All activity</button>}>
            <Timeline rows={audit} limit={7} />
          </Card>
        </div>
        <div className="stack">
          <Card title="Question for the resident"><QuestionCard s={s} /></Card>
          <Card title="Conversation" icon={<MessageSquare size={16} />}><Conversation s={s} wake={info.wake} phrases={info.phrases.slice(0, 4)} /></Card>
          <Card title="LiDAR floor map" icon={<Radar size={16} />} sub={lidar ? (lidar.stale ? "no recent scan" : lidar.present ? "person present" : "clear") : "not connected"}>
            <LidarMap view={lidar} />
            <LidarLegend />
          </Card>
        </div>
      </div>
    </div>
  );
}
