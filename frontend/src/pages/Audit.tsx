import { useEffect, useState } from "react";
import { api } from "../api/client";

interface AuditLog {
  id: string;
  action: string;
  target_type: string;
  target_id: string;
  detail: Record<string, unknown>;
}

export default function Audit() {
  const [logs, setLogs] = useState<AuditLog[]>([]);

  useEffect(() => {
    api.get("/audit").then((r) => setLogs(r.data));
  }, []);

  return (
    <div>
      <h1 className="text-lg font-semibold mb-4">Audit-Log</h1>
      <table className="w-full text-sm">
        <thead className="text-muted text-left border-b border-mborder">
          <tr>
            <th className="py-2">Aktion</th>
            <th>Ziel</th>
            <th>Details</th>
          </tr>
        </thead>
        <tbody>
          {logs.map((l) => (
            <tr key={l.id} className="border-b border-mborder align-top">
              <td className="py-2 font-mono text-xs">{l.action}</td>
              <td className="text-xs">
                {l.target_type} {l.target_id}
              </td>
              <td className="text-xs text-muted">{JSON.stringify(l.detail)}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
