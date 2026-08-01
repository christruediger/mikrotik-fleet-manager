import { useEffect, useState } from "react";
import { api } from "../api/client";
import { useAuthStore } from "../store/auth";

interface Member {
  membership_id: string;
  user_id: string;
  email: string;
  full_name: string;
  role: string;
  is_active: boolean;
  totp_enabled: boolean;
}

const ROLE_LABELS: Record<string, string> = {
  org_admin: "Admin",
  netadmin: "Techniker",
  viewer: "Read-only",
};

const ROLE_OPTIONS = [
  { value: "org_admin", label: "Admin — volle Kontrolle inkl. Nutzerverwaltung" },
  { value: "netadmin", label: "Techniker — Geräte, VLANs, Rollouts, Provisionierung" },
  { value: "viewer", label: "Read-only — nur ansehen" },
];

export default function Team() {
  const currentOrgId = useAuthStore((s) => s.currentOrgId);
  const [members, setMembers] = useState<Member[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);

  const [inviteEmail, setInviteEmail] = useState("");
  const [inviteName, setInviteName] = useState("");
  const [inviteRole, setInviteRole] = useState("netadmin");
  const [inviteBusy, setInviteBusy] = useState(false);
  const [inviteResult, setInviteResult] = useState<{ email: string; password: string | null; existed: boolean } | null>(
    null
  );
  const [resetResult, setResetResult] = useState<{ email: string; password: string } | null>(null);

  async function load() {
    if (!currentOrgId) return;
    setLoading(true);
    try {
      const { data } = await api.get(`/organizations/${currentOrgId}/members`);
      setMembers(data);
      setError(null);
    } catch (err: any) {
      setError(err?.response?.data?.detail ?? err?.message ?? "Unbekannter Fehler");
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    load();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [currentOrgId]);

  async function invite(e: React.FormEvent) {
    e.preventDefault();
    if (!currentOrgId) return;
    setInviteBusy(true);
    setError(null);
    setInviteResult(null);
    try {
      const { data } = await api.post(`/organizations/${currentOrgId}/invite`, {
        email: inviteEmail,
        full_name: inviteName,
        role: inviteRole,
      });
      setInviteResult({ email: inviteEmail, password: data.temporary_password, existed: data.already_existing_user });
      setInviteEmail("");
      setInviteName("");
      await load();
    } catch (err: any) {
      setError(err?.response?.data?.detail ?? err?.message ?? "Einladen fehlgeschlagen");
    } finally {
      setInviteBusy(false);
    }
  }

  async function changeRole(m: Member, role: string) {
    if (!currentOrgId) return;
    try {
      await api.patch(`/organizations/${currentOrgId}/members/${m.membership_id}`, { role });
      await load();
    } catch (err: any) {
      setError(err?.response?.data?.detail ?? "Rolle konnte nicht geändert werden");
    }
  }

  async function removeMember(m: Member) {
    if (!currentOrgId) return;
    if (!confirm(`${m.email} wirklich aus dem Team entfernen?`)) return;
    try {
      await api.delete(`/organizations/${currentOrgId}/members/${m.membership_id}`);
      await load();
    } catch (err: any) {
      setError(err?.response?.data?.detail ?? "Entfernen fehlgeschlagen");
    }
  }

  async function resetPassword(m: Member) {
    if (!currentOrgId) return;
    if (!confirm(`Neues Einmal-Passwort für ${m.email} erzeugen? Das bisherige Passwort wird ungültig.`)) return;
    try {
      const { data } = await api.post(`/organizations/${currentOrgId}/members/${m.membership_id}/reset-password`);
      setResetResult({ email: m.email, password: data.temporary_password });
    } catch (err: any) {
      setError(err?.response?.data?.detail ?? "Zurücksetzen fehlgeschlagen");
    }
  }

  return (
    <div>
      <h1 className="text-lg font-semibold mb-6">Team</h1>

      {error && (
        <div className="text-down text-sm bg-panel border border-mborder rounded-lg p-4 mb-4 max-w-2xl">{error}</div>
      )}

      <div className="bg-panel border border-mborder rounded-lg overflow-hidden max-w-3xl mb-6">
        <table className="w-full text-sm">
          <thead>
            <tr className="text-left text-muted border-b border-mborder">
              <th className="px-4 py-2 font-medium">Name</th>
              <th className="px-4 py-2 font-medium">E-Mail</th>
              <th className="px-4 py-2 font-medium">Rolle</th>
              <th className="px-4 py-2 font-medium">2FA</th>
              <th className="px-4 py-2 font-medium"></th>
            </tr>
          </thead>
          <tbody>
            {loading && (
              <tr>
                <td colSpan={5} className="px-4 py-3 text-muted">
                  Lade…
                </td>
              </tr>
            )}
            {!loading && members.length === 0 && (
              <tr>
                <td colSpan={5} className="px-4 py-3 text-muted">
                  Noch keine Mitglieder.
                </td>
              </tr>
            )}
            {members.map((m) => (
              <tr key={m.membership_id} className="border-b border-mborder last:border-0">
                <td className="px-4 py-2">{m.full_name || "—"}</td>
                <td className="px-4 py-2">{m.email}</td>
                <td className="px-4 py-2">
                  <select
                    className="bg-panel2 border border-mborder rounded px-2 py-1 text-xs"
                    value={m.role}
                    onChange={(e) => changeRole(m, e.target.value)}
                  >
                    {ROLE_OPTIONS.map((r) => (
                      <option key={r.value} value={r.value}>
                        {ROLE_LABELS[r.value]}
                      </option>
                    ))}
                  </select>
                </td>
                <td className="px-4 py-2 text-xs">
                  {m.totp_enabled ? <span className="text-ok">aktiv</span> : <span className="text-muted">aus</span>}
                </td>
                <td className="px-4 py-2 text-right whitespace-nowrap">
                  <button onClick={() => resetPassword(m)} className="text-xs text-muted hover:text-accent2 mr-3">
                    Passwort zurücksetzen
                  </button>
                  <button onClick={() => removeMember(m)} className="text-xs text-down hover:underline">
                    Entfernen
                  </button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      {resetResult && (
        <div className="bg-panel border border-accent2 rounded-lg p-4 max-w-lg mb-6 text-sm">
          Neues Einmal-Passwort für <span className="text-accent2">{resetResult.email}</span>:
          <div className="font-mono bg-panel2 rounded px-3 py-2 mt-2 select-all">{resetResult.password}</div>
          <p className="text-muted text-xs mt-2">
            Nur jetzt sichtbar — bitte außerhalb des Tools an die Person weitergeben. Passwort nach dem Login unter
            „Mein Konto" ändern lassen.
          </p>
        </div>
      )}

      <div className="bg-panel border border-mborder rounded-lg p-5 max-w-lg">
        <h2 className="font-medium mb-4">Neues Mitglied einladen</h2>
        <form onSubmit={invite} className="space-y-3">
          <input
            className="w-full bg-panel2 rounded px-3 py-2 text-sm"
            placeholder="E-Mail"
            type="email"
            required
            value={inviteEmail}
            onChange={(e) => setInviteEmail(e.target.value)}
          />
          <input
            className="w-full bg-panel2 rounded px-3 py-2 text-sm"
            placeholder="Name (optional)"
            value={inviteName}
            onChange={(e) => setInviteName(e.target.value)}
          />
          <select
            className="w-full bg-panel2 rounded px-3 py-2 text-sm"
            value={inviteRole}
            onChange={(e) => setInviteRole(e.target.value)}
          >
            {ROLE_OPTIONS.map((r) => (
              <option key={r.value} value={r.value}>
                {r.label}
              </option>
            ))}
          </select>
          <button
            className="bg-accent hover:bg-accent2 text-bg font-medium rounded px-4 py-2 text-sm"
            type="submit"
            disabled={inviteBusy}
          >
            Einladen
          </button>
        </form>

        {inviteResult && (
          <div className="mt-4 text-sm border-t border-mborder pt-4">
            {inviteResult.existed ? (
              <p>
                <span className="text-accent2">{inviteResult.email}</span> hatte bereits einen Account und wurde direkt
                zum Team hinzugefügt.
              </p>
            ) : (
              <>
                <p>
                  Account für <span className="text-accent2">{inviteResult.email}</span> angelegt. Einmal-Passwort:
                </p>
                <div className="font-mono bg-panel2 rounded px-3 py-2 mt-2 select-all">{inviteResult.password}</div>
                <p className="text-muted text-xs mt-2">
                  Nur jetzt sichtbar — bitte außerhalb des Tools weitergeben (kein E-Mail-Versand konfiguriert).
                </p>
              </>
            )}
          </div>
        )}
      </div>
    </div>
  );
}
