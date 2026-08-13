import { useEffect, useRef, useState } from "react";
import { api } from "../api/client";

interface Site {
  id: string;
  name: string;
}
interface Placement {
  id: string;
  label: string;
}
interface Device {
  id: string;
  identity: string;
  mac_address: string;
  placement_id: string | null;
}
interface WifiNetwork {
  id: string;
  name: string;
  ssid: string;
  security_mode: string;
  passphrase_configured: boolean;
  vlan_id: string | null;
  band: string;
  hidden_ssid: boolean;
  client_isolation: boolean;
  enabled: boolean;
}
interface RadioConfig {
  id: string;
  device_id: string;
  band: string;
  radio_interface_name: string;
  channel_band_string: string;
  channel: number | null;
  channel_width_mhz: number;
  tx_power_dbm: number | null;
  enabled: boolean;
  last_pushed_at: string | null;
  last_push_error: string;
}
interface SsidAssignment {
  id: string;
  device_id: string;
  wifi_network_id: string;
  wifi_network_name: string;
  ssid: string;
}
interface FloorPlan {
  id: string;
  site_id: string;
  name: string;
  width_px: number;
  height_px: number;
}
interface MapPosition {
  device_id: string;
  floor_plan_id: string;
  x: number;
  y: number;
}
interface Vlan {
  id: string;
  name: string;
  vlan_id: number;
}

const SECURITY_LABELS: Record<string, string> = {
  open: "Offen (kein Passwort)",
  wpa2_psk: "WPA2-PSK",
  wpa3_psk: "WPA3-PSK",
  wpa2_wpa3_psk: "WPA2/WPA3-PSK (gemischt)",
};

const BAND_LABELS: Record<string, string> = { "2ghz": "2,4 GHz", "5ghz": "5 GHz", both: "Beide Bänder" };

