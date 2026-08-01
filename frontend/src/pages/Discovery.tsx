import { useEffect, useState } from "react";
import { api } from "../api/client";

interface DiscoveryEvent {
  id: string;
  mac_address: string;
  source: string;
  identity_seen: string;
  ip_seen: string;
  platform_seen: string;
  matched_device_id: string | null;
}

export default function Discovery() {
  const [events, setEvents] = useState<DiscoveryEvent[]>([]);

  async function load() {
    const { data } = await api.get("/discovery/events");
    setEvents(data);
  }

  useEffect(() => {
    load();
    const interval = setInterval(load, 10000);
    return () => clearInterval(interval);
  }, []);

  return (
    <div>
      <h1 className="text-lg font-semibold mb-2">Provisionierung — Discovery-Events</h1>
      <p className="text-muted text-sm mb-4">
        Zeigt alle über MNDP-Broadcast (Werksgeräte im Management-VLAN) oder Zero-Touch-Boot-Callback erkannten Geräte.
        Ein vorregistriertes Gerät (Status "pending" unter Geräte) wird bei Treffer automatisch provisioniert.
      </p>
      <table className="w-full text-sm">
        <thead className="text-muted text-left border-b border-mborder">
          <tr>
            <th className="py-2">Quelle</th>
            <th>MAC</th>
            <th>Identity (Werk)</th>
            <th>IP</th>
            <th>Plattform</th>
            <th>Zugeordnet</th>
          </tr>
        </thead>
        <tbody>
          {events.map((e) => (
            <tr key={e.id} className="border-b border-mborder">
              <td className="py-2">{e.source}</td>
              <td className="font-mono text-xs">{e.mac_address}</td>
              <td>{e.identity_seen || "—"}</td>
              <td>{e.ip_seen || "—"}</td>
              <td>{e.platform_seen || "—"}</td>
              <td>{e.matched_device_id ? "✓ vorregistriert" : "unbekanntes Gerät"}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
