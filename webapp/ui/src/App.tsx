import { useCallback, useEffect, useMemo, useState } from "react";
import { Activity, Cog, Command, Gauge, LayoutGrid, OctagonX, Play, Settings2, Users, Video } from "lucide-react";
import { control, getJSON, type AppInfo } from "./api";
import { mode } from "./derive";
import { useSahay } from "./store";
import { useTheme } from "./theme";
import { CommandPalette, ConfirmDialog, useToast, type PaletteItem } from "./components/overlays";
import { Dot } from "./components/ui";
import { Overview } from "./pages/Overview";
import { Live } from "./pages/Live";
import { ActivityPage } from "./pages/Activity";
import { PeoplePage } from "./pages/People";
import { SystemPage } from "./pages/System";
import { SettingsPage } from "./pages/Settings";

const PAGES = [
  { id: "overview", label: "Overview", icon: LayoutGrid },
  { id: "live", label: "Live", icon: Video },
  { id: "activity", label: "Activity", icon: Activity },
  { id: "people", label: "People", icon: Users },
  { id: "system", label: "System", icon: Gauge },
  { id: "settings", label: "Settings", icon: Settings2 },
] as const;
type PageId = (typeof PAGES)[number]["id"];

const pageFromHash = (): PageId => {
  const h = window.location.hash.replace("#/", "").replace("#", "");
  return (PAGES.find((p) => p.id === h)?.id ?? "overview") as PageId;
};

