import { FormEvent, useState } from "react";
import { useNavigate } from "react-router-dom";
import { api } from "../api/client";
import { useAuthStore } from "../store/auth";
import Logo from "../components/Logo";

export default function Login() {
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [totpCode, setTotpCode] = useState("");
  const [error, setError] = useState<string | null>(null);
  const navigate = useNavigate();
  const setSession = useAuthStore((s) => s.setSession);
  const setMemberships = useAuthStore((s) => s.setMemberships);

  async function handleSubmit(e: FormEvent) {
    e.preventDefault();
    setError(null);
    try {
      const { data } = await api.post("/auth/login", {
        email,
        password,
        totp_code: totpCode || null,
      });
      setSession(data.access_token, data.refresh_token, data.must_change_password);

      const me = await api.get("/auth/me", {
        headers: { Authorization: `Bearer ${data.access_token}` },
      });
      setMemberships(me.data.memberships, me.data.is_platform_admin);
      navigate(data.must_change_password ? "/setup-account" : "/dashboard");
    } catch (err: any) {
      setError(err?.response?.data?.detail ?? "Login fehlgeschlagen");
    }
  }

  return (
    <div className="min-h-screen flex items-center justify-center bg-bg relative overflow-hidden">
      {/* dezentes Raster im Hintergrund, im Stil von macht.gmbh/2026 */}
      <div
        className="absolute inset-0 opacity-[0.15]"
        style={{
          backgroundImage:
            "linear-gradient(#2a363f 1px, transparent 1px), linear-gradient(90deg, #2a363f 1px, transparent 1px)",
          backgroundSize: "40px 40px",
        }}
      />

      <div className="relative z-10 flex flex-col items-center gap-8 px-4">
        <div className="text-center max-w-md">
          <h1 className="text-4xl sm:text-5xl font-black tracking-tight text-mtext leading-none">
            Nicht kompliziert.
          </h1>
          <h1 className="text-4xl sm:text-5xl font-black tracking-tight text-accent leading-none mt-1">
            Nur mächtig.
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

          {error && <div className="text-down text-sm bg-down/10 border border-down/30 rounded px-3 py-2">{error}</div>}

          <input
            className="w-full bg-panel2 border border-mborder rounded px-3 py-2 text-sm placeholder:text-muted focus:outline-none focus:border-accent"
            placeholder="E-Mail"
            type="email"
            value={email}
            onChange={(e) => setEmail(e.target.value)}
          />
          <input
            className="w-full bg-panel2 border border-mborder rounded px-3 py-2 text-sm placeholder:text-muted focus:outline-none focus:border-accent"
            placeholder="Passwort"
            type="password"
            value={password}
            onChange={(e) => setPassword(e.target.value)}
          />
          <input
            className="w-full bg-panel2 border border-mborder rounded px-3 py-2 text-sm placeholder:text-muted focus:outline-none focus:border-accent"
            placeholder="2FA-Code (falls aktiviert)"
            value={totpCode}
            onChange={(e) => setTotpCode(e.target.value)}
          />
          <button
            className="w-full bg-accent hover:bg-accent2 transition-colors text-bg font-semibold rounded py-2 text-sm"
            type="submit"
          >
            Anmelden
          </button>
        </form>
      </div>
    </div>
  );
}
