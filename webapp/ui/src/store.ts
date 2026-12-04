import { useEffect, useRef, useState } from "react";
import type { AuditRow, Snapshot } from "./api";

export type Link = "connecting" | "up" | "down";

export interface Sample { t: number; v: number }
export interface History {
  temp: Sample[];
  ram: Sample[];
  load: Sample[];
  loop: Record<string, Sample[]>;
  people: Sample[];
}

const KEEP_S = 180; // three minutes of history for the small charts

function push(arr: Sample[], t: number, v: number | undefined | null) {
  if (v == null || Number.isNaN(v)) return arr;
  const out = arr.length && t - arr[arr.length - 1].t < 0.9 ? arr : [...arr, { t, v }];
  while (out.length && t - out[0].t > KEEP_S) out.shift();
  return out;
}

/** One EventSource for the whole app: live snapshot every 250 ms, audit every second. */
export function useSahay() {
  const [snap, setSnap] = useState<Snapshot | null>(null);
  const [audit, setAudit] = useState<AuditRow[]>([]);
  const [link, setLink] = useState<Link>("connecting");
  const hist = useRef<History>({ temp: [], ram: [], load: [], loop: {}, people: [] });
  const [, setTick] = useState(0);

  useEffect(() => {
    let es: EventSource | null = null;
    let retry: number | undefined;
    const open = () => {
      es = new EventSource("/api/stream");
      es.onopen = () => setLink("up");
      es.onerror = () => { setLink("down"); };
      const handle = (ev: MessageEvent) => {
        const body = JSON.parse(ev.data) as Snapshot;
        setSnap(body);
        if (body.audit) setAudit(body.audit);
        const t = Date.now() / 1000;
        const h = hist.current;
        h.temp = push(h.temp, t, body.board.temp_c_max);
        h.ram = push(h.ram, t, body.board.ram_used_mb != null && body.board.ram_total_mb ? (100 * body.board.ram_used_mb) / body.board.ram_total_mb : undefined);
        h.load = push(h.load, t, body.board.load_1m);
        const s = body.state;
        if (s.live) {
          const p = s.persons;
          h.people = push(h.people, t, p && s.now - p.at < 6 ? p.count : 0);
          for (const [name, hb] of Object.entries(s.processes ?? {})) {
            h.loop[name] = push(h.loop[name] ?? [], t, hb.loop_hz ?? undefined);
          }
        }
        setTick((x) => (x + 1) % 1e6);
      };
      es.addEventListener("state", handle as EventListener);
      es.addEventListener("full", handle as EventListener);
    };
    open();
    return () => { es?.close(); if (retry) window.clearTimeout(retry); };
  }, []);

  return { snap, audit, link, history: hist.current };
}
