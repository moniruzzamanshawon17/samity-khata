import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from "react";
import { api, clearSession, refreshSession, setSessionEndedHandler } from "./api";
import { invalidate } from "./data";
import type { Role, User } from "./types";

interface AuthState {
  user: User | null;
  loading: boolean;
  /** True after the session ran out (not after a deliberate logout): Login shows a notice. */
  expired: boolean;
  login: (email: string, password: string) => Promise<User>;
  register: (name: string, email: string, password: string) => Promise<User>;
  logout: () => Promise<void>;
  is: (...roles: Role[]) => boolean;
}

const AuthContext = createContext<AuthState | null>(null);

/** Everything cached for one login, so the next person on this device sees none of it. */
function forgetLocalData() {
  invalidate();
  try {
    for (const key of Object.keys(sessionStorage)) if (key.startsWith("sk.chat.")) sessionStorage.removeItem(key);
    localStorage.removeItem("sk.token"); // left by older versions that stored the token
  } catch {
    /* storage blocked */
  }
}

export function AuthProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<User | null>(null);
  const [loading, setLoading] = useState(true);
  const [expired, setExpired] = useState(false);

  useEffect(() => {
    setSessionEndedHandler((reason) => {
      forgetLocalData();
      setUser(null);
      setExpired(reason === "expired");
    });
    // Restore the login from the httpOnly refresh cookie, if there is one.
    let cancelled = false;
    refreshSession()
      .then(async (ok) => {
        if (ok && !cancelled) setUser(await api.get<User>("/auth/me"));
      })
      .catch(() => clearSession())
      .finally(() => !cancelled && setLoading(false));
    return () => {
      cancelled = true;
    };
  }, []);

  const login = useCallback(async (email: string, password: string) => {
    forgetLocalData();
    await api.login(email, password);
    const me = await api.get<User>("/auth/me");
    setExpired(false);
    setUser(me);
    return me;
  }, []);

  const register = useCallback(
    async (name: string, email: string, password: string) => {
      await api.post<User>("/auth/register", { name, email, password }, { auth: false });
      return login(email, password);
    },
    [login],
  );

  const logout = useCallback(async () => {
    try {
      await api.logout(); // revokes the refresh cookie on the server
    } catch {
      clearSession(); // offline: at least forget it here
    }
    forgetLocalData();
    setExpired(false);
    setUser(null);
  }, []);

  const value = useMemo<AuthState>(
    () => ({
      user,
      loading,
      expired,
      login,
      register,
      logout,
      // The platform superadmin can do everything a samity admin can.
      is: (...roles) => !!user && (roles.includes(user.role) || (user.role === "superadmin" && roles.includes("admin"))),
    }),
    [user, loading, expired, login, register, logout],
  );
  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth() {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error("useAuth outside AuthProvider");
  return ctx;
}

export function homeFor(role: Role) {
  return role === "customer" ? "/me" : "/";
}

/** Only follow `from` if it is a path inside this app (not //evil.example or https://...). */
export function safeFrom(from: unknown): string | null {
  return typeof from === "string" && from.startsWith("/") && !from.startsWith("//") ? from : null;
}
