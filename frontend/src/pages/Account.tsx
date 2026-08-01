import { useState } from "react";
import { api } from "../api/client";

export default function Account() {
  const [currentPassword, setCurrentPassword] = useState("");
  const [newPassword, setNewPassword] = useState("");
  const [newPassword2, setNewPassword2] = useState("");
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState<{ type: "ok" | "error"; text: string } | null>(null);

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    setMsg(null);
    if (newPassword !== newPassword2) {
      setMsg({ type: "error", text: "Neue Passwörter stimmen nicht überein" });
      return;
    }
    setBusy(true);
    try {
      await api.post("/auth/change-password", { current_password: currentPassword, new_password: newPassword });
      setMsg({ type: "ok", text: "Passwort geändert." });
      setCurrentPassword("");
      setNewPassword("");
      setNewPassword2("");
    } catch (err: any) {
      setMsg({ type: "error", text: err?.response?.data?.detail ?? "Fehler beim Ändern" });
    } finally {
      setBusy(false);
    }
  }

  return (
    <div>
      <h1 className="text-lg font-semibold mb-6">Mein Konto</h1>

      <div className="bg-panel border border-mborder rounded-lg p-5 max-w-md">
        <h2 className="font-medium mb-4">Passwort ändern</h2>
        <form onSubmit={submit} className="space-y-3">
          <input
            className="w-full bg-panel2 rounded px-3 py-2 text-sm"
            type="password"
            placeholder="Aktuelles Passwort"
            value={currentPassword}
            onChange={(e) => setCurrentPassword(e.target.value)}
            required
          />
          <input
            className="w-full bg-panel2 rounded px-3 py-2 text-sm"
            type="password"
            placeholder="Neues Passwort (mind. 8 Zeichen)"
            value={newPassword}
            onChange={(e) => setNewPassword(e.target.value)}
            minLength={8}
            required
          />
          <input
            className="w-full bg-panel2 rounded px-3 py-2 text-sm"
            type="password"
            placeholder="Neues Passwort wiederholen"
            value={newPassword2}
            onChange={(e) => setNewPassword2(e.target.value)}
            minLength={8}
            required
          />
          {msg && <div className={`text-xs ${msg.type === "ok" ? "text-ok" : "text-down"}`}>{msg.text}</div>}
          <button
            className="bg-accent hover:bg-accent2 text-bg font-medium rounded px-4 py-2 text-sm"
            type="submit"
            disabled={busy}
          >
            Speichern
          </button>
        </form>
      </div>
    </div>
  );
}
