"use client";

import React, { createContext, useCallback, useContext, useEffect, useState } from "react";
import { api, refreshCookieSession, setAccessToken } from "@/lib/api";
import type { AuthUserSummary } from "@/lib/types";

interface AuthContextValue {
  user: AuthUserSummary | null;
  loading: boolean;
  login: (email: string, password: string, opts?: { onColdStart?: () => void }) => Promise<AuthUserSummary>;
  register: (
    payload: {
      email: string;
      password: string;
      full_name?: string;
      diet?: string;
      allergens?: string[];
      city?: string;
      default_budget_rupees?: number | null;
    },
    opts?: { onColdStart?: () => void },
  ) => Promise<AuthUserSummary>;
  logout: () => Promise<void>;
  refreshUser: () => Promise<void>;
}

const AuthContext = createContext<AuthContextValue | undefined>(undefined);

export function AuthProvider({ children }: { children: React.ReactNode }) {
  const [user, setUser] = useState<AuthUserSummary | null>(null);
  const [loading, setLoading] = useState(true);

  const restore = useCallback(async () => {
    setLoading(true);
    try {
      const res = await refreshCookieSession();
      if (res) {
        setUser(res.user);
      } else {
        setUser(null);
      }
    } catch {
      setAccessToken(null);
      setUser(null);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void restore();
  }, [restore]);

  const login = useCallback(
    async (email: string, password: string, opts?: { onColdStart?: () => void }) => {
      const res = await api.login({ email, password }, opts);
      setUser(res.user);
      return res.user;
    },
    [],
  );

  const register = useCallback(
    async (
      payload: {
        email: string;
        password: string;
        full_name?: string;
        diet?: string;
        allergens?: string[];
        city?: string;
        default_budget_rupees?: number | null;
      },
      opts?: { onColdStart?: () => void },
    ) => {
      const res = await api.register(payload, opts);
      // Registration must never create an authenticated browser session.
      setAccessToken(null);
      setUser(null);
      return res.user;
    },
    [],
  );

  const logout = useCallback(async () => {
    await api.logout();
    setUser(null);
  }, []);

  const refreshUser = useCallback(async () => {
    try {
      const me = await api.me();
      setUser(me);
    } catch {
      // Keep existing state if transient
    }
  }, []);

  return (
    <AuthContext.Provider value={{ user, loading, login, register, logout, refreshUser }}>
      {children}
    </AuthContext.Provider>
  );
}

export function useAuth(): AuthContextValue {
  const ctx = useContext(AuthContext);
  if (!ctx) {
    throw new Error("useAuth must be used inside AuthProvider.");
  }
  return ctx;
}
