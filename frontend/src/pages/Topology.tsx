import { useCallback, useEffect, useState } from "react";
import ReactFlow, { Background, Controls, Edge, MarkerType, Node } from "reactflow";
import "reactflow/dist/style.css";
import { api } from "../api/client";

interface TopoNode {
  device_id: string;
  identity: string;
  model: string;
  status: string;
  placement_label: string | null;
}

interface TopoEdge {
  id: string;
  device_a_id: string;
  device_a_port: string;
  device_b_id: string;
  device_b_port: string;
  source: string;
  manually_fixed: boolean;
}

const STATUS_BG: Record<string, string> = {
  active: "#064e3b",
  offline: "#450a0a",
  pending: "#451a03",
  degraded: "#431407",
};

export default function Topology() {
  const [nodes, setNodes] = useState<Node[]>([]);
  const [edges, setEdges] = useState<Edge[]>([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    let data;
    try {
      const res = await api.get("/topology");
      data = res.data;
      setError(null);
    } catch (err: any) {
      setError(err?.response?.data?.detail ?? err?.message ?? "Unbekannter Fehler");
      return;
    }
    const cols = 5;
    const rfNodes: Node[] = data.nodes.map((n: TopoNode, idx: number) => ({
      id: n.device_id,
      position: { x: (idx % cols) * 220, y: Math.floor(idx / cols) * 140 },
      data: { label: `${n.identity}\n${n.model}\n${n.placement_label ?? ""}` },
      style: {
        background: STATUS_BG[n.status] ?? "#1e293b",
        color: "#f1f5f9",
        border: "1px solid #334155",
        borderRadius: 8,
        padding: 10,
        whiteSpace: "pre-line",
        fontSize: 11,
      },
    }));
    const rfEdges: Edge[] = data.edges.map((e: TopoEdge) => ({
      id: e.id,
      source: e.device_a_id,
      target: e.device_b_id,
      label: `${e.device_a_port} ↔ ${e.device_b_port}`,
      animated: !e.manually_fixed,
      style: { stroke: e.manually_fixed ? "#22c55e" : "#64748b" },
      markerEnd: { type: MarkerType.ArrowClosed },
    }));
    setNodes(rfNodes);
    setEdges(rfEdges);
  }, []);

  useEffect(() => {
    load();
  }, [load]);

  async function refresh() {
    setLoading(true);
    await api.post("/topology/refresh");
    setTimeout(async () => {
      await load();
      setLoading(false);
    }, 8000);
  }

  return (
    <div className="h-full flex flex-col">
      <div className="flex items-center justify-between mb-4">
        <h1 className="text-lg font-semibold">Netzwerk-Topologie</h1>
        <button onClick={refresh} className="bg-accent hover:bg-accent2 rounded px-3 py-1.5 text-sm" disabled={loading}>
          {loading ? "Aktualisiere…" : "Neu erkennen (MNDP/LLDP)"}
        </button>
      </div>
      {error && (
        <div className="text-down text-sm bg-panel border border-mborder rounded-lg p-4 mb-4">
          Topologie konnte nicht geladen werden: {error}
        </div>
      )}
      <div className="flex-1 bg-panel border border-mborder rounded-lg" style={{ minHeight: 500 }}>
        <ReactFlow nodes={nodes} edges={edges} fitView>
          <Background color="#2a363f" gap={16} />
          <Controls />
        </ReactFlow>
      </div>
    </div>
  );
}
