import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../api/client";

interface Device {
  id: string;
  identity: string;
  mac_address: string;
  model: string;
  routeros_version: string;
  management_ip: string | null;
  status: string;
  placement_id: string | null;
  last_seen_at: string | null;
  connectivity_mode: string;
  wg_overlay_ip: string | null;
}

interface Placement {
  id: string;
  label: string;
  site_id: string;
}

interface DeviceGroup {
  id: string;
  name: string;
}

const STATUS_COLORS: Record<string, string> = {
  active: "bg-ok",
  pending: "bg-warn",
  provisioning: "bg-accent2",
  offline: "bg-down",
  degraded: "bg-warn",
  decommissioned: "bg-muted",
};

export default function Devices() {
  const [devices, setDevices] = useState<Device[]>([]);
  const [placements, setPlacements] = useState<Placement[]>([]);
  const [groups, setGroups] = useState<DeviceGroup[]>([]);
  const [showForm, setShowForm] = useState(false);
  const [mac, setMac] = useState("");
  const [identity, setIdentity] = useState("");
  const [placementId, setPlacementId] = useState("");
  const [groupId, setGroupId] = useState("");
  const [error, setError] = useState<string | null>(null);

  async function load() {
    const [d, g] = await Promise.all([api.get("/devices"), api.get("/devices/groups/all")]);
    setDevices(d.data);
    setGroups(g.data);

    const sites = await api.get("/sites");
    const allPlacements: Placement[] = [];
    for (const site of sites.data) {
      const p = await api.get(`/sites/${site.id}/placements`);
      allPlacements.push(...p.data);
    }
    setPlacements(allPlacements);
  }

  useEffect(() => {
    load();
  }, []);

  async function preRegister(e: React.FormEvent) {
    e.preventDefault();
    setError(null);
    try {
      await api.post("/devices/pre-register", {
        mac_address: mac,
        identity,
        placement_id: placementId,
        device_group_id: groupId || null,
      });
      setMac("");
      setIdentity("");
      setShowForm(false);
      load();
    } catch (err: any) {
      setError(err?.response?.data?.detail ?? "Fehler beim Vorregistrieren");
    }
  }

  async function replaceDevice(device: Device) {
    const mac = window.prompt(
      `Ersatzgerät für "${device.identity}" (${device.mac_address}) registrieren.\nMAC-Adresse des neuen Geräts:`
    );
    if (!mac) return;
    try {
      await api.post(`/devices/${device.id}/replace`, { replacement_mac_address: mac });
      alert(
        "Ersatzgerät registriert. Sobald es im Netz erscheint (Staging oder Zero-Touch), übernimmt es automatisch Name, VLANs und Gruppenzugehörigkeit des alten Geräts."
      );
      load();
    } catch (err: any) {
      alert(err?.response?.data?.detail ?? "Fehler beim Registrieren des Ersatzgeräts");
    }
  }

  return (
    <div>
      <div className="flex items-center justify-between mb-4">
        <h1 className="text-lg font-semibold">Geräte</h1>
        <button onClick={() => setShowForm((s) => !s)} className="bg-accent hover:bg-accent2 rounded px-3 py-1.5 text-sm">
          + Gerät per MAC vorregistrieren
        </button>
      </div>

      {showForm && (
        <form onSubmit={preRegister} className="bg-panel border border-mborder rounded-lg p-4 mb-4 space-y-3 max-w-md">
          {error && <div className="text-down text-sm">{error}</div>}
          <input
            className="w-full bg-panel2 rounded px-3 py-2 text-sm"
            placeholder="MAC-Adresse (AA:BB:CC:DD:EE:FF)"
            value={mac}
            onChange={(e) => setMac(e.target.value)}
          />
          <input
            className="w-full bg-panel2 rounded px-3 py-2 text-sm"
            placeholder="Gerätename (wird aufs Gerät geschrieben)"
            value={identity}
            onChange={(e) => setIdentity(e.target.value)}
          />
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
          <button className="bg-ok hover:opacity-90 rounded px-3 py-1.5 text-sm" type="submit">
            Vorregistrieren
          </button>
        </form>
      )}

      <table className="w-full text-sm">
        <thead className="text-muted text-left border-b border-mborder">
          <tr>
            <th className="py-2">Status</th>
            <th>Name</th>
            <th>MAC</th>
            <th>Modell</th>
            <th>RouterOS</th>
            <th>Verbindung</th>
            <th>Management-IP</th>
            <th>Zuletzt gesehen</th>
            <th></th>
          </tr>
        </thead>
        <tbody>
          {devices.map((d) => (
            <tr key={d.id} className="border-b border-mborder">
              <td className="py-2">
                <span className={`inline-block w-2.5 h-2.5 rounded-full mr-2 ${STATUS_COLORS[d.status] ?? "bg-muted"}`} />
                {d.status}
              </td>
              <td>
                <Link to={`/devices/${d.id}`} className="text-accent hover:text-accent2">
                  {d.identity}
                </Link>
              </td>
              <td className="font-mono text-xs">{d.mac_address}</td>
              <td>{d.model}</td>
              <td>{d.routeros_version}</td>
              <td>
                {d.connectivity_mode === "wireguard_overlay" ? (
                  <span className="text-accent2 text-xs">🔒 WireGuard</span>
                ) : (
                  <span className="text-muted text-xs">LAN</span>
                )}
              </td>
              <td>{d.wg_overlay_ip ?? d.management_ip ?? "—"}</td>
              <td>{d.last_seen_at ?? "—"}</td>
              <td>
                {d.status !== "decommissioned" && (
                  <button
                    onClick={() => replaceDevice(d)}
                    className="text-xs text-muted hover:text-down border border-mborder hover:border-down rounded px-2 py-1 transition-colors"
                  >
                    Ersetzen (RMA)
                  </button>
                )}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
