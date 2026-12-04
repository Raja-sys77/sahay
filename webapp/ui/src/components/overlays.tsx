import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { AlertTriangle, CheckCircle2, CircleAlert, Info, Search } from "lucide-react";

/* ------------------------------------------------------------------ toasts */
type ToastKind = "ok" | "warn" | "error" | "info";
interface Toast { id: number; kind: ToastKind; text: string }
const ToastCtx = createContext<(kind: ToastKind, text: string) => void>(() => undefined);
export const useToast = () => useContext(ToastCtx);

export function ToastProvider({ children }: { children: ReactNode }) {
  const [items, setItems] = useState<Toast[]>([]);
  const push = useCallback((kind: ToastKind, text: string) => {
    const id = Date.now() + Math.random();
    setItems((x) => [...x.slice(-3), { id, kind, text }]);
    window.setTimeout(() => setItems((x) => x.filter((t) => t.id !== id)), kind === "error" ? 7000 : 4500);
  }, []);
  const icon = { ok: <CheckCircle2 size={18} color="var(--green)" />, warn: <AlertTriangle size={18} color="var(--orange)" />, error: <CircleAlert size={18} color="var(--red)" />, info: <Info size={18} color="var(--blue)" /> };
  return (
    <ToastCtx.Provider value={push}>
      {children}
      <div className="toasts" role="status" aria-live="polite">
        {items.map((t) => <div key={t.id} className="toast">{icon[t.kind]}<div>{t.text}</div></div>)}
      </div>
    </ToastCtx.Provider>
  );
}

/* ------------------------------------------------------------------ confirm dialog */
export function ConfirmDialog({ icon, title, text, confirm, danger, onConfirm, onCancel }: {
  icon: ReactNode; title: string; text: string; confirm: string; danger?: boolean; onConfirm: () => void; onCancel: () => void;
}) {
  useEffect(() => {
    const k = (e: KeyboardEvent) => { if (e.key === "Escape") onCancel(); };
    window.addEventListener("keydown", k);
    return () => window.removeEventListener("keydown", k);
  }, [onCancel]);
  return (
    <div className="scrim" onClick={onCancel} role="presentation">
      <div className="dialog" role="alertdialog" aria-modal="true" aria-label={title} onClick={(e) => e.stopPropagation()}>
        {icon}
        <h3>{title}</h3>
        <p>{text}</p>
        <div className="row">
          <button className="btn btn-lg" onClick={onCancel} autoFocus>Cancel</button>
          <button className={`btn btn-lg ${danger ? "btn-danger" : "btn-primary"}`} onClick={onConfirm}>{confirm}</button>
        </div>
      </div>
    </div>
  );
}

/* ------------------------------------------------------------------ command palette (⌘K) */
export interface PaletteItem { id: string; label: string; hint?: string; icon: ReactNode; run: () => void }

export function CommandPalette({ items, open, onClose, onFreeText }: {
  items: PaletteItem[]; open: boolean; onClose: () => void; onFreeText: (text: string) => void;
}) {
  const [q, setQ] = useState("");
  const [i, setI] = useState(0);
  const input = useRef<HTMLInputElement>(null);
  const list = useMemo(() => {
    const t = q.trim().toLowerCase();
    return t ? items.filter((x) => x.label.toLowerCase().includes(t) || (x.hint ?? "").toLowerCase().includes(t)) : items;
  }, [q, items]);
  useEffect(() => { if (open) { setQ(""); setI(0); window.setTimeout(() => input.current?.focus(), 10); } }, [open]);
  useEffect(() => setI(0), [q]);
  if (!open) return null;
  const choose = (n: number) => {
    const item = list[n];
    if (item) { item.run(); onClose(); }
    else if (q.trim()) { onFreeText(q.trim()); onClose(); }
  };
  return (
    <div className="scrim" onClick={onClose} role="presentation">
      <div className="palette" role="dialog" aria-modal="true" aria-label="Command palette" onClick={(e) => e.stopPropagation()}>
        <div style={{ display: "flex", alignItems: "center", paddingLeft: 18 }}>
          <Search size={18} color="var(--text-3)" />
          <input ref={input} value={q} onChange={(e) => setQ(e.target.value)} placeholder="Go to, run, or type a command for SAHAY…"
            onKeyDown={(e) => {
              if (e.key === "Escape") onClose();
              else if (e.key === "ArrowDown") { e.preventDefault(); setI((x) => Math.min(x + 1, Math.max(list.length - 1, 0))); }
              else if (e.key === "ArrowUp") { e.preventDefault(); setI((x) => Math.max(x - 1, 0)); }
              else if (e.key === "Enter") { e.preventDefault(); choose(i); }
            }} />
        </div>
        <ul>
          {list.map((x, n) => (
            <li key={x.id}><button className={n === i ? "is-active" : ""} onMouseEnter={() => setI(n)} onClick={() => choose(n)}>{x.icon}{x.label}{x.hint && <small>{x.hint}</small>}</button></li>
          ))}
          {list.length === 0 && q.trim() && <li><button className="is-active" onClick={() => choose(0)}><Search size={16} />Send “{q.trim()}” to SAHAY<small>Enter</small></button></li>}
        </ul>
      </div>
    </div>
  );
}
