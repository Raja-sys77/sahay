import { Activity, Ban, Check, Cpu, Globe, Power, ShieldAlert, X } from "lucide-react";
import type { AuditRow } from "../api";
import { auditView, clock, type AuditView } from "../derive";
import { Badge, Empty } from "./ui";

function icon(v: AuditView) {
  if (v.kind === "operator") return <Globe size={13} />;
  if (v.kind === "boot") return v.tone === "red" ? <X size={13} /> : <Power size={13} />;
  if (v.kind === "safety") return <ShieldAlert size={13} />;
  if (v.kind === "device") return v.tone === "green" ? <Check size={13} /> : <Ban size={13} />;
  if (v.kind === "decision") return <Activity size={13} />;
  return <Cpu size={13} />;
}

export function Timeline({ rows, limit = 8 }: { rows: AuditRow[]; limit?: number }) {
  const views = rows.map(auditView).filter((v) => v.title).slice(-limit).reverse();
  if (!views.length) return <Empty>No decisions yet.</Empty>;
  return (
    <ul className="timeline">
      {views.map((v, n) => (
        <li key={n}>
          <span className={`ic ${v.tone}`}>{icon(v)}</span>
          <div style={{ minWidth: 0 }}>
            <b>{v.title} {v.outcome && <Badge tone={v.tone}>{v.outcome}</Badge>}</b>
            {v.detail && <small>{v.detail}</small>}
          </div>
          <time>{clock(v.t)}</time>
        </li>
      ))}
    </ul>
  );
}
