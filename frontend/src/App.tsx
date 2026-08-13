import { Navigate, Route, Routes } from "react-router-dom";
import Layout from "./components/Layout";
import Login from "./pages/Login";
import Dashboard from "./pages/Dashboard";
import Devices from "./pages/Devices";
import DeviceDetail from "./pages/DeviceDetail";
import RolloutManager from "./pages/RolloutManager";
import Sites from "./pages/Sites";
import Vlans from "./pages/Vlans";
import Firmware from "./pages/Firmware";
import Topology from "./pages/Topology";
import Discovery from "./pages/Discovery";
import Audit from "./pages/Audit";
import Settings from "./pages/Settings";
import Team from "./pages/Team";
import Account from "./pages/Account";
import Wifi from "./pages/Wifi";
import SetupAccount from "./pages/SetupAccount";
import { useAuthStore } from "./store/auth";

function RequireAuth({ children }: { children: JSX.Element }) {
  const accessToken = useAuthStore((s) => s.accessToken);
  const mustChangePassword = useAuthStore((s) => s.mustChangePassword);
  if (!accessToken) return <Navigate to="/login" replace />;
  // Erzwingt das Pflicht-Setup nach Login mit Einmal-Passwort (initialer
  // Admin-Bootstrap, Einladung, Admin-Passwort-Reset) — egal welche Route
  // versucht wird, solange das Flag gesetzt ist.
  if (mustChangePassword) return <Navigate to="/setup-account" replace />;
  return children;
}

function RequireAuthOnly({ children }: { children: JSX.Element }) {
  const accessToken = useAuthStore((s) => s.accessToken);
  if (!accessToken) return <Navigate to="/login" replace />;
  return children;
}

export default function App() {
  return (
    <Routes>
      <Route path="/login" element={<Login />} />
      <Route
        path="/setup-account"
        element={
          <RequireAuthOnly>
            <SetupAccount />
          </RequireAuthOnly>
        }
      />
      <Route
        element={
          <RequireAuth>
            <Layout />
          </RequireAuth>
        }
      >
        <Route path="/dashboard" element={<Dashboard />} />
        <Route path="/devices" element={<Devices />} />
        <Route path="/devices/:deviceId" element={<DeviceDetail />} />
        <Route path="/rollout-manager" element={<RolloutManager />} />
        <Route path="/sites" element={<Sites />} />
        <Route path="/vlans" element={<Vlans />} />
        <Route path="/wifi" element={<Wifi />} />
        <Route path="/firmware" element={<Firmware />} />
        <Route path="/topology" element={<Topology />} />
        <Route path="/discovery" element={<Discovery />} />
        <Route path="/audit" element={<Audit />} />
        <Route path="/settings" element={<Settings />} />
        <Route path="/team" element={<Team />} />
        <Route path="/account" element={<Account />} />
      </Route>
      <Route path="*" element={<Navigate to="/dashboard" replace />} />
    </Routes>
  );
}
