import { useEffect, useState } from "react";
import { api } from "../api/client";

interface Vlan {
  id: string;
  vlan_id: number;
  name: string;
  color: string;
}

interface DeviceGroup {
  id: string;
  name: string;
}

interface PlanItem {
  port_pattern: string;
  vlan_id: string;
  tag_mode: string;
}

interface PreviewRow {
  device_id: string;
  device_identity: string;
  port_name: string;
  vlan_name: string;
  vlan_numeric_id: number;
  tag_mode: string;
}

export default function Vlans() {
  const [vlans, setVlans] = useState<Vlan[]>([]);
  const [groups, setGroups] = useState<DeviceGroup[]>([]);
  const [newVlanId, setNewVlanId] = useState("");
  const [newVlanName, setNewVlanName] = useState("");

  const [groupId, setGroupId] = useState("");
  const [plan, setPlan] = useState<PlanItem[]>([{ port_pattern: "", vlan_id: "", tag_mode: "tagged" }]);
  const [preview, setPreview] = useState<PreviewRow[] | null>(null);
  const [rolloutResult, setRolloutResult] = useState<string | null>(null);

  async function load() {
    const [v, g] = await Promise.all([api.get("/vlans"), api.get("/devices/groups/all")]);
    setVlans(v.data);
    setGroups(g.data);
  }

  useEffect(() => {
    load();
  }, []);

  async function createVlan(e: React.FormEvent) {
    e.preventDefault();
    await api.post("/vlans", { vlan_id: parseInt(newVlanId, 10), name: newVlanName });
    setNewVlanId("");
    setNewVlanName("");
    load();
  }

  function updatePlanItem(idx: number, patch: Partial<PlanItem>) {
    setPlan((p) => p.map((item, i) => (i === idx ? { ...item, ...patch } : item)));
  }

  async function runDryRun() {
    setRolloutResult(null);
    const { data } = await api.post("/vlans/rollout", {
      device_group_id: groupId,
      plan: plan.filter((p) => p.port_pattern && p.vlan_id),
      dry_run: true,
    });
    setPreview(data);
  }

  async function startRollout() {
    const { data } = await api.post("/vlans/rollout", {
      device_group_id: groupId,
      plan: plan.filter((p) => p.port_pattern && p.vlan_id),
      dry_run: false,
      canary_count: 2,
      canary_wait_seconds: 300,
    });
    setRolloutResult(`Rollout gestartet — Job ${data.job_id} (${data.device_count} Geräte)`);
    setPreview(null);
  }

  return (
    <div>
      <h1 className="text-lg font-semibold mb-4">VLANs</h1>

      <div className="grid grid-cols-3 gap-6 mb-8">
        <div>
          <h2 className="font-medium mb-2 text-sm text-mtext">VLAN-Katalog</h2>
          <table className="w-full text-sm mb-3">
            <tbody>
              {vlans.map((v) => (
                <tr key={v.id} className="border-b border-mborder">
                  <td className="py-1.5">
                    <span className="inline-block w-2.5 h-2.5 rounded-full mr-2" style={{ backgroundColor: v.color }} />
                    {v.vlan_id}
                  </td>
                  <td>{v.name}</td>
                </tr>
              ))}
            </tbody>
          </table>
          <form onSubmit={createVlan} className="bg-panel border border-mborder rounded-lg p-3 space-y-2">
            <input className="w-full bg-panel2 rounded px-2 py-1.5 text-sm" placeholder="VLAN-ID (z.B. 20)" value={newVlanId} onChange={(e) => setNewVlanId(e.target.value)} />
            <input className="w-full bg-panel2 rounded px-2 py-1.5 text-sm" placeholder="Name (z.B. Gäste-WLAN)" value={newVlanName} onChange={(e) => setNewVlanName(e.target.value)} />
            <button className="bg-ok hover:opacity-90 rounded px-3 py-1.5 text-sm w-full" type="submit">
              VLAN anlegen
            </button>
          </form>
        </div>

        <div className="col-span-2">
          <h2 className="font-medium mb-2 text-sm text-mtext">Gemeinsamer VLAN-Rollout auf eine Gerätegruppe</h2>
          <select className="bg-panel2 rounded px-2 py-1.5 text-sm mb-3" value={groupId} onChange={(e) => setGroupId(e.target.value)}>
            <option value="">Gerätegruppe wählen…</option>
            {groups.map((g) => (
              <option key={g.id} value={g.id}>
                {g.name}
              </option>
            ))}
          </select>

          <div className="space-y-2 mb-3">
            {plan.map((item, idx) => (
              <div key={idx} className="flex gap-2">
                <input
                  className="flex-1 bg-panel2 rounded px-2 py-1.5 text-sm"
                  placeholder="Port-Muster (z.B. ether2-ether8 oder wlan1)"
                  value={item.port_pattern}
                  onChange={(e) => updatePlanItem(idx, { port_pattern: e.target.value })}
                />
                <select className="bg-panel2 rounded px-2 py-1.5 text-sm" value={item.vlan_id} onChange={(e) => updatePlanItem(idx, { vlan_id: e.target.value })}>
                  <option value="">VLAN…</option>
                  {vlans.map((v) => (
                    <option key={v.id} value={v.id}>
                      {v.vlan_id} — {v.name}
                    </option>
                  ))}
                </select>
                <select className="bg-panel2 rounded px-2 py-1.5 text-sm" value={item.tag_mode} onChange={(e) => updatePlanItem(idx, { tag_mode: e.target.value })}>
                  <option value="tagged">tagged</option>
                  <option value="untagged">untagged</option>
                  <option value="pvid">pvid</option>
                </select>
              </div>
            ))}
            <button
              className="text-sm text-accent hover:text-accent2"
              onClick={() => setPlan((p) => [...p, { port_pattern: "", vlan_id: "", tag_mode: "tagged" }])}
            >
              + Zeile hinzufügen
            </button>
          </div>

          <div className="flex gap-2 mb-4">
            <button onClick={runDryRun} className="bg-panel2 hover:bg-mborder rounded px-3 py-1.5 text-sm" disabled={!groupId}>
              Vorschau (Dry-Run)
            </button>
            {preview && (
              <button onClick={startRollout} className="bg-ok hover:opacity-90 rounded px-3 py-1.5 text-sm">
                Rollout auf {new Set(preview.map((p) => p.device_id)).size} Geräte starten
              </button>
            )}
          </div>

          {rolloutResult && <div className="text-ok text-sm mb-3">{rolloutResult}</div>}

          {preview && (
            <table className="w-full text-sm">
              <thead className="text-muted text-left border-b border-mborder">
                <tr>
                  <th className="py-2">Gerät</th>
                  <th>Port</th>
                  <th>VLAN</th>
                  <th>Modus</th>
                </tr>
              </thead>
              <tbody>
                {preview.map((row, i) => (
                  <tr key={i} className="border-b border-mborder">
                    <td className="py-1.5">{row.device_identity}</td>
                    <td>{row.port_name}</td>
                    <td>
                      {row.vlan_numeric_id} — {row.vlan_name}
                    </td>
                    <td>{row.tag_mode}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </div>
      </div>
    </div>
  );
}
