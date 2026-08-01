import { useEffect, useState } from "react";
import { api } from "../api/client";

interface CloudflaredSettings {
  enabled: boolean;
  token_configured: boolean;
  connector_running: boolean;
  last_error: string;
}

export default function Settings() {
  const [cf, setCf] = useState<CloudflaredSettings | null>(null);
  const [token, setToken] = useState("");
  const [enabled, setEnabled] = useState(false);
  const [saving, setSaving] = useState(false);
  const [msg, setMsg] = useState<string | null>(null);

  async function load() {
    const { data } = await api.get("/settings/cloudflared");
    setCf(data);
    setEnabled(data.enabled);
  }

  useEffect(() => {
    load();
    const interval = setInterval(load, 10000);
    return () => clearInterval(interval);
  }, []);

  async function save(e: React.FormEvent) {
    e.preventDefault();
    setSaving(true);
    setMsg(null);
    try {
      const { data } = await api.put("/settings/cloudflared", {
        enabled,
        tunnel_token: token || null,
      });
      setCf(data);
      setToken("");
      setMsg("Gespeichert.");
    } catch (err: any) {
      setMsg(err?.response?.data?.detail ?? "Fehler beim Speichern");
    } finally {
      setSaving(false);
    }
  }

  return (
    <div>
      <h1 className="text-lg font-semibold mb-6">Einstellungen</h1>

      <div className="bg-panel border border-mborder rounded-lg p-5 max-w-lg">
        <div className="flex items-center gap-2 mb-1">
          <span>☁️</span>
          <h2 className="font-medium">Cloudflare Tunnel (Zugriff von außen)</h2>
        </div>
        <p className="text-muted text-xs mb-4">
          Alternative zur manuellen Portfreigabe: In{" "}
          <span className="text-mtext">Cloudflare Zero Trust → Networks → Tunnels</span> einen Tunnel anlegen, als{" "}
          <span className="text-mtext">Public Hostname</span> <code className="text-accent2">HTTP → frontend:80</code> eintragen,
          Token hier einfügen.
        </p>

        {cf && (
          <div className="flex items-center gap-2 mb-4 text-xs">
            <span
              className={`inline-block w-2 h-2 rounded-full ${
                !cf.enabled ? "bg-muted" : cf.connector_running ? "bg-ok" : "bg-warn"
              }`}
            />
            <span className="text-muted">
              {!cf.enabled
                ? "Deaktiviert"
                : cf.connector_running
                ? "Tunnel aktiv und verbunden"
                : "Aktiviert, wartet auf Verbindung…"}
            </span>
            {cf.last_error && <span className="text-down">— {cf.last_error}</span>}
          </div>
        )}

        <form onSubmit={save} className="space-y-3">
          <input
            className="w-full bg-panel2 rounded px-3 py-2 text-sm font-mono"
            placeholder={cf?.token_configured ? "Token gesetzt — zum Ändern neuen Token eingeben" : "Tunnel-Token"}
            type="password"
            value={token}
            onChange={(e) => setToken(e.target.value)}
          />
          <label className="flex items-center gap-2 text-sm">
            <input type="checkbox" checked={enabled} onChange={(e) => setEnabled(e.target.checked)} />
            Tunnel aktiv (cloudflared wird automatisch geladen und überwacht)
          </label>
          {msg && <div className="text-xs text-muted">{msg}</div>}
          <button
            className="bg-accent hover:bg-accent2 text-bg font-medium rounded px-4 py-2 text-sm"
            type="submit"
            disabled={saving}
          >
            Speichern
          </button>
        </form>
      </div>
    </div>
  );
}
