import { useId, type ReactNode } from "react";
import type { Sample } from "../store";

export function Card({ title, icon, sub, actions, children, flush, className = "" }: {
  title?: ReactNode; icon?: ReactNode; sub?: ReactNode; actions?: ReactNode; children?: ReactNode; flush?: boolean; className?: string;
}) {
  return (
    <section className={`card ${flush ? "flush" : ""} ${className}`}>
      {(title || actions) && (
        <div className="card-head" style={flush ? { padding: "16px 20px 0", marginBottom: 12 } : undefined}>
          <div>
            {title && <h2 className="card-title">{icon}{title}</h2>}
            {sub && <p className="card-sub">{sub}</p>}
          </div>
          {actions}
        </div>
      )}
      {children}
    </section>
  );
}

export function Badge({ tone = "", children }: { tone?: "" | "green" | "orange" | "red" | "blue"; children: ReactNode }) {
  return <span className={`badge ${tone}`}>{children}</span>;
}

export function Dot({ tone, pulse }: { tone?: "green" | "orange" | "red"; pulse?: boolean }) {
  return <span className={`dot ${tone ?? ""} ${pulse ? "pulse" : ""}`} />;
}

export function Segmented<T extends string>({ value, options, onChange, label }: {
  value: T; options: { value: T; label: string }[]; onChange: (v: T) => void; label: string;
}) {
  return (
    <div className="segmented" role="radiogroup" aria-label={label}>
      {options.map((o) => (
        <button key={o.value} type="button" role="radio" aria-checked={o.value === value}
          className={o.value === value ? "is-active" : ""} onClick={() => onChange(o.value)}>{o.label}</button>
      ))}
    </div>
  );
}

export function Switch({ checked, onChange, label }: { checked: boolean; onChange: (v: boolean) => void; label: string }) {
  return (
    <label className="switch">
      <input type="checkbox" checked={checked} aria-label={label} onChange={(e) => onChange(e.target.checked)} />
      <span />
    </label>
  );
}

/** A small line chart of recent samples. Draws nothing until there are two points. */
export function Sparkline({ data, color = "var(--blue)", height = 34, min, max }: {
  data: Sample[]; color?: string; height?: number; min?: number; max?: number;
}) {
  const w = 160;
  const id = "spark" + useId().replace(/:/g, "");
  if (data.length < 2) return <svg className="spark" width="100%" height={height} viewBox={`0 0 ${w} ${height}`} aria-hidden />;
  const lo = min ?? Math.min(...data.map((d) => d.v));
  const hi = max ?? Math.max(...data.map((d) => d.v));
  const span = hi - lo || 1;
  const t0 = data[0].t, t1 = data[data.length - 1].t || t0 + 1;
  const pts = data.map((d) => [((d.t - t0) / (t1 - t0 || 1)) * w, height - 3 - ((d.v - lo) / span) * (height - 6)]);
  const line = pts.map((p, i) => `${i ? "L" : "M"}${p[0].toFixed(1)},${p[1].toFixed(1)}`).join(" ");
  return (
    <svg className="spark" width="100%" height={height} viewBox={`0 0 ${w} ${height}`} preserveAspectRatio="none" aria-hidden>
      <defs>
        <linearGradient id={id} x1="0" x2="0" y1="0" y2="1">
          <stop offset="0" stopColor={color} stopOpacity="0.28" />
          <stop offset="1" stopColor={color} stopOpacity="0" />
        </linearGradient>
      </defs>
      <path d={`${line} L${w},${height} L0,${height} Z`} fill={`url(#${id})`} />
      <path d={line} fill="none" stroke={color} strokeWidth="1.8" vectorEffect="non-scaling-stroke" strokeLinejoin="round" strokeLinecap="round" />
    </svg>
  );
}

export function Stat({ label, icon, value, unit, foot, spark, sparkColor }: {
  label: string; icon?: ReactNode; value: ReactNode; unit?: string; foot?: ReactNode; spark?: Sample[]; sparkColor?: string;
}) {
  return (
    <div className="card stat">
      <div className="stat-k">{icon}{label}</div>
      <div className="stat-v">{value}{unit && <small> {unit}</small>}</div>
      {foot && <div className="stat-foot">{foot}</div>}
      {spark && <Sparkline data={spark} color={sparkColor} />}
    </div>
  );
}

export function Empty({ children }: { children: ReactNode }) {
  return <div className="empty">{children}</div>;
}
