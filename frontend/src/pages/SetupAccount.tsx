import { FormEvent, useState } from "react";
import { useNavigate } from "react-router-dom";
import { api } from "../api/client";
import { useAuthStore } from "../store/auth";
import Logo from "../components/Logo";

export default function SetupAccount() {
  const [fullName, setFullName] = useState("");
  const [password, setPassword] = useState("");
  const [password2, setPassword2] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const navigate = useNavigate();
  const setMustChangePassword = useAuthStore((s) => s.setMustChangePassword);

  async function handleSubmit(e: FormEvent) {
    e.preventDefault();
    setError(null);
    if (password.length < 8) {
      setError("Passwort muss mindestens 8 Zeichen haben.");
      return;
    }
    if (password !== password2) {
      setError("Passwörter stimmen nicht überein.");
      return;
    }
    setBusy(true);
    try {
      await api.post("/auth/complete-setup", {
        new_password: password,
        full_name: fullName || null,
      });
      setMustChangePassword(false);
      navigate("/dashboard");
    } catch (err: any) {
      setError(err?.response?.data?.detail ?? "Setup fehlgeschlagen");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="min-h-screen flex items-center justify-center bg-bg relative overflow-hidden">
      <div
        className="absolute inset-0 opacity-[0.15]"
        style={{
          backgroundImage:
            "linear-gradient(#2a363f 1px, transparent 1px), linear-gradient(90deg, #2a363f 1px, transparent 1px)",
          backgroundSize: "40px 40px",
        }}
      />

      <div className="relative z-10 flex flex-col items-center gap-6 px-4">
        <div className="text-center max-w-md">
          <h1 className="text-3xl sm:text-4xl font-black tracking-tight text-mtext leading-none">Willkommen.</h1>
          <h1 className="text-3xl sm:text-4xl font-black tracking-tight text-accent leading-none mt-1">
            Erst dein Passwort.
          </h1>
        </div>

        <form onSubmit={handleSubmit} className="bg-panel border border-mborder rounded-xl p-8 w-full max-w-sm space-y-4 shadow-2xl">
          <div className="flex items-center gap-3 justify-center mb-2">
            <Logo size={36} />
            <div className="text-left">
              <div className="font-bold text-mtext leading-tight">
                Mächtige <span className="text-accent">Flotte</span>
              </div>
              <div className="text-[10px] uppercase tracking-widest text-muted">Macht IoT · Network Engineers</div>
            </div>
          </div>

          <p className="text-muted text-xs">
            Du hast dich mit einem Einmal-Passwort angemeldet. Bevor es weitergeht: leg dein eigenes Passwort fest
            (und optional deinen Namen).
          </p>

          {error && <div className="text-down text-sm bg-down/10 border border-down/30 rounded px-3 py-2">{error}</div>}

          <input
            className="w-full bg-panel2 border border-mborder rounded px-3 py-2 text-sm placeholder:text-muted focus:outline-none focus:border-accent"
            placeholder="Dein Name (optional)"
            value={fullName}
            onChange={(e) => setFullName(e.target.value)}
          />
          <input
            className="w-full bg-panel2 border border-mborder rounded px-3 py-2 text-sm placeholder:text-muted focus:outline-none focus:border-accent"
            placeholder="Neues Passwort (mind. 8 Zeichen)"
            type="password"
            value={password}
            onChange={(e) => setPassword(e.target.value)}
          />
          <input
            className="w-full bg-panel2 border border-mborder rounded px-3 py-2 text-sm placeholder:text-muted focus:outline-none focus:border-accent"
            placeholder="Neues Passwort wiederholen"
            type="password"
            value={password2}
            onChange={(e) => setPassword2(e.target.value)}
          />
          <button
            className="w-full bg-accent hover:bg-accent2 transition-colors text-bg font-semibold rounded py-2 text-sm disabled:opacity-60"
            type="submit"
            disabled={busy}
          >
            Speichern & loslegen
          </button>
        </form>
      </div>
    </div>
  );
}