export default function Wifi() {
  const [sites, setSites] = useState<Site[]>([]);
  const [siteId, setSiteId] = useState<string>("");
  const [devices, setDevices] = useState<Device[]>([]);
  const [networks, setNetworks] = useState<WifiNetwork[]>([]);
  const [vlans, setVlans] = useState<Vlan[]>([]);
  const [radiosByDevice, setRadiosByDevice] = useState<Record<string, RadioConfig[]>>({});
  const [assignmentsByDevice, setAssignmentsByDevice] = useState<Record<string, SsidAssignment[]>>({});
  const [floorPlans, setFloorPlans] = useState<FloorPlan[]>([]);
  const [positions, setPositions] = useState<MapPosition[]>([]);
  const [floorPlanImageUrl, setFloorPlanImageUrl] = useState<string | null>(null);
  const [msg, setMsg] = useState<string | null>(null);

  const [nName, setNName] = useState("");
  const [nSsid, setNSsid] = useState("");
  const [nSecurity, setNSecurity] = useState("wpa2_psk");
  const [nPassphrase, setNPassphrase] = useState("");
  const [nBand, setNBand] = useState("both");
  const [nVlan, setNVlan] = useState("");
  const [nHidden, setNHidden] = useState(false);
  const [nIsolation, setNIsolation] = useState(false);

  async function loadSites() {
    const { data } = await api.get("/sites");
    setSites(data);
    if (!siteId && data.length) setSiteId(data[0].id);
  }
  async function loadNetworks() {
    const { data } = await api.get("/wifi/networks");
    setNetworks(data);
  }
  async function loadVlans() {
    const { data } = await api.get("/vlans");
    setVlans(data);
  }

  async function loadSiteData(sid: string) {
    const [placementsRes, floorPlansRes, positionsRes] = await Promise.all([
      api.get(`/sites/${sid}/placements`),
      api.get(`/wifi/sites/${sid}/floor-plans`),
      api.get(`/wifi/sites/${sid}/map-positions`),
    ]);
    setFloorPlans(floorPlansRes.data);
    setPositions(positionsRes.data);

    const placementIds = new Set(placementsRes.data.map((p: Placement) => p.id));
    const { data: allDevices } = await api.get("/devices");
    const siteDevices = allDevices.filter((d: Device) => d.placement_id && placementIds.has(d.placement_id));
    setDevices(siteDevices);

    const radios: Record<string, RadioConfig[]> = {};
    const assigns: Record<string, SsidAssignment[]> = {};
    for (const d of siteDevices) {
      const [rRes, aRes] = await Promise.all([
        api.get(`/wifi/devices/${d.id}/radios`),
        api.get(`/wifi/devices/${d.id}/ssid-assignments`),
      ]);
      radios[d.id] = rRes.data;
      assigns[d.id] = aRes.data;
    }
    setRadiosByDevice(radios);
    setAssignmentsByDevice(assigns);
  }

  useEffect(() => {
    loadSites();
    loadNetworks();
    loadVlans();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  useEffect(() => {
    if (siteId) loadSiteData(siteId);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [siteId]);

  const activeFloorPlan = floorPlans[0];

  useEffect(() => {
    if (!activeFloorPlan) {
      setFloorPlanImageUrl(null);
      return;
    }
    let objectUrl: string | null = null;
    api.get(`/wifi/floor-plans/${activeFloorPlan.id}/image`, { responseType: "blob" }).then((res) => {
      objectUrl = URL.createObjectURL(res.data);
      setFloorPlanImageUrl(objectUrl);
    });
    return () => {
      if (objectUrl) URL.revokeObjectURL(objectUrl);
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [activeFloorPlan?.id]);

  async function createNetwork(e: React.FormEvent) {
    e.preventDefault();
    try {
      await api.post("/wifi/networks", {
        name: nName,
        ssid: nSsid,
        security_mode: nSecurity,
        passphrase: nSecurity === "open" ? null : nPassphrase,
        band: nBand,
        vlan_id: nVlan || null,
        hidden_ssid: nHidden,
        client_isolation: nIsolation,
      });
      setNName("");
      setNSsid("");
      setNPassphrase("");
      loadNetworks();
      setMsg("SSID angelegt.");
    } catch (err: any) {
      setMsg(err?.response?.data?.detail ?? "Fehler beim Anlegen");
    }
  }

  async function deleteNetwork(id: string) {
    if (!confirm("SSID wirklich löschen? Erst nach erneutem 'Push' verschwindet sie auch live von den APs.")) return;
    await api.delete(`/wifi/networks/${id}`);
    loadNetworks();
  }

  async function toggleAssignment(deviceId: string, networkId: string, assigned: SsidAssignment | undefined) {
    if (assigned) {
      await api.delete(`/wifi/devices/${deviceId}/ssid-assignments/${assigned.id}`);
    } else {
      await api.post(`/wifi/devices/${deviceId}/ssid-assignments?wifi_network_id=${networkId}`);
    }
    loadSiteData(siteId);
  }

  async function updateRadio(deviceId: string, band: string, patch: Partial<RadioConfig>) {
    await api.put(`/wifi/devices/${deviceId}/radios/${band}`, patch);
    loadSiteData(siteId);
  }

  async function pushDevice(deviceId: string) {
    await api.post(`/wifi/devices/${deviceId}/push`);
    setMsg("Konfiguration wird ausgerollt — Status siehe Audit-Log.");
  }

  async function planChannels() {
    const { data } = await api.post(`/wifi/sites/${siteId}/plan-channels`);
    setMsg(`${data.length} Kanal-Zuweisungen berechnet — pro Gerät 'Konfiguration ausrollen' klicken, um sie live zu übernehmen.`);
    loadSiteData(siteId);
  }

  const fileInputRef = useRef<HTMLInputElement>(null);
  async function uploadFloorPlan(e: React.ChangeEvent<HTMLInputElement>) {
    const file = e.target.files?.[0];
    if (!file || !siteId) return;
    const img = new Image();
    const objectUrl = URL.createObjectURL(file);
    img.onload = async () => {
      const form = new FormData();
      form.append("name", file.name);
      form.append("width_px", String(img.naturalWidth));
      form.append("height_px", String(img.naturalHeight));
      form.append("file", file);
      await api.post(`/wifi/sites/${siteId}/floor-plans`, form);
      URL.revokeObjectURL(objectUrl);
      if (fileInputRef.current) fileInputRef.current.value = "";
      loadSiteData(siteId);
    };
    img.src = objectUrl;
  }

  const dragDeviceId = useRef<string | null>(null);
  function startDrag(deviceId: string) {
    dragDeviceId.current = deviceId;
  }
  async function onMapDrop(e: React.MouseEvent<HTMLDivElement>) {
    if (!dragDeviceId.current || !activeFloorPlan) return;
    const rect = e.currentTarget.getBoundingClientRect();
    const x = ((e.clientX - rect.left) / rect.width) * activeFloorPlan.width_px;
    const y = ((e.clientY - rect.top) / rect.height) * activeFloorPlan.height_px;
    await api.put(`/wifi/devices/${dragDeviceId.current}/map-position`, { floor_plan_id: activeFloorPlan.id, x, y });
    dragDeviceId.current = null;
    loadSiteData(siteId);
  }

  const positionedDeviceIds = new Set(positions.map((p) => p.device_id));

  return (
    <div>
      <h1 className="text-lg font-semibold mb-1">WLAN</h1>
      <p className="text-muted text-sm mb-4">
        SSIDs anlegen, auf Access Points ausrollen, Kanäle planen und APs auf dem Grundriss platzieren — direkte
        Einzelkonfiguration je Gerät (kein CAPsMAN), für RouterOS-7-Geräte mit wifiwave2 (z. B. hAP ax).
      </p>

      <div className="flex gap-2 mb-6 flex-wrap">
        {sites.map((s) => (
          <button
            key={s.id}
            onClick={() => setSiteId(s.id)}
            className={`px-3 py-1.5 rounded text-sm ${
              siteId === s.id ? "bg-accent text-bg" : "bg-panel border border-mborder hover:bg-panel2"
            }`}
          >
            {s.name}
          </button>
        ))}
      </div>

      {msg && <div className="bg-panel border border-mborder rounded-lg px-4 py-2 text-sm mb-4">{msg}</div>}

      <div className="grid grid-cols-3 gap-6 mb-8">
        <div className="col-span-2">
          <h2 className="font-medium text-sm mb-2">SSIDs (organisationsweit)</h2>
          <table className="w-full text-sm">
            <thead className="text-muted text-left border-b border-mborder">
              <tr>
                <th className="py-2">Name</th>
                <th>SSID</th>
                <th>Security</th>
                <th>Band</th>
                <th>VLAN</th>
                <th></th>
              </tr>
            </thead>
            <tbody>
              {networks.map((n) => (
                <tr key={n.id} className="border-b border-mborder">
                  <td className="py-1.5">{n.name}</td>
                  <td className="font-mono text-xs">{n.ssid}</td>
                  <td className="text-xs">{SECURITY_LABELS[n.security_mode] ?? n.security_mode}</td>
                  <td className="text-xs">{BAND_LABELS[n.band] ?? n.band}</td>
                  <td className="text-xs">{vlans.find((v) => v.id === n.vlan_id)?.name ?? "—"}</td>
                  <td className="text-right">
                    <button onClick={() => deleteNetwork(n.id)} className="text-xs text-down hover:underline">
                      Löschen
                    </button>
                  </td>
                </tr>
              ))}
              {networks.length === 0 && (
                <tr>
                  <td colSpan={6} className="text-muted py-2">
                    Noch keine SSIDs angelegt.
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </div>

        <form onSubmit={createNetwork} className="bg-panel border border-mborder rounded-lg p-4 space-y-2">
          <h2 className="font-medium text-sm mb-1">Neue SSID</h2>
          <input
            className="w-full bg-panel2 rounded px-3 py-2 text-sm"
            placeholder="Interner Name (z.B. Mitarbeiter-WLAN)"
            value={nName}
            onChange={(e) => setNName(e.target.value)}
            required
          />
          <input
            className="w-full bg-panel2 rounded px-3 py-2 text-sm font-mono"
            placeholder="SSID (max. 32 Zeichen)"
            maxLength={32}
            value={nSsid}
            onChange={(e) => setNSsid(e.target.value)}
            required
          />
          <select className="w-full bg-panel2 rounded px-3 py-2 text-sm" value={nSecurity} onChange={(e) => setNSecurity(e.target.value)}>
            {Object.entries(SECURITY_LABELS).map(([k, l]) => (
              <option key={k} value={k}>
                {l}
              </option>
            ))}
          </select>
          {nSecurity !== "open" && (
            <input
              className="w-full bg-panel2 rounded px-3 py-2 text-sm font-mono"
              type="password"
              placeholder="Passphrase (mind. 8 Zeichen)"
              value={nPassphrase}
              onChange={(e) => setNPassphrase(e.target.value)}
            />
          )}
          <select className="w-full bg-panel2 rounded px-3 py-2 text-sm" value={nBand} onChange={(e) => setNBand(e.target.value)}>
            {Object.entries(BAND_LABELS).map(([k, l]) => (
              <option key={k} value={k}>
                {l}
              </option>
            ))}
          </select>
          <select className="w-full bg-panel2 rounded px-3 py-2 text-sm" value={nVlan} onChange={(e) => setNVlan(e.target.value)}>
            <option value="">Kein VLAN (Standard-Bridge)</option>
            {vlans.map((v) => (
              <option key={v.id} value={v.id}>
                {v.name} ({v.vlan_id})
              </option>
            ))}
          </select>
          <label className="flex items-center gap-2 text-xs">
            <input type="checkbox" checked={nHidden} onChange={(e) => setNHidden(e.target.checked)} /> SSID verstecken
          </label>
          <label className="flex items-center gap-2 text-xs">
            <input type="checkbox" checked={nIsolation} onChange={(e) => setNIsolation(e.target.checked)} /> Client-Isolation
            (z. B. Gäste-WLAN)
          </label>
          <button className="w-full bg-accent hover:bg-accent2 text-bg font-medium rounded py-2 text-sm" type="submit">
            Anlegen
          </button>
        </form>
      </div>

      <div className="mb-8">
        <div className="flex items-center justify-between mb-2">
          <h2 className="font-medium text-sm">Access Points am Standort ({devices.length})</h2>
          <button onClick={planChannels} className="bg-panel2 hover:bg-mborder border border-mborder rounded px-3 py-1.5 text-xs">
            Kanäle automatisch optimieren
          </button>
        </div>
        <div className="space-y-3">
          {devices.map((d) => (
            <div key={d.id} className="bg-panel border border-mborder rounded-lg p-4">
              <div className="flex items-center justify-between mb-3">
                <div>
                  <span className="font-medium">{d.identity}</span>{" "}
                  <span className="font-mono text-xs text-muted">{d.mac_address}</span>
                </div>
                <button
                  onClick={() => pushDevice(d.id)}
                  className="bg-ok hover:opacity-90 text-bg rounded px-3 py-1.5 text-xs font-medium"
                >
                  Konfiguration ausrollen
                </button>
              </div>

              <div className="grid grid-cols-2 gap-4 mb-3">
                {(["2ghz", "5ghz"] as const).map((band) => {
                  const radio = (radiosByDevice[d.id] || []).find((r) => r.band === band);
                  return (
                    <div key={band} className="bg-panel2 rounded p-3">
                      <div className="text-xs text-muted mb-2">{BAND_LABELS[band]}</div>
                      <div className="grid grid-cols-2 gap-2">
                        <input
                          className="bg-panel rounded px-2 py-1 text-xs"
                          placeholder="Interface (z.B. wifi1)"
                          defaultValue={radio?.radio_interface_name ?? ""}
                          onBlur={(e) => updateRadio(d.id, band, { radio_interface_name: e.target.value })}
                        />
                        <input
                          className="bg-panel rounded px-2 py-1 text-xs"
                          placeholder="Bandstring (z.B. 5ghz-ax)"
                          defaultValue={radio?.channel_band_string ?? ""}
                          onBlur={(e) => updateRadio(d.id, band, { channel_band_string: e.target.value })}
                        />
                        <input
                          className="bg-panel rounded px-2 py-1 text-xs"
                          type="number"
                          placeholder="Kanal"
                          defaultValue={radio?.channel ?? ""}
                          onBlur={(e) =>
                            updateRadio(d.id, band, { channel: e.target.value ? parseInt(e.target.value, 10) : null })
                          }
                        />
                        <input
                          className="bg-panel rounded px-2 py-1 text-xs"
                          type="number"
                          placeholder="Breite MHz"
                          defaultValue={radio?.channel_width_mhz ?? 20}
                          onBlur={(e) => updateRadio(d.id, band, { channel_width_mhz: parseInt(e.target.value, 10) || 20 })}
                        />
                      </div>
                      {radio?.last_push_error && <div className="text-down text-[10px] mt-1">{radio.last_push_error}</div>}
                    </div>
                  );
                })}
              </div>

              <div className="flex flex-wrap gap-2">
                {networks.map((n) => {
                  const assigned = (assignmentsByDevice[d.id] || []).find((a) => a.wifi_network_id === n.id);
                  return (
                    <button
                      key={n.id}
                      onClick={() => toggleAssignment(d.id, n.id, assigned)}
                      className={`text-xs rounded-full px-3 py-1 border ${
                        assigned ? "bg-accent text-bg border-accent" : "border-mborder text-muted hover:border-accent2"
                      }`}
                    >
                      {n.ssid}
                    </button>
                  );
                })}
                {networks.length === 0 && <span className="text-xs text-muted">Erst eine SSID anlegen, um sie hier zuzuweisen.</span>}
              </div>
            </div>
          ))}
          {devices.length === 0 && (
            <div className="text-muted text-sm">Keine Access Points an diesem Standort (Gerät braucht einen Einbauort hier).</div>
          )}
        </div>
      </div>

      <div>
        <div className="flex items-center justify-between mb-2">
          <h2 className="font-medium text-sm">Grundriss & AP-Karte</h2>
          <label className="bg-panel2 hover:bg-mborder border border-mborder rounded px-3 py-1.5 text-xs cursor-pointer">
            Grundriss hochladen
            <input ref={fileInputRef} type="file" accept="image/*" className="hidden" onChange={uploadFloorPlan} />
          </label>
        </div>

        {!activeFloorPlan && <div className="text-muted text-sm">Noch kein Grundriss hochgeladen.</div>}

        {activeFloorPlan && (
          <div className="flex gap-4">
            <div
              className="relative bg-panel border border-mborder rounded-lg overflow-hidden shrink-0"
              style={{ width: 600, height: (600 / activeFloorPlan.width_px) * activeFloorPlan.height_px || 400 }}
              onMouseUp={onMapDrop}
            >
              {floorPlanImageUrl && (
                <img
                  src={floorPlanImageUrl}
                  alt={activeFloorPlan.name}
                  className="absolute inset-0 w-full h-full object-fill"
                  draggable={false}
                />
              )}
              {positions
                .filter((p) => p.floor_plan_id === activeFloorPlan.id)
                .map((p) => {
                  const device = devices.find((d) => d.id === p.device_id);
                  const leftPct = (p.x / activeFloorPlan.width_px) * 100;
                  const topPct = (p.y / activeFloorPlan.height_px) * 100;
                  return (
                    <div
                      key={p.device_id}
                      title={device?.identity}
                      className="absolute w-5 h-5 -ml-2.5 -mt-2.5 rounded-full bg-accent border-2 border-bg text-[9px] flex items-center justify-center text-bg font-bold cursor-move"
                      style={{ left: `${leftPct}%`, top: `${topPct}%` }}
                      onMouseDown={() => startDrag(p.device_id)}
                    >
                      {device?.identity?.[0] ?? "?"}
                    </div>
                  );
                })}
            </div>

            <div className="flex-1">
              <div className="text-xs text-muted mb-2">
                AP unten anklicken (Maustaste gedrückt halten), dann auf der Karte loslassen, um es zu platzieren. Bereits
                platzierte APs (Punkte auf der Karte) lassen sich genauso neu positionieren.
              </div>
              <div className="space-y-1">
                {devices
                  .filter((d) => !positionedDeviceIds.has(d.id))
                  .map((d) => (
                    <div
                      key={d.id}
                      onMouseDown={() => startDrag(d.id)}
                      className="text-xs bg-panel2 border border-mborder rounded px-2 py-1.5 cursor-move"
                    >
                      {d.identity}
                    </div>
                  ))}
                {devices.length > 0 && devices.every((d) => positionedDeviceIds.has(d.id)) && (
                  <div className="text-xs text-muted">Alle APs sind bereits platziert.</div>
                )}
              </div>
            </div>
          </div>
        )}
      </div>
    </div>
  );
}
