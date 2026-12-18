import { createContext, useContext } from "react";

export type User = { id: string; name: string; title: string; roles: string[]; org_units: string[]; person_id?: string };

/** One page's access for the signed-in person, as decided by the rbac pack (rule + pack version). */
export type PageAccess = { allowed: boolean; rule?: string | null; pack?: string; needs_roles?: string[]; message?: string };

/** What /api/auth/me returns for a signed-in person. */
export type Session = {
  user: User;
  home: string;
  pages: Record<string, PageAccess>;
  full_access: boolean;
  rbac: string;
  demo_switch: boolean;
};

export type AppCtx = {
  user: User;
  users: User[];
  /** Demo: sign in as another demo user (no password). Resolves once the new session is active. */
  setUser: (id: string) => Promise<void>;
  session: Session;
  signOut: () => Promise<void>;
  boot: any;
  reloadBoot: () => void;
  go: (route: string) => void;
  toast: (msg: string) => void;
};

export const Ctx = createContext<AppCtx>(null as any);
export const useApp = () => useContext(Ctx);
