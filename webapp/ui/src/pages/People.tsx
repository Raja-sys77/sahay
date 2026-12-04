import { useEffect, useState } from "react";
import { ShieldCheck, UserRound, Users } from "lucide-react";
import { getJSON, type Person, type Snapshot } from "../api";
import { ago } from "../derive";
import { Badge, Card, Empty } from "../components/ui";

export function PeoplePage({ snap }: { snap: Snapshot | null }) {
  const [people, setPeople] = useState<Person[] | null>(null);
  const [err, setErr] = useState("");
  useEffect(() => { getJSON<Person[]>("/api/people").then(setPeople).catch((e) => setErr(String(e))); }, []);
  const face = snap?.state.face;
  const now = snap?.state.now ?? Date.now() / 1000;
  return (
    <div className="grid g-main">
      <Card title="Enrolled people" icon={<Users size={16} />} sub="From config/enrolled.yaml on this device. Only a numeric face signature is stored; no photo is ever kept.">
        {err && <Empty>{err}</Empty>}
        {people && people.length === 0 && <Empty>Nobody is enrolled yet. Every person will be treated as a stranger.</Empty>}
        {people?.map((p) => {
          const seen = face && face.name === p.name ? face : null;
          return (
            <div className="person-row" key={p.id}>
              <div className={`avatar ${p.role === "helper" ? "helper" : ""}`}>{p.name.slice(0, 1).toUpperCase()}</div>
              <div style={{ flex: 1, minWidth: 0 }}>
                <div style={{ fontWeight: 600 }}>{p.name}</div>
                <div className="muted" style={{ fontSize: 13 }}>{p.role} · consent {p.consented_on ?? "not recorded"}{seen ? ` · seen ${ago(now, seen.at)}` : ""}</div>
              </div>
              {p.has_embedding ? <Badge tone="green">enrolled</Badge> : <Badge tone="orange">signature missing</Badge>}
            </div>
          );
        })}
      </Card>
      <div className="stack">
        <Card title="Last face seen" icon={<UserRound size={16} />}>
          {face ? (
            <dl className="kv">
              <dt>Result</dt><dd>{face.name ?? (face.label === "unknown" ? "Stranger" : face.label)}</dd>
              <dt>Match</dt><dd>{face.score != null ? face.score.toFixed(3) : "–"}</dd>
              <dt>Where</dt><dd>{face.zone ?? "–"}</dd>
              <dt>When</dt><dd>{ago(now, face.at)}</dd>
            </dl>
          ) : <Empty>No face seen yet.</Empty>}
        </Card>
        <Card title="Enrol someone" icon={<ShieldCheck size={16} />}>
          <p className="muted" style={{ marginTop: 0, fontSize: 14 }}>Enrolment needs the person in front of the camera and a signed consent form, so it runs on the device, with SAHAY stopped:</p>
          <pre className="log" style={{ height: "auto" }}>{`.venv/bin/python tools/enroll_face.py \\
  --id person_01 --name "NAME" --role resident \\
  --consent-ref C-001 --camera 0`}</pre>
          <p className="faint" style={{ fontSize: 12.5, marginBottom: 0 }}>Remove a person with tools/delete_person.py. Face data never leaves the device and is never committed.</p>
        </Card>
      </div>
    </div>
  );
}
