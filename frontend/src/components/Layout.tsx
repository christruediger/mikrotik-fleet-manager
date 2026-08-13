import { NavLink, Outlet } from "react-router-dom";
import { useAuthStore } from "../store/auth";
import Logo from "./Logo";

const NAV_ITEMS = [
  { to: "/dashboard", label: "Übersicht" },
  { to: "/devices", label: "Geräte" },
  { to: "/rollout-manager", label: "Rollout-Manager" },
  { to: "/sites", label: "Standorte" },
  { to: "/vlans", label: "VLANs" },
  { to: "/wifi", label: "WLAN" },
  { to: "/firmware", label: "Firmware-Rollouts" },
  { to: "/topology", label: "Topologie" },
  { to: "/discovery", label: "Provisionierung" },
  { to: "/audit", label: "Audit-Log" },
];

export default function Layout() {
  const memberships = useAuthStore((s) => s.memberships);
  const currentOrgId = useAuthStore((s) => s.currentOrgId);
  const setCurrentOrg = useAuthStore((s) => s.setCurrentOrg);
  const isPlatformAdmin = useAuthStore((s) => s.isPlatformAdmin);
  const logout = useAuthStore((s) => s.logout);

  const currentOrgRole = memberships.find((m) => m.organization_id === currentOrgId)?.role;
  const canManageTeam = isPlatformAdmin || currentOrgRole === "org_admin";

  const navItems = [
    ...NAV_ITEMS,
    ...(canManageTeam ? [{ to: "/team", label: "Team" }] : []),
    ...(isPlatformAdmin ? [{ to: "/settings", label: "Einstellungen" }] : []),
    { to: "/account", label: "Mein Konto" },
  ];

  return (
    <div className="min-h-screen flex flex-col bg-bg text-mtext">
      <header className="flex items-center justify-between px-5 py-3 border-b border-mborder bg-panel">
        <div className="flex items-center gap-3">
          <Logo size={30} />
          <div>
            <div className="font-bold leading-tight">
              Mächtige <span className="text-accent">Flotte</span>
            </div>
            <div className="text-[10px] uppercase tracking-widest text-muted leading-tight">Macht IoT · Network Engineers</div>
          </div>
        </div>

        <select
          className="bg-panel2 border border-mborder rounded px-2 py-1.5 text-sm"
          value={currentOrgId ?? ""}
          onChange={(e) => setCurrentOrg(e.target.value)}
        >
          {memberships.map((m) => (
            <option key={m.organization_id} value={m.organization_id}>
              {m.organization_name}
            </option>
          ))}
        </select>

        <button onClick={logout} className="text-sm text-muted hover:text-mtext px-3 py-1.5 rounded border border-mborder hover:border-accent transition-colors">
          Abmelden
        </button>
      </header>

      <div className="flex flex-1 min-h-0">
        <aside className="w-56 bg-panel border-r border-mborder flex flex-col py-3">
          <nav className="flex-1 px-2 space-y-0.5">
            {navItems.map((item) => (
              <NavLink
                key={item.to}
                to={item.to}
                className={({ isActive }) =>
                  `block rounded px-3 py-2 text-sm transition-colors ${
                    isActive ? "bg-accent text-bg font-medium" : "text-mtext hover:bg-panel2"
                  }`
                }
              >
                {item.label}
              </NavLink>
            ))}
          </nav>
        </aside>

        <main className="flex-1 p-6 overflow-auto">
          <Outlet />
        </main>
      </div>
    </div>
  );
}
