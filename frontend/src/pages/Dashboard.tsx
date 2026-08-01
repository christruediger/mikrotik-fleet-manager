import { useEffect, useState } from "react";
import { api } from "../api/client";

interface SiteOverview {
  site_id: string;
  site_name: string;
  device_count: number;
  ok_count: number;
  warn_count: number;
  down_count: number;
  pending_count: number;
}

interface Overview {
  sites: SiteOverview[];
  total_devices: number;
  total_ok: number;
  total_warn: number;
  total_down: number;
  total_pending: number;
}

function borderColor(s: SiteOverview): string {
  if (s.down_count > 0) return "border-l-down";
  if (s.warn_count > 0) return "border-l-warn";
  if (s.pending_count > 0) return "border-l-accent2";
  return "border-l-ok";
}

export default function Dashboard() {
  const [overview, setOverview] = useState<Overview | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    api
      .get("/dashboard/overview")
      .then((r) => setOverview(r.data))
      .catch((err) => setError(err?.response?.data?.detail ?? err?.message ?? "Unbekannter Fehler"));
  }, []);

  if (error) {
    return (
      <div className="text-down text-sm bg-panel border border-mborder rounded-lg p-4 max-w-lg">
        Übersicht konnte nicht geladen werden: {error}
      </div>
    );
  }

  if (!overview) return <div className="text-muted text-sm">Lade Übersicht…</div>;

  return (
    <div>
      <h1 className="text-lg font-semibold mb-4">Übersicht</h1>

      <div className="flex gap-2 mb-6 flex-wrap">
        <span className="bg-panel border border-mborder rounded-full px-3 py-1 text-xs">
          <span className="text-ok font-medium">{overview.total_ok}</span> OK
        </span>
        <span className="bg-panel border border-mborder rounded-full px-3 py-1 text-xs">
          <span className="text-warn font-medium">{overview.total_warn}</span> Warnung
        </span>
        <span className="bg-panel border border-mborder rounded-full px-3 py-1 text-xs">
          <span className="text-down font-medium">{overview.total_down}</span> Down
        </span>
        <span className="bg-panel border border-mborder rounded-full px-3 py-1 text-xs">
          <span className="text-accent2 font-medium">{overview.total_pending}</span> Ausstehend
        </span>
        <span className="bg-panel border border-mborder rounded-full px-3 py-1 text-xs text-muted">
          {overview.total_devices} Geräte gesamt
        </span>
      </div>

      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-4">
        {overview.sites.map((s) => (
          <div key={s.site_id} className={`bg-panel border border-mborder border-l-4 ${borderColor(s)} rounded-lg p-4`}>
            <div className="flex items-center justify-between mb-2">
              <div className="font-semibold">{s.site_name}</div>
              <div className="text-xs text-muted">{s.device_count} Geräte</div>
            </div>
            <div className="flex gap-3 text-xs">
              <span className="text-ok">{s.ok_count} OK</span>
              {s.warn_count > 0 && <span className="text-warn">{s.warn_count} Warnung</span>}
              {s.down_count > 0 && <span className="text-down">{s.down_count} Down</span>}
              {s.pending_count > 0 && <span className="text-accent2">{s.pending_count} ausstehend</span>}
            </div>
          </div>
        ))}
        {overview.sites.length === 0 && <div className="text-muted text-sm">Noch keine Standorte angelegt.</div>}
      </div>
    </div>
  );
}
