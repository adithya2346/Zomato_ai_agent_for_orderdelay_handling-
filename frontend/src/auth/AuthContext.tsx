import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useState,
  type ReactNode,
} from "react";
import { useQueryClient } from "@tanstack/react-query";
import { AUTH_EXPIRED_EVENT, orderPulseApi } from "../api/client";
import type { AuthUser, UserRole } from "../types/api";
import { clearToken, getToken, setToken } from "./tokenStore";

export type AuthStatus = "loading" | "authenticated" | "unauthenticated";

export interface AuthContextValue {
  user: AuthUser | null;
  status: AuthStatus;
  /** True only for the administrative role. */
  isAdmin: boolean;
  /** True for operational roles (``admin`` or ``operations``). */
  isOperations: boolean;
  hasRole: (roles: readonly UserRole[]) => boolean;
  login: (email: string, password: string) => Promise<AuthUser>;
  logout: () => void;
}

const AuthContext = createContext<AuthContextValue | null>(null);

export function AuthProvider({ children }: { children: ReactNode }) {
  const queryClient = useQueryClient();
  const [user, setUser] = useState<AuthUser | null>(null);
  const [status, setStatus] = useState<AuthStatus>(() =>
    getToken() ? "loading" : "unauthenticated"
  );

  const resetAuth = useCallback(() => {
    clearToken();
    setUser(null);
    setStatus("unauthenticated");
    queryClient.clear();
  }, [queryClient]);

  // Hydrate the session from a stored token on first load; a rejected token
  // (expired/invalid) clears the client state instead of trusting the token alone.
  useEffect(() => {
    if (!getToken()) {
      setStatus("unauthenticated");
      return;
    }
    let active = true;
    orderPulseApi
      .getCurrentUser()
      .then((me) => {
        if (!active) return;
        setUser(me);
        setStatus("authenticated");
      })
      .catch(() => {
        if (active) resetAuth();
      });
    return () => {
      active = false;
    };
  }, [resetAuth]);

  // Any 401 from a protected request resets the session (handled by the API layer).
  useEffect(() => {
    const handler = () => resetAuth();
    window.addEventListener(AUTH_EXPIRED_EVENT, handler);
    return () => window.removeEventListener(AUTH_EXPIRED_EVENT, handler);
  }, [resetAuth]);

  const login = useCallback(async (email: string, password: string) => {
    const { access_token } = await orderPulseApi.login(email, password);
    setToken(access_token);
    try {
      const me = await orderPulseApi.getCurrentUser();
      setUser(me);
      setStatus("authenticated");
      return me;
    } catch (err) {
      // Never leave a stored token behind without an established session.
      clearToken();
      throw err;
    }
  }, []);

  const logout = useCallback(() => {
    // Client-side only: removes the stored token and in-memory session. A
    // stateless JWT is not revoked server-side and stays valid until it expires.
    resetAuth();
  }, [resetAuth]);

  const value = useMemo<AuthContextValue>(() => {
    const isAdmin = user?.role === "admin";
    return {
      user,
      status,
      isAdmin,
      isOperations: isAdmin || user?.role === "operations",
      hasRole: (roles) => (user ? roles.includes(user.role) : false),
      login,
      logout,
    };
  }, [user, status, login, logout]);

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth(): AuthContextValue {
  const ctx = useContext(AuthContext);
  if (!ctx) {
    throw new Error("useAuth must be used within an AuthProvider");
  }
  return ctx;
}
