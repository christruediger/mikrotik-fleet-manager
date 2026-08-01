import { useEffect, useState } from "react";
import { useParams, Link } from "react-router-dom";
import { api } from "../api/client";

interface Device {
  id: string;
  identity: string;
  mac_address: string;
  model: string;
  routeros_version: string;
  status: string;
  connectivity_mode: string;
  wg_overlay_ip: string | null;
  wg_last_handshake_at: string | null;
  management_ip: string | null;
}

interface Vlan {
  id: string;
  vlan_id: number;
  name: string;
  color: string;
}

interface CurrentVlan {
  vlan_id: string;
  vlan_numeric_id: number;
  vlan_name: string;
  vlan_color: string;
  tag_mode: string;
}

interface DevicePort {
  id: string;
  name: string;
  kind: string;
  enabled: boolean;
  current_vlan: CurrentVlan | null;
}

interface PortClient {
  client_mac: string;
  client_ip: string | null;
  first_seen_at: string;
  last_seen_at: string;
  still_present: boolean;
}

export default function DeviceDetail() {
  const { deviceId } = useParams();
  const [device, setDevice] = useState<Device | null>(null);
  const [ports, setPorts] = useState<DevicePort[]>([]);
  const [vlans, setVlans] = useState<Vlan[]>([]);
  const [selectedPort, setSelectedPort] = useState<DevicePort | null>(null);
  const [clients, setClients] = useState<PortClient[]>([]);
  const [pickerVlanId, setPickerVlanId] = useState("");
  const [pickerTagMode, setPickerTagMode] = useState("tagged");

  async function load() {
    const [d, p, v] = await Promise.all([
      api.get(`/devices/${deviceId}`),
      api.get(`/devices/${deviceId}/ports`),
      api.get("/vlans"),
    ]);
    setDevice(d.data);
    setPorts(p.data);
    setVlans(v.data);
  }

  useEffect(() => {
    load();
  }, [deviceId]);

  async function openPort(port: DevicePort) {
    setSelectedPort(port);
    setPickerVlanId(port.current_vlan?.vlan_id ?? "");
    setPickerTagMode(port.current_vlan?.tag_mode ?? "tagged");
    const { data } = await api.get(`/devices/${deviceId}/ports/${port.id}/clients`);
    setClients(data);
  }

  async function applyVlan() {
    if (!selectedPort || !pickerVlanId) return;
    try {
      await api.put(`/devices/${deviceId}/ports/${selectedPort.id}/vlan`, {
        vlan_id: pickerVlanId,
        tag_mode: pickerTagMode,
      });
      setSelectedPort(null);
      load();
    } catch (err: any) {
      alert(err?.response?.data?.detail ?? "Konnte VLAN nicht setzen");
    }
  }

  if (!device) return <div className="text-muted text-sm">Lade Gerät…</div>;

  return (
    <div>
      <Link to="/devices" className="text-xs text-accent hover:text-accent2">← Zurück zu Geräten</Link>
      <h1 className="text-lg font-semibold mt-1 mb-1">{device.identity}</h1>
      <div className="text-xs text-muted mb-6 space-x-3">
        <span className="font-mono">{device.mac_address}</span>
        <span>{device.model}</span>
        <span>RouterOS {device.routeros_version}</span>
        <span>{device.connectivity_mode === "wireguard_overlay" ? `WireGuard · ${device.wg_overlay_ip}` : `LAN · ${device.management_ip}`}</span>
      </div>

      <h2 className="font-medium text-sm mb-2">Port-Matrix — klick-bunte VLAN-Zuweisung</h2>
      <div className="flex flex-wrap gap-2 mb-8">
        {ports.map((port) => (
          <button
            key={port.id}
            onClick={() => openPort(port)}
            className="w-24 h-20 rounded-lg border border-mborder flex flex-col items-center justify-center text-xs gap-1 hover:border-accent transition-colors"
            style={{ backgroundColor: port.current_vlan ? `${port.current_vlan.vlan_color}22` : "#151c22" }}
          >
            <span className="font-mono font-medium">{port.name}</span>
            {port.current_vlan ? (
              <span className="px-1.5 py-0.5 rounded text-[10px]" style={{ backgroundColor: port.current_vlan.vlan_color, color: "#0b1014" }}>
                VLAN {port.current_vlan.vlan_numeric_id}
              </span>
            ) : (
              <span className="text-muted text-[10px]">kein VLAN</span>
            )}
          </button>
        ))}
        {ports.length === 0 && <div className="text-muted text-sm">Noch keine Ports bekannt — werden beim nächsten Polling-Zyklus synchronisiert.</div>}
      </div>

      {selectedPort && (
        <div className="bg-panel border border-mborder rounded-lg p-4 max-w-md mb-8">
          <div className="flex items-center justify-between mb-3">
            <h3 className="font-medium text-sm">Port {selectedPort.name}</h3>
            <button onClick={() => setSelectedPort(null)} className="text-muted hover:text-mtext text-xs">✕</button>
          </div>
          <div className="space-y-2 mb-4">
            <select className="w-full bg-panel2 rounded px-3 py-2 text-sm" value={pickerVlanId} onChange={(e) => setPickerVlanId(e.target.value)}>
              <option value="">VLAN wählen…</option>
              {vlans.map((v) => (
                <option key={v.id} value={v.id}>
                  {v.vlan_id} — {v.name}
                </option>
              ))}
            </select>
            <select className="w-full bg-panel2 rounded px-3 py-2 text-sm" value={pickerTagMode} onChange={(e) => setPickerTagMode(e.target.value)}>
              <option value="tagged">tagged</option>
              <option value="untagged">untagged</option>
              <option value="pvid">pvid</option>
            </select>
            <button onClick={applyVlan} className="w-full bg-accent hover:bg-accent2 text-bg font-medium rounded py-2 text-sm">
              Sofort auf dem Gerät setzen
            </button>
          </div>

          <h4 className="text-xs font-medium text-muted mb-2 uppercase tracking-wide">Port-Historie (Clients)</h4>
          <div className="space-y-1 max-h-48 overflow-auto">
            {clients.length === 0 && <div className="text-muted text-xs">Noch keine Clients auf diesem Port gesehen.</div>}
            {clients.map((c, i) => (
              <div key={i} className="flex items-center justify-between text-xs font-mono">
                <span className={c.still_present ? "text-ok" : "text-muted"}>{c.client_mac}</span>
                <span className="text-muted">{c.client_ip ?? "—"}</span>
                <span className="text-muted">{c.still_present ? "aktiv" : `bis ${c.last_seen_at}`}</span>
              </div>
            ))}
          </div>
        </div>
      )}
    </div>
  );
}
