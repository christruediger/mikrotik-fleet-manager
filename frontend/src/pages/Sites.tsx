import { useEffect, useState } from "react";
import { api } from "../api/client";

interface Site {
  id: string;
  name: string;
  address: string;
}

interface Placement {
  id: string;
  label: string;
  kind: string;
  notes: string;
}

export default function Sites() {
  const [sites, setSites] = useState<Site[]>([]);
  const [selectedSite, setSelectedSite] = useState<string | null>(null);
  const [placements, setPlacements] = useState<Placement[]>([]);
  const [newSiteName, setNewSiteName] = useState("");
  const [newSiteAddress, setNewSiteAddress] = useState("");
  const [newPlacementLabel, setNewPlacementLabel] = useState("");
  const [newPlacementKind, setNewPlacementKind] = useState("rack");

  async function loadSites() {
    const { data } = await api.get("/sites");
    setSites(data);
    if (!selectedSite && data.length) setSelectedSite(data[0].id);
  }

  async function loadPlacements(siteId: string) {
    const { data } = await api.get(`/sites/${siteId}/placements`);
    setPlacements(data);
  }

  useEffect(() => {
    loadSites();
  }, []);

  useEffect(() => {
    if (selectedSite) loadPlacements(selectedSite);
  }, [selectedSite]);

  async function createSite(e: React.FormEvent) {
    e.preventDefault();
    await api.post("/sites", { name: newSiteName, address: newSiteAddress });
    setNewSiteName("");
    setNewSiteAddress("");
    loadSites();
  }

  async function createPlacement(e: React.FormEvent) {
    e.preventDefault();
    if (!selectedSite) return;
    await api.post("/sites/placements", { site_id: selectedSite, label: newPlacementLabel, kind: newPlacementKind });
    setNewPlacementLabel("");
    loadPlacements(selectedSite);
  }

  return (
    <div className="grid grid-cols-3 gap-6">
      <div>
        <h1 className="text-lg font-semibold mb-3">Standorte</h1>
        <ul className="space-y-1 mb-4">
          {sites.map((s) => (
            <li key={s.id}>
              <button
                onClick={() => setSelectedSite(s.id)}
                className={`w-full text-left px-3 py-2 rounded text-sm ${selectedSite === s.id ? "bg-accent text-bg" : "bg-panel hover:bg-panel2"}`}
              >
                {s.name}
              </button>
            </li>
          ))}
        </ul>
        <form onSubmit={createSite} className="bg-panel border border-mborder rounded-lg p-3 space-y-2">
          <input className="w-full bg-panel2 rounded px-2 py-1.5 text-sm" placeholder="Neuer Standort" value={newSiteName} onChange={(e) => setNewSiteName(e.target.value)} />
          <input className="w-full bg-panel2 rounded px-2 py-1.5 text-sm" placeholder="Adresse" value={newSiteAddress} onChange={(e) => setNewSiteAddress(e.target.value)} />
          <button className="bg-ok hover:opacity-90 rounded px-3 py-1.5 text-sm w-full" type="submit">
            Anlegen
          </button>
        </form>
      </div>

      <div className="col-span-2">
        <h2 className="text-lg font-semibold mb-3">Einbauorte (Placements)</h2>
        <p className="text-muted text-sm mb-3">
          Jedes Gerät muss bei der Anlage einem Einbauort zugewiesen werden — z. B. Rack, Etage, Mast/Pole für Outdoor-APs.
        </p>
        <table className="w-full text-sm mb-4">
          <thead className="text-muted text-left border-b border-mborder">
            <tr>
              <th className="py-2">Bezeichnung</th>
              <th>Typ</th>
            </tr>
          </thead>
          <tbody>
            {placements.map((p) => (
              <tr key={p.id} className="border-b border-mborder">
                <td className="py-2">{p.label}</td>
                <td>{p.kind}</td>
              </tr>
            ))}
          </tbody>
        </table>

        {selectedSite && (
          <form onSubmit={createPlacement} className="bg-panel border border-mborder rounded-lg p-3 flex gap-2 max-w-md">
            <input className="flex-1 bg-panel2 rounded px-2 py-1.5 text-sm" placeholder="z.B. Serverraum, Rack 2, HE 12" value={newPlacementLabel} onChange={(e) => setNewPlacementLabel(e.target.value)} />
            <select className="bg-panel2 rounded px-2 py-1.5 text-sm" value={newPlacementKind} onChange={(e) => setNewPlacementKind(e.target.value)}>
              <option value="rack">Rack</option>
              <option value="room">Raum</option>
              <option value="pole">Mast/Pole</option>
              <option value="wall">Wand</option>
              <option value="outdoor">Outdoor</option>
              <option value="other">Sonstiges</option>
            </select>
            <button className="bg-ok hover:opacity-90 rounded px-3 py-1.5 text-sm" type="submit">
              +
            </button>
          </form>
        )}
      </div>
    </div>
  );
}