export default function App() {
  const { snap, audit, link, history } = useSahay();
  const [page, setPage] = useState<PageId>(pageFromHash);
  const [theme, setTheme] = useTheme();
  const [info, setInfo] = useState<AppInfo | null>(null);
  const [palette, setPalette] = useState(false);
  const [askStop, setAskStop] = useState(false);
  const toast = useToast();

  useEffect(() => { getJSON<AppInfo>("/api/info").then(setInfo).catch(() => undefined); }, []);
  useEffect(() => {
    const f = () => setPage(pageFromHash());
    window.addEventListener("hashchange", f);
    return () => window.removeEventListener("hashchange", f);
  }, []);
  const nav = useCallback((p: string) => { window.location.hash = `#/${p}`; }, []);

  const doStop = useCallback(async () => {
    setAskStop(false);
    try {
      const r = await control.stop();
      toast(r.note ? "warn" : "ok", r.note ? `STOP queued: ${r.note}.` : "STOP sent. SAHAY is in safe idle and every permission is revoked.");
    } catch (e) { toast("error", `STOP failed: ${(e as Error).message}`); }
  }, [toast]);
  const doResume = useCallback(async () => {
    try { await control.resume(); toast("ok", "STOP released. SAHAY resumes after its stable period if nothing else is wrong."); }
    catch (e) { toast("error", (e as Error).message); }
  }, [toast]);
  const sendText = useCallback(async (t: string) => {
    try { const r = await control.command(t); toast(r.note ? "warn" : "ok", r.note ? `Queued: ${r.note}.` : `Sent “${t}”.`); }
    catch (e) { toast("error", (e as Error).message); }
  }, [toast]);

  useEffect(() => {
    const k = (e: KeyboardEvent) => {
      const typing = (e.target as HTMLElement)?.closest("input, textarea, select");
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "k") { e.preventDefault(); setPalette((x) => !x); return; }
      if (typing || palette || askStop) return;
      if (e.key === "S" && e.shiftKey) { e.preventDefault(); setAskStop(true); return; }
      const n = Number(e.key);
      if (n >= 1 && n <= PAGES.length && !e.metaKey && !e.ctrlKey && !e.altKey) nav(PAGES[n - 1].id);
    };
    window.addEventListener("keydown", k);
    return () => window.removeEventListener("keydown", k);
  }, [nav, palette, askStop]);

  const items: PaletteItem[] = useMemo(() => [
    ...PAGES.map((p, i) => ({ id: `go-${p.id}`, label: `Go to ${p.label}`, hint: String(i + 1), icon: <p.icon size={16} />, run: () => nav(p.id) })),
    { id: "stop", label: "STOP (safe idle, revoke every permission)", hint: "Shift S", icon: <OctagonX size={16} />, run: () => setAskStop(true) },
    { id: "resume", label: "Release STOP", icon: <Play size={16} />, run: doResume },
    ...(info?.phrases ?? []).map((p) => {
      const text = p.replace(/\{[^}]+\}/, "24").replace(/\(([^|)]+)\|[^)]*\)/, "$1");
      return { id: `cmd-${p}`, label: `Say: ${text}`, hint: "command", icon: <Command size={16} />, run: () => sendText(text) };
    }),
    { id: "theme", label: "Switch light / dark", icon: <Cog size={16} />, run: () => setTheme(document.documentElement.dataset.theme === "dark" ? "light" : "dark") },
  ], [info, nav, doResume, sendText, setTheme]);

  const s = snap?.state;
  const m = mode(s);
  const current = PAGES.find((p) => p.id === page)!;
  const linkTone = link === "up" ? "green" : link === "down" ? "red" : undefined;
  const wakeInfo = { wake: info?.wake?.[0] ?? "sa hay", phrases: info?.phrases ?? [] };

  return (
    <div className="shell">
      <aside className="sidebar">
        <div className="brand">
          <div className="brand-mark"><svg width="16" height="16" viewBox="0 0 16 16" aria-hidden><circle cx="8" cy="8" r="3.2" fill="currentColor" /><circle cx="8" cy="8" r="6.4" fill="none" stroke="currentColor" strokeWidth="1.4" opacity=".6" /></svg></div>
          <div><div className="brand-name">SAHAY</div><div className="brand-sub">Room assistant</div></div>
        </div>
        {PAGES.map((p, i) => (
          <button key={p.id} className={`nav-item ${page === p.id ? "is-active" : ""}`} onClick={() => nav(p.id)} aria-current={page === p.id ? "page" : undefined}>
            <p.icon size={18} /><span>{p.label}</span><span className="kbd">{i + 1}</span>
          </button>
        ))}
        <div className="sidebar-foot">
          <button className="btn btn-danger" onClick={() => setAskStop(true)} title="STOP: safe idle, every permission revoked (Shift S)"><OctagonX size={16} /><span className="label">STOP</span></button>
          <button className="btn btn-ghost btn-sm" onClick={() => setPalette(true)} title="Command palette"><Command size={14} /><span className="label">Search · ⌘K</span></button>
        </div>
      </aside>

      <div className="main">
        <header className="topbar">
          <h1>{current.label}</h1>
          <span className={`badge ${m.tone === "ok" ? "green" : m.tone === "warn" ? "orange" : m.tone === "bad" ? "red" : ""}`}>{m.eyebrow}</span>
          <div className="spacer" />
          <span className="badge hide-sm" title="Connection to the web app server"><Dot tone={linkTone} />{link === "up" ? "Connected" : link === "down" ? "Reconnecting" : "Connecting"}</span>
          {info && <span className="badge hide-sm">{info.platform}</span>}
        </header>
        <div className="content">
          {link === "down" && <div className="banner red">Lost the connection to the web app server. Retrying…</div>}
          {page === "overview" && <Overview snap={snap} audit={audit} history={history} info={wakeInfo} nav={nav} onStop={() => setAskStop(true)} onResume={doResume} />}
          {page === "live" && <Live snap={snap} info={wakeInfo} />}
          {page === "activity" && <ActivityPage live={audit} />}
          {page === "people" && <PeoplePage snap={snap} />}
          {page === "system" && <SystemPage snap={snap} history={history} />}
          {page === "settings" && <SettingsPage theme={theme} setTheme={setTheme} info={info} />}
        </div>
      </div>

      <nav className="tabbar" aria-label="Pages">
        {PAGES.filter((p) => p.id !== "settings").map((p) => (
          <button key={p.id} className={page === p.id ? "is-active" : ""} onClick={() => nav(p.id)}><p.icon size={21} />{p.label}</button>
        ))}
      </nav>

      <CommandPalette open={palette} onClose={() => setPalette(false)} items={items} onFreeText={sendText} />
      {askStop && (
        <ConfirmDialog icon={<OctagonX size={40} color="var(--red)" />} title="Stop SAHAY?" danger confirm="STOP"
          text="Same as the physical STOP button: SAHAY goes to safe idle, every permission is revoked and nothing can act until STOP is released."
          onConfirm={doStop} onCancel={() => setAskStop(false)} />
      )}
    </div>
  );
}
