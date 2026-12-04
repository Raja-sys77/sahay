import { Droplets, MessageSquare, Radar, ScanFace, Video } from "lucide-react";
import type { Snapshot } from "../api";
import { ago, clock } from "../derive";
import { CameraView, Conversation, LidarLegend, LidarMap, QuestionCard } from "../components/live";
import { Badge, Card, Empty } from "../components/ui";

export function Live({ snap, info }: { snap: Snapshot | null; info: { wake: string; phrases: string[] } }) {
  const s = snap?.state ?? { live: false, now: Date.now() / 1000 };
  const now = s.now;
  const hazards = s.hazards ?? [];
  const persons = s.persons && now - s.persons.at < 6 ? s.persons : null;
  return (
    <div className="grid g-main">
      <div className="stack">
        <Card title="Camera" icon={<Video size={16} />}
          actions={<div className="camera-legend"><span><i style={{ background: "#3cc85a" }} />person</span><span><i style={{ background: "#e6503c" }} />floor change</span></div>}>
          <CameraView live={!!s.live} />
        </Card>
        <div className="grid g-2">
          <Card title="What the camera sees" icon={<ScanFace size={16} />}>
            <dl className="kv">
              <dt>People</dt><dd>{s.live ? `${persons?.count ?? 0}${persons?.zone ? ` in ${persons.zone}` : ""}` : "–"}</dd>
              <dt>Face</dt><dd>{s.face ? `${s.face.name ?? s.face.label}${s.face.score != null ? ` (${s.face.score.toFixed(2)})` : ""}` : "–"}</dd>
              <dt>Seen</dt><dd>{s.face ? ago(now, s.face.at) : "–"}</dd>
            </dl>
          </Card>
          <Card title="Floor" icon={<Droplets size={16} />}>
            {hazards.length === 0 ? <Empty>{s.live ? "Floor is clear." : "Not running."}</Empty> : (
              <ul className="checks">
                {hazards.map((h) => (
                  <li key={h.hazard_id}>
                    <span>{h.zone ?? "outside every zone"}<small>{h.kind}{h.area_cm2 != null ? ` · ${Math.round(h.area_cm2)} cm²` : ""} · since {clock(h.at)}</small></span>
                    <Badge tone="red">hazard</Badge>
                  </li>
                ))}
              </ul>
            )}
          </Card>
        </div>
      </div>
      <div className="stack">
        <Card title="Question for the resident"><QuestionCard s={s} /></Card>
        <Card title="Conversation" icon={<MessageSquare size={16} />}><Conversation s={s} wake={info.wake} phrases={info.phrases} /></Card>
        <Card title="LiDAR floor map" icon={<Radar size={16} />}>
          <LidarMap view={snap?.lidar ?? null} />
          <LidarLegend />
        </Card>
      </div>
    </div>
  );
}
