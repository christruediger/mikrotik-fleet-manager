import { useEffect, useRef, useState } from "react";
import { api } from "../api/client";

interface Placement {
  id: string;
  label: string;
}

interface DeviceGroup {
  id: string;
  name: string;
}

interface DiscoveryEvent {
  id: string;
  mac_address: string;
  source: string;
  identity_seen: string;
  ip_seen: string;
  platform_seen: string;
  matched_device_id: string | null;
}

interface Device {
  id: string;
  identity: string;
  mac_address: string;
  status: string;
  connectivity_mode: string;
}

const STATUS_COLORS: Record<string, string> = {
  active: "text-ok",
  pending: "text-warn",
  provisioning: "text-accent2",
  offline: "text-down",
  degraded: "text-warn",
};

export default function RolloutManager() {
  const [placements, setPlacements] = useState<Placement[]>([]);
  const [groups, setGroups] = useState<DeviceGroup[]>([]);
  const [unmatched, setUnmatched] = useState<DiscoveryEvent[]>([]);
  const [pendingDevices, setPendingDevices] = useState<Device[]>([]);

  const [macList, setMacList] = useState("");
  const [namingPattern, setNamingPattern] = useState("HAP-AX-{seq:03d}");
  const [startSeq, setStartSeq] = useState(1);
  const [placementId, setPlacementId] = useState("");
  const [groupId, setGroupId] = useState("");
  const [connectivityMode, setConnectivityMode] = useState("wireguard_overlay");
  const [resultMsg, setResultMsg] = useState<string | null>(null);
  const pollRef = useRef<number | null>(null);

  async function loadStatic() {
    const sites = await api.get("/sites");
    const allPlacements: Placement[] = [];
    for (const site of sites.data) {
      const p = await api.get(`/sites/${site.id}/placements`);
      allPlacements.push(...p.data);
    }
    setPlacements(allPlacements);
    const g = await api.get("/devices/groups/all");
    setGroups(g.data);
  }

  async function loadLive() {
    const [ev, dev] = await Promise.all([
      api.get("/discovery/events", { params: { unmatched_only: true } }),
      api.get("/devices"),
    ]);
    setUnmatched(ev.data);
    setPendingDevices(dev.data.filter((d: Device) => ["pending", "provisioning"].includes(d.status)));
  }

  useEffect(() => {
    loadStatic();
    loadLive();
    pollRef.current = window.setInterval(loadLive, 8000);
    return () => {
      if (pollRef.current) window.clearInterval(pollRef.current);
    };
  }, []);

  function useDiscoveredMacs() {
    setMacList(unmatched.map((e) => e.mac_address).join("\n"));
  }

  async function bulkPreRegister(e: React.FormEvent) {
    e.preventDefault();
    setResultMsg(null);
    const macs = macList
      .split(/\r?\n/)
      .map((l) => l.trim())
      .filter(Boolean);
    if (!macs.length || !placementId) {
      setResultMsg("Bitte MAC-Adressen und Einbauort angeben.");
      return;
    }
    try {
      const { data } = await api.post("/staging/bulk-pre-register", {
        items: macs.map((mac) => ({ mac_address: mac })),
        placement_id: placementId,
        device_group_id: groupId || null,
        connectivity_mode: connectivityMode,
        naming_pattern: namingPattern,
        naming_start_seq: startSeq,
      });
      setResultMsg(`${data.created_count} Geräte vorregistriert, ${data.skipped_count} übersprungen (Duplikate).`);
      setMacList("");
      loadLive();
    } catch (err: any) {
      setResultMsg(err?.response?.data?.detail ?? "Fehler beim Vorregistrieren");
    }
  }

  async function rolloutAll() {
    setResultMsg(null);
    try {
      const { data } = await api.post("/staging/rollout", { device_group_id: groupId || null });
      setResultMsg(
        `${data.queued_count} Geräte werden jetzt ausgerollt.` +
          (data.skipped_no_ip.length ? ` ${data.skipped_no_ip.length} Geräte noch nicht im Netz gesehen.` : "")
      );
      loadLive();
    } catch (err: any) {
      setResultMsg(err?.response?.data?.detail ?? "Fehler beim Rollout");
    }
  }

  return (
    <div>
      <h1 className="text-lg font-semibold mb-1">Rollout-Manager</h1>
      <p className="text-muted text-sm mb-6">
        Für die schnelle Masseninbetriebnahme (z.B. 300 HAP AX an einem Tag): Geräte hier im Staging-Netz vorregistrieren,
        dann in einem Klick ausrollen — inkl. WireGuard-Fernzugriff, sodass sie danach an jedem Internetanschluss funktionieren.
      </p>

      <div className="grid grid-cols-2 gap-6 mb-8">
        <div>
          <h2 className="font-medium mb-2 text-sm">Im Staging-Netz erkannt (noch nicht zugeordnet)</h2>
          <div className="bg-panel border border-mborder rounded-lg p-3 max-h-64 overflow-auto mb-2">
            {unmatched.length === 0 && <div className="text-muted text-sm">Noch keine unbekannten Geräte erkannt.</div>}
            {unmatched.map((e) => (
              <div key={e.id} className="font-mono text-xs text-mtext py-1 border-b border-mborder last:border-0">
                {e.mac_address} <span className="text-muted">({e.source}, {e.ip_seen || "keine IP"})</span>
              </div>
            ))}
          </div>
          {unmatched.length > 0 && (
            <button onClick={useDiscoveredMacs} className="text-xs text-accent hover:text-accent2">
              Alle {unmatched.length} MACs ins Formular übernehmen →
            </button>
          )}
        </div>

        <form onSubmit={bulkPreRegister} className="bg-panel border border-mborder rounded-lg p-4 space-y-2">
          <h2 className="font-medium text-sm mb-1">Bulk-Vorregistrierung</h2>
          <textarea
            className="w-full bg-panel2 rounded px-3 py-2 text-xs font-mono h-24"
            placeholder={"Eine MAC-Adresse pro Zeile\nAA:BB:CC:DD:EE:01\nAA:BB:CC:DD:EE:02\n..."}
            value={macList}
            onChange={(e) => setMacList(e.target.value)}
          />
          <div className="flex gap-2">
            <input
              className="flex-1 bg-panel2 rounded px-3 py-2 text-sm"
              placeholder="Namensmuster (z.B. HAP-AX-{seq:03d})"
              value={namingPattern}
              onChange={(e) => setNamingPattern(e.target.value)}
            />
            <input
              className="w-24 bg-panel2 rounded px-3 py-2 text-sm"
              type="number"
              value={startSeq}
              onChange={(e) => setStartSeq(parseInt(e.target.value, 10))}
            />
          </div>
          <select className="w-full bg-panel2 rounded px-3 py-2 text-sm" value={placementId} onChange={(e) => setPlacementId(e.target.value)}>
            <option value="">Einbauort wählen…</option>
            {placements.map((p) => (
              <option key={p.id} value={p.id}>
                {p.label}
              </option>
            ))}
          </select>
          <select className="w-full bg-panel2 rounded px-3 py-2 text-sm" value={groupId} onChange={(e) => setGroupId(e.target.value)}>
            <option value="">Keine Gerätegruppe</option>
            {groups.map((g) => (
              <option key={g.id} value={g.id}>
                {g.name}
              </option>
            ))}
          </select>
          <select className="w-full bg-panel2 rounded px-3 py-2 text-sm" value={connectivityMode} onChange={(e) => setConnectivityMode(e.target.value)}>
            <option value="wireguard_overlay">Fernzugriff (WireGuard) — für Rollout an fremdem Standort</option>
            <option value="lan_direct">Lokal (LAN) — Server bleibt im selben Netz</option>
          </select>
          <button className="w-full bg-accent hover:bg-accent2 text-bg font-medium rounded py-2 text-sm" type="submit">
            Vorregistrieren
          </button>
        </form>
      </div>

      {resultMsg && <div className="bg-panel border border-mborder rounded-lg px-4 py-2 text-sm mb-4">{resultMsg}</div>}

      <div className="flex items-center justify-between mb-2">
        <h2 className="font-medium text-sm">Ausstehende Geräte ({pendingDevices.length})</h2>
        <button onClick={rolloutAll} disabled={pendingDevices.length === 0} className="bg-ok hover:opacity-90 text-bg font-medium rounded px-4 py-2 text-sm">
          Alle jetzt ausrollen
        </button>
      </div>
      <table className="w-full text-sm">
        <thead className="text-muted text-left border-b border-mborder">
          <tr>
            <th className="py-2">Name</th>
            <th>MAC</th>
            <th>Status</th>
            <th>Verbindung</th>
          </tr>
        </thead>
        <tbody>
          {pendingDevices.map((d) => (
            <tr key={d.id} className="border-b border-mborder">
              <td className="py-1.5">{d.identity}</td>
              <td className="font-mono text-xs">{d.mac_address}</td>
              <td className={STATUS_COLORS[d.status] ?? ""}>{d.status}</td>
              <td className="text-xs text-muted">{d.connectivity_mode === "wireguard_overlay" ? "WireGuard" : "LAN"}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
