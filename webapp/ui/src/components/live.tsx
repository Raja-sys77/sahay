import { useEffect, useRef, useState, type FormEvent } from "react";
import { ArrowUp, Hand, Mic, Radar, Video } from "lucide-react";
import { control, type LidarView, type LiveState } from "../api";
import { clock } from "../derive";
import { Badge } from "./ui";
import { useToast } from "./overlays";

/* ------------------------------------------------------------------ camera */
export function CameraView({ live, compact }: { live: boolean; compact?: boolean }) {
  const [src, setSrc] = useState(`/video?t=${Date.now()}`);
  const [ok, setOk] = useState(true);
  useEffect(() => { setSrc(`/video?t=${Date.now()}`); }, [live]);
  return (
    <div className={`camera ${compact ? "is-cover" : ""}`}>
      <img src={src} alt="Live camera with person and floor-change boxes"
        onLoad={() => setOk(true)}
        onError={() => { setOk(false); window.setTimeout(() => setSrc(`/video?t=${Date.now()}`), 2000); }} />
      <div className="camera-overlay">
        <Badge><Video size={13} /> {live && ok ? "Live" : "No signal"}</Badge>
      </div>
    </div>
  );
}

/* ------------------------------------------------------------------ LiDAR map */
export function LidarMap({ view }: { view: LidarView | null }) {
  const ref = useRef<HTMLCanvasElement>(null);
  useEffect(() => {
    const cv = ref.current;
    if (!cv) return;
    const dpr = window.devicePixelRatio || 1;
    const size = cv.clientWidth || 400;
    cv.width = size * dpr;
    cv.height = size * dpr;
    const ctx = cv.getContext("2d")!;
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    const css = getComputedStyle(document.documentElement);
    const col = (n: string) => css.getPropertyValue(n).trim();
    // canvas needs plain colours: hex token + alpha
    const alpha = (hex: string, a: number) => {
      const h = hex.replace("#", "");
      const v = h.length === 3 ? h.split("").map((x) => x + x).join("") : h;
      return `rgba(${parseInt(v.slice(0, 2), 16)}, ${parseInt(v.slice(2, 4), 16)}, ${parseInt(v.slice(4, 6), 16)}, ${a})`;
    };
    const W = size, c = W / 2;
    ctx.clearRect(0, 0, W, W);
    ctx.font = `500 11px ${col("--font")}`;
    if (!view) {
      ctx.fillStyle = col("--text-3");
      ctx.textAlign = "center";
      ctx.fillText("No LiDAR connected", c, c - 6);
      ctx.fillText("(started with --no-lidar, or not plugged in)", c, c + 12);
      return;
    }
    const range = view.range_mm || 4000;
    const k = (W / 2 - 16) / range;
    // device frame: 0° = straight ahead (up), clockwise seen from above
    const xy = (deg: number, d: number): [number, number] => {
      const r = (deg * Math.PI) / 180;
      return [c + d * Math.sin(r) * k, c - d * Math.cos(r) * k];
    };
    for (const [name, [a, b0]] of Object.entries(view.sectors_deg ?? {})) {
      const b = b0 < a ? b0 + 360 : b0;
      ctx.beginPath(); ctx.moveTo(c, c);
      for (let d = a; d <= b; d += 2) ctx.lineTo(...xy(d, range));
      ctx.closePath();
      ctx.fillStyle = alpha(col("--teal"), 0.14);
      ctx.fill();
      const [lx, ly] = xy((a + b) / 2, range * 0.8);
      ctx.fillStyle = col("--teal"); ctx.textAlign = "center"; ctx.fillText(name, lx, ly);
    }
    ctx.strokeStyle = col("--line"); ctx.lineWidth = 1;
    ctx.fillStyle = col("--text-3"); ctx.textAlign = "left";
    for (let m = 1000; m <= range; m += 1000) {
      ctx.beginPath(); ctx.arc(c, c, m * k, 0, Math.PI * 2); ctx.stroke();
      ctx.fillText(`${m / 1000} m`, c + 4, c - m * k + 13);
    }
    const dots = (bins: (number | null)[] | null, color: string, r: number) => {
      if (!bins) return;
      ctx.fillStyle = color;
      bins.forEach((d, i) => { if (d == null || d > range) return; const [x, y] = xy(i + 0.5, d); ctx.beginPath(); ctx.arc(x, y, r, 0, Math.PI * 2); ctx.fill(); });
    };
    dots(view.reference_mm, alpha(col("--text-3"), 0.55), 2);
    dots(view.bins_mm, view.stale ? col("--text-3") : col("--blue"), 2.2);
    for (const cl of view.clusters ?? []) {
      // board/io/lidar.py: x = d·cos(angle), y = d·sin(angle)
      const deg = (Math.atan2(cl.y_mm, cl.x_mm) * 180) / Math.PI;
      const [x, y] = xy(deg, Math.hypot(cl.x_mm, cl.y_mm));
      ctx.beginPath(); ctx.arc(x, y, Math.max(7, (cl.width_mm / 2) * k), 0, Math.PI * 2);
      ctx.strokeStyle = col("--orange"); ctx.lineWidth = 2.5; ctx.stroke();
    }
    ctx.fillStyle = col("--text");
    ctx.beginPath(); ctx.arc(c, c, 5, 0, Math.PI * 2); ctx.fill();
  }, [view]);
  return <canvas ref={ref} className="lidar" aria-label="LiDAR scan seen from above" />;
}

