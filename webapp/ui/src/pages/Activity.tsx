import { useEffect, useMemo, useState } from "react";
import { Download, Search } from "lucide-react";
import { getJSON, tsOf, type AuditRow } from "../api";
import { auditView, clock, type AuditKind } from "../derive";
import { Badge, Card, Empty, Segmented } from "../components/ui";

type Filter = "all" | AuditKind;
const FILTERS: { value: Filter; label: string }[] = [
  { value: "all", label: "All" }, { value: "decision", label: "Decisions" }, { value: "safety", label: "Safety" },
  { value: "device", label: "Devices" }, { value: "operator", label: "Web app" }, { value: "boot", label: "Start-up" },
];

export function ActivityPage({ live }: { live: AuditRow[] }) {
  const [rows, setRows] = useState<AuditRow[]>([]);
  const [filter, setFilter] = useState<Filter>("all");
  const [q, setQ] = useState("");
  useEffect(() => { getJSON<AuditRow[]>("/api/audit?limit=1000").then(setRows).catch(() => undefined); }, []);
  // keep the page current: the stream carries the newest rows
  const merged = useMemo(() => {
    const seen = new Set(rows.map((r) => JSON.stringify(r)));
    return rows.concat(live.filter((r) => !seen.has(JSON.stringify(r))));
  }, [rows, live]);
  const views = useMemo(() => merged.map((r) => ({ r, v: auditView(r) }))
    .filter(({ v }) => (filter === "all" || v.kind === filter))
    .filter(({ v }) => !q.trim() || `${v.title} ${v.outcome} ${v.detail}`.toLowerCase().includes(q.trim().toLowerCase()))
    .reverse(), [merged, filter, q]);

  function exportCsv() {
    const esc = (x: unknown) => `"${String(x ?? "").replace(/"/g, '""')}"`;
    const lines = ["time,kind,what,outcome,detail"].concat(views.map(({ r, v }) => [new Date(tsOf(r.ts) * 1000).toISOString(), v.kind, v.title, v.outcome, v.detail].map(esc).join(",")));
    const url = URL.createObjectURL(new Blob([lines.join("\n")], { type: "text/csv" }));
    const a = document.createElement("a");
    a.href = url; a.download = `sahay_activity_${new Date().toISOString().slice(0, 19).replace(/[:T]/g, "-")}.csv`; a.click();
    URL.revokeObjectURL(url);
  }

  return (
    <Card flush title="Everything SAHAY decided" sub="From the runtime's append-only audit log (logs/audit_*.jsonl). Nothing here can be edited."
      actions={<button className="btn btn-sm" onClick={exportCsv} disabled={!views.length}><Download size={15} />Export CSV</button>}>
      <div style={{ display: "flex", gap: 12, flexWrap: "wrap", padding: "0 20px 14px", alignItems: "center" }}>
        <Segmented label="Filter" value={filter} options={FILTERS} onChange={setFilter} />
        <div style={{ position: "relative", flex: "1 1 220px", maxWidth: 360 }}>
          <Search size={16} style={{ position: "absolute", left: 12, top: 12, color: "var(--text-3)" }} />
          <input className="input" style={{ paddingLeft: 36, height: 40 }} placeholder="Search" value={q} onChange={(e) => setQ(e.target.value)} aria-label="Search activity" />
        </div>
        <span className="faint" style={{ fontSize: 13 }}>{views.length} records</span>
      </div>
      <div className="table-wrap" style={{ maxHeight: "calc(100vh - 260px)" }}>
        {views.length === 0 ? <Empty>No matching records.</Empty> : (
          <table className="table">
            <thead><tr><th style={{ width: 96 }}>Time</th><th>What</th><th style={{ width: 150 }}>Outcome</th><th>Detail</th></tr></thead>
            <tbody>
              {views.slice(0, 600).map(({ v }, n) => (
                <tr key={n}>
                  <td className="mono muted">{clock(v.t)}</td>
                  <td style={{ fontWeight: 540 }}>{v.title}</td>
                  <td>{v.outcome && <Badge tone={v.tone}>{v.outcome}</Badge>}</td>
                  <td className="muted" style={{ overflowWrap: "anywhere" }}>{v.detail}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>
    </Card>
  );
}
