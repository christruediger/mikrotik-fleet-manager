import { create } from "zustand";

export interface Membership {
  organization_id: string;
  organization_name: string;
  role: string;
}

interface AuthState {
  accessToken: string | null;
  refreshToken: string | null;
  memberships: Membership[];
  currentOrgId: string | null;
  isPlatformAdmin: boolean;
  setSession: (accessToken: string, refreshToken: string) => void;
  setMemberships: (memberships: Membership[], isPlatformAdmin: boolean) => void;
  setCurrentOrg: (orgId: string) => void;
  logout: () => void;
}

export const useAuthStore = create<AuthState>((set) => ({
  accessToken: null,
  refreshToken: null,
  memberships: [],
  currentOrgId: null,
  isPlatformAdmin: false,
  setSession: (accessToken, refreshToken) => set({ accessToken, refreshToken }),
  setMemberships: (memberships, isPlatformAdmin) =>
    set((state) => ({
      memberships,
      isPlatformAdmin,
      currentOrgId: state.currentOrgId ?? memberships[0]?.organization_id ?? null,
    })),
  setCurrentOrg: (orgId) => set({ currentOrgId: orgId }),
  logout: () => set({ accessToken: null, refreshToken: null, memberships: [], currentOrgId: null }),
}));