export function LidarLegend() {
  const item = (c: string, t: string) => <span><i style={{ background: c }} />{t}</span>;
  return (
    <div className="camera-legend" style={{ marginTop: 10, flexWrap: "wrap" }}>
      {item("var(--fill-strong)", "empty room")}{item("var(--blue)", "scan")}{item("var(--orange)", "object / person")}{item("color-mix(in srgb, var(--teal) 30%, transparent)", "walkway")}
    </div>
  );
}

/* ------------------------------------------------------------------ question */
export function QuestionCard({ s }: { s: LiveState }) {
  const b = s.brain;
  const asking = !!(s.live && b?.prompt && b.fsm === "PROMPTING");
  if (!s.live || !b?.prompt) {
    return (
      <div className="question">
        <div className="muted" style={{ fontSize: 15 }}>{s.live ? "No question is waiting for the resident." : "SAHAY is not running."}</div>
      </div>
    );
  }
  return (
    <div className={`question ${asking ? "is-asking" : ""}`}>
      <q>{b.prompt}</q>
      <div className="meta">
        <Badge tone={asking ? "orange" : ""}>{asking ? "Waiting for an answer" : b.fsm.toLowerCase()}</Badge>
        {b.tier != null && <Badge>Tier {b.tier}</Badge>}
        <Badge>Re-prompts {b.reprompts}</Badge>
      </div>
      {asking && (
        <div className="answer-ways">
          <div className="answer-way"><Mic size={18} />Say “yes” or “no”</div>
          <div className="answer-way"><Hand size={18} />Thumbs-up or open palm</div>
        </div>
      )}
    </div>
  );
}

/* ------------------------------------------------------------------ conversation */
interface Line { at: number; side: "sahay" | "person"; how?: string; text: string }

export function Conversation({ s, wake, phrases }: { s: LiveState; wake: string; phrases: string[] }) {
  const toast = useToast();
  const listRef = useRef<HTMLOListElement>(null);
  const [text, setText] = useState("");
  const lines: Line[] = [];
  for (const x of s.said ?? []) lines.push({ at: x.at, side: "sahay", text: x.text });
  for (const h of s.heard ?? []) {
    const how = h.source === "dashboard" ? "typed" : h.channel ?? "voice";
    if (h.type === "confirm_input") lines.push({ at: h.at, side: "person", how, text: h.value === "yes" ? "Yes" : "No" });
    else lines.push({ at: h.at, side: "person", how, text: h.text ?? h.intent ?? "" });
  }
  lines.sort((a, b) => a.at - b.at);
  const sig = lines.length ? `${lines.length}:${lines[lines.length - 1].at}` : "0";
  useEffect(() => { const el = listRef.current; if (el) el.scrollTop = el.scrollHeight; }, [sig]);

  async function send(e?: FormEvent, value?: string) {
    e?.preventDefault();
    const t = (value ?? text).trim();
    if (!t) return;
    setText("");
    try {
      const r = await control.command(t);
      if (r.note) toast("warn", `Queued: ${r.note}.`);
    } catch (err) {
      setText(t);
      toast("error", (err as Error).message);
    }
  }

  return (
    <div>
      <ol className="convo" ref={listRef} aria-live="polite">
        {lines.length === 0 && <li className="empty">Nothing said yet. Say “{wake}” near the microphone, or type a command.</li>}
        {lines.slice(-40).map((l, i) => (
          <li key={i} className={`msg ${l.side} ${l.how ?? ""}`}>
            <div className="bubble">{l.text}</div>
            <div className="who">{l.side === "sahay" ? "SAHAY" : l.how === "typed" ? "Typed here" : l.how === "gesture" ? "Gesture" : "Heard"} · {clock(l.at)}</div>
          </li>
        ))}
      </ol>
      <form className="composer" onSubmit={send}>
        <input className="input" value={text} maxLength={80} onChange={(e) => setText(e.target.value)}
          placeholder="Type a command, e.g. lights on" aria-label="Command" />
        <button className="btn btn-primary icon-btn" type="submit" aria-label="Send" disabled={!text.trim()}><ArrowUp size={18} /></button>
      </form>
      <div className="chips" style={{ marginTop: 10 }}>
        {phrases.map((p) => (
          <button key={p} type="button" className="chip" onClick={() => send(undefined, p.replace(/\{[^}]+\}/, "24").replace(/\(([^|)]+)\|[^)]*\)/, "$1"))}>
            {p.replace(/\{[^}]+\}/, "24").replace(/\(([^|)]+)\|[^)]*\)/, "$1")}
          </button>
        ))}
      </div>
      <p className="faint" style={{ fontSize: 12.5, margin: "10px 2px 0" }}>Typed commands use the same grammar and rules as speech. Only the resident can answer a question.</p>
    </div>
  );
}

export function LidarCardIcon() { return <Radar size={16} />; }
