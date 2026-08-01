import { useEffect, useRef, useState } from "react";
import { api } from "../api/client";

interface FirmwareVersion {
  id: string;
  version: string;
  channel: string;
  architecture: string;
}

interface DeviceGroup {
  id: string;
  name: string;
}

interface RolloutJobDevice {
  id: string;
  device_id: string;
  wave: number;
  status: string;
  error_message: string;
}

interface RolloutJob {
  id: string;
  status: string;
  device_results: RolloutJobDevice[];
}

const STATUS_COLORS: Record<string, string> = {
  success: "text-ok",
  failed: "text-down",
  rolled_back: "text-warn",
  applying: "text-accent2",
  health_check: "text-accent2",
  snapshotting: "text-muted",
  queued: "text-muted",
};

export default function Firmware() {
  const [versions, setVersions] = useState<FirmwareVersion[]>([]);
  const [groups, setGroups] = useState<DeviceGroup[]>([]);

  const [dlVersion, setDlVersion] = useState("");
  const [dlChannel, setDlChannel] = useState("stable");
  const [dlArch, setDlArch] = useState("arm64");

  const [groupId, setGroupId] = useState("");
  const [firmwareId, setFirmwareId] = useState("");
  const [canaryCount, setCanaryCount] = useState(2);
  const [canaryWait, setCanaryWait] = useState(600);

  const [job, setJob] = useState<RolloutJob | null>(null);
  const pollRef = useRef<number | null>(null);

  async function load() {
    const [v, g] = await Promise.all([api.get("/firmware/versions"), api.get("/devices/groups/all")]);
    setVersions(v.data);
    setGroups(g.data);
  }

  useEffect(() => {
    load();
    return () => {
      if (pollRef.current) window.clearInterval(pollRef.current);
    };
  }, []);

  async function requestDownload(e: React.FormEvent) {
    e.preventDefault();
    await api.post("/firmware/versions/download", { version: dlVersion, channel: dlChannel, architecture: dlArch });
    setTimeout(load, 3000);
  }

  async function startRollout() {
    const { data } = await api.post("/firmware/rollout", {
      device_group_id: groupId,
      target_firmware_version_id: firmwareId,
      canary_count: canaryCount,
      canary_wait_seconds: canaryWait,
    });
    setJob(data);

    if (pollRef.current) window.clearInterval(pollRef.current);
    pollRef.current = window.setInterval(async () => {
      const res = await api.get(`/firmware/rollout/${data.id}`);
      setJob(res.data);
      if (["completed", "rolled_back", "cancelled"].includes(res.data.status)) {
        if (pollRef.current) window.clearInterval(pollRef.current);
      }
    }, 5000);
  }

  return (
    <div>
      <h1 className="text-lg font-semibold mb-4">Firmware-Rollouts</h1>

      <div className="grid grid-cols-2 gap-6 mb-8">
        <div>
          <h2 className="font-medium mb-2 text-sm text-mtext">Verfügbare Firmware-Versionen</h2>
          <table className="w-full text-sm mb-3">
            <tbody>
              {versions.map((v) => (
                <tr key={v.id} className="border-b border-mborder">
                  <td className="py-1.5">{v.version}</td>
                  <td>{v.channel}</td>
                  <td>{v.architecture}</td>
                </tr>
              ))}
            </tbody>
          </table>
          <form onSubmit={requestDownload} className="bg-panel border border-mborder rounded-lg p-3 flex gap-2">
            <input className="flex-1 bg-panel2 rounded px-2 py-1.5 text-sm" placeholder="Version (z.B. 7.16)" value={dlVersion} onChange={(e) => setDlVersion(e.target.value)} />
            <select className="bg-panel2 rounded px-2 py-1.5 text-sm" value={dlChannel} onChange={(e) => setDlChannel(e.target.value)}>
              <option value="stable">stable</option>
              <option value="long-term">long-term</option>
              <option value="testing">testing</option>
            </select>
            <input className="w-28 bg-panel2 rounded px-2 py-1.5 text-sm" placeholder="Architektur" value={dlArch} onChange={(e) => setDlArch(e.target.value)} />
            <button className="bg-ok hover:opacity-90 rounded px-3 py-1.5 text-sm" type="submit">
              Laden
            </button>
          </form>
        </div>

        <div>
          <h2 className="font-medium mb-2 text-sm text-mtext">Rollout starten (Canary-Strategie mit Rollback)</h2>
          <div className="space-y-2">
            <select className="w-full bg-panel2 rounded px-2 py-1.5 text-sm" value={groupId} onChange={(e) => setGroupId(e.target.value)}>
              <option value="">Gerätegruppe wählen…</option>
              {groups.map((g) => (
                <option key={g.id} value={g.id}>
                  {g.name}
                </option>
              ))}
            </select>
            <select className="w-full bg-panel2 rounded px-2 py-1.5 text-sm" value={firmwareId} onChange={(e) => setFirmwareId(e.target.value)}>
              <option value="">Ziel-Firmware wählen…</option>
              {versions.map((v) => (
                <option key={v.id} value={v.id}>
                  {v.version} ({v.architecture})
                </option>
              ))}
            </select>
            <div className="flex gap-2">
              <input
                className="flex-1 bg-panel2 rounded px-2 py-1.5 text-sm"
                type="number"
                value={canaryCount}
                onChange={(e) => setCanaryCount(parseInt(e.target.value, 10))}
              />
              <span className="text-xs text-muted self-center">Canary-Geräte zuerst</span>
            </div>
            <div className="flex gap-2">
              <input
                className="flex-1 bg-panel2 rounded px-2 py-1.5 text-sm"
                type="number"
                value={canaryWait}
                onChange={(e) => setCanaryWait(parseInt(e.target.value, 10))}
              />
              <span className="text-xs text-muted self-center">Sekunden Wartezeit vor Rest-Rollout</span>
            </div>
            <button onClick={startRollout} disabled={!groupId || !firmwareId} className="bg-accent hover:bg-accent2 rounded px-3 py-1.5 text-sm w-full">
              Rollout starten
            </button>
          </div>
        </div>
      </div>

      {job && (
        <div>
          <h2 className="font-medium mb-2 text-sm text-mtext">
            Job-Status: <span className="font-mono">{job.status}</span>
          </h2>
          <table className="w-full text-sm">
            <thead className="text-muted text-left border-b border-mborder">
              <tr>
                <th className="py-2">Welle</th>
                <th>Gerät</th>
                <th>Status</th>
                <th>Fehler</th>
              </tr>
            </thead>
            <tbody>
              {job.device_results.map((r) => (
                <tr key={r.id} className="border-b border-mborder">
                  <td className="py-1.5">{r.wave}</td>
                  <td className="font-mono text-xs">{r.device_id}</td>
                  <td className={STATUS_COLORS[r.status] ?? ""}>{r.status}</td>
                  <td className="text-down text-xs">{r.error_message}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}
