import { Fragment, useEffect, useState } from "react";
import { Info, Keyboard, Palette, SlidersHorizontal } from "lucide-react";
import { getJSON, type AppInfo, type ConfigView } from "../api";
import { Card, Empty, Segmented } from "../components/ui";
import type { ThemePref } from "../theme";

export function SettingsPage({ theme, setTheme, info }: { theme: ThemePref; setTheme: (t: ThemePref) => void; info: AppInfo | null }) {
  const [cfg, setCfg] = useState<ConfigView | null>(null);
  useEffect(() => { getJSON<ConfigView>("/api/config").then(setCfg).catch(() => undefined); }, []);
  return (
    <div className="grid g-main">
      <div className="stack">
        <Card title="Configuration files" icon={<SlidersHorizontal size={16} />} sub="Read-only values from config/*.yaml. A start option can override the person detector backend; System › Start-up checks shows what is actually running.">
          {!cfg ? <Empty>Loading…</Empty> : Object.entries(cfg).map(([section, values]) => (
            <div key={section}>
              <div className="section-label">{section}</div>
              <dl className="kv">
                {Object.entries(values).map(([k, v]) => (
                  <Fragment key={k}><dt className="mono">{k}</dt><dd className="mono">{typeof v === "object" ? JSON.stringify(v) : String(v)}</dd></Fragment>
                ))}
              </dl>
            </div>
          ))}
        </Card>
      </div>
      <div className="stack">
        <Card title="Appearance" icon={<Palette size={16} />}>
          <Segmented label="Theme" value={theme} onChange={setTheme}
            options={[{ value: "system", label: "Automatic" }, { value: "light", label: "Light" }, { value: "dark", label: "Dark" }]} />
        </Card>
        <Card title="Keyboard" icon={<Keyboard size={16} />}>
          <dl className="kv">
            <dt className="mono">⌘K / Ctrl K</dt><dd>Command palette: go anywhere, run, or send a command</dd>
            <dt className="mono">1 – 6</dt><dd>Switch page</dd>
            <dt className="mono">Shift S</dt><dd>STOP (asks first)</dd>
          </dl>
        </Card>
        <Card title="About" icon={<Info size={16} />}>
          <dl className="kv">
            <dt>Platform</dt><dd>{info?.platform ?? "–"}</dd>
            <dt>Code version</dt><dd className="mono">{info?.git_commit ?? "–"}</dd>
            <dt>Wake word</dt><dd>“{info?.wake?.[0] ?? "–"}”</dd>
          </dl>
          <p className="faint" style={{ fontSize: 12.5, marginBottom: 0 }}>SAHAY · Vishwakarma Awards 2026-27 · VK26-AU-HCI-0095. Everything runs on the device; nothing is sent to the internet.</p>
        </Card>
      </div>
    </div>
  );
}
