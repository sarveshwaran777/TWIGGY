"use client";

import React, { createContext, useCallback, useContext, useEffect, useState } from "react";
import { apiFetch, CartData, getStoredToken, setStoredToken, UserProfile } from "@/lib/api";

interface ToastMessage {
  id: string;
  kind: "success" | "error" | "info";
  text: string;
}

interface AuthContextValue {
  token: string | null;
  profile: UserProfile | null;
  cart: CartData | null;
  loading: boolean;
  theme: "light" | "dark";
  toggleTheme: () => void;
  loginWithToken: (token: string) => Promise<void>;
  logout: () => Promise<void>;
  refreshProfile: () => Promise<void>;
  refreshCart: () => Promise<void>;
  notify: (text: string, kind?: "success" | "error" | "info") => void;
}

const AuthContext = createContext<AuthContextValue | null>(null);

export function AuthProvider({ children }: { children: React.ReactNode }) {
  const [token, setToken] = useState<string | null>(null);
  const [profile, setProfile] = useState<UserProfile | null>(null);
  const [cart, setCart] = useState<CartData | null>(null);
  const [loading, setLoading] = useState(true);
  const [theme, setTheme] = useState<"light" | "dark">("light");
  const [toasts, setToasts] = useState<ToastMessage[]>([]);

  const notify = useCallback((text: string, kind: "success" | "error" | "info" = "info") => {
    const id = `${Date.now()}-${Math.random().toString(36).slice(2, 6)}`;
    setToasts((prev) => [...prev, { id, kind, text }]);
    setTimeout(() => {
      setToasts((prev) => prev.filter((t) => t.id !== id));
    }, 4500);
  }, []);

  const refreshCart = useCallback(async (tok?: string | null) => {
    const activeToken = tok ?? getStoredToken();
    if (!activeToken) {
      setCart(null);
      return;
    }
    try {
      const c = await apiFetch<CartData>("/api/cart", { token: activeToken });
      setCart(c);
    } catch {
      // ignore if unauthorized
    }
  }, []);

  const refreshProfile = useCallback(async (tok?: string | null) => {
    const activeToken = tok ?? getStoredToken();
    if (!activeToken) {
      setProfile(null);
      setCart(null);
      return;
    }
    try {
      const p = await apiFetch<UserProfile>("/api/profile", { token: activeToken });
      setProfile(p);
      setToken(activeToken);
      await refreshCart(activeToken);
    } catch {
      setStoredToken(null);
      setToken(null);
      setProfile(null);
      setCart(null);
    }
  }, [refreshCart]);

  useEffect(() => {
    const savedTheme = localStorage.getItem("twiggy_theme");
    if (savedTheme === "dark") {
      setTheme("dark");
      document.documentElement.classList.add("dark");
    }
    const existing = getStoredToken();
    setToken(existing);
    refreshProfile(existing).finally(() => setLoading(false));
  }, [refreshProfile]);

  const toggleTheme = useCallback(() => {
    setTheme((prev) => {
      const next = prev === "light" ? "dark" : "light";
      localStorage.setItem("twiggy_theme", next);
      document.documentElement.classList.toggle("dark", next === "dark");
      return next;
    });
  }, []);

  const loginWithToken = useCallback(
    async (newToken: string) => {
      setStoredToken(newToken);
      setToken(newToken);
      await refreshProfile(newToken);
    },
    [refreshProfile]
  );

  const logout = useCallback(async () => {
    const current = getStoredToken();
    if (current) {
      try {
        await apiFetch("/api/auth/logout", { method: "POST", token: current });
      } catch {
        // ignore logout errors
      }
    }
    setStoredToken(null);
    setToken(null);
    setProfile(null);
    setCart(null);
    notify("Signed out cleanly.", "info");
  }, [notify]);

  return (
    <AuthContext.Provider
      value={{
        token,
        profile,
        cart,
        loading,
        theme,
        toggleTheme,
        loginWithToken,
        logout,
        refreshProfile: () => refreshProfile(),
        refreshCart: () => refreshCart(),
        notify,
      }}
    >
      {children}
      <div className="fixed bottom-4 right-4 z-50 flex flex-col gap-2 max-w-sm">
        {toasts.map((t) => (
          <div
            key={t.id}
            role="status"
            className={`px-4 py-3 rounded-xl shadow-lg text-sm font-medium border backdrop-blur-md transition-all ${
              t.kind === "error"
                ? "bg-red-50 text-red-900 border-red-200 dark:bg-red-950/90 dark:text-red-100 dark:border-red-800"
                : t.kind === "success"
                ? "bg-emerald-50 text-emerald-900 border-emerald-200 dark:bg-emerald-950/90 dark:text-emerald-100 dark:border-emerald-800"
                : "bg-white text-stone-900 border-stone-200 dark:bg-stone-900 dark:text-stone-100 dark:border-stone-700"
            }`}
          >
            {t.text}
          </div>
        ))}
      </div>
    </AuthContext.Provider>
  );
}

export function useAuth(): AuthContextValue {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error("useAuth must be used inside AuthProvider");
  return ctx;
}
