import { createContext, useCallback, useContext, useEffect, useMemo, useState } from "react";
import { api, onSessionExpired, tokens } from "../lib/api";

const AuthContext = createContext(null);

export function AuthProvider({ children }) {
  const [user, setUser] = useState(null);
  const [loading, setLoading] = useState(Boolean(tokens.access));
  const [llmEnabled, setLlmEnabled] = useState(null);

  useEffect(() => onSessionExpired(() => setUser(null)), []);

  useEffect(() => {
    api.get("/auth/setup-status").then(({ data }) => setLlmEnabled(data.llm_enabled)).catch(() => {});
    if (!tokens.access) return;
    api
      .get("/auth/me")
      .then(({ data }) => setUser(data))
      .catch(() => tokens.clear())
      .finally(() => setLoading(false));
  }, []);

  const login = useCallback(async (email, password) => {
    const { data } = await api.post("/auth/login", { email, password });
    tokens.set(data);
    setUser(data.user);
    return data.user;
  }, []);

  const logout = useCallback(() => {
    tokens.clear();
    setUser(null);
  }, []);

  const value = useMemo(
    () => ({ user, setUser, loading, login, logout, llmEnabled, isAdmin: user?.role === "admin" }),
    [user, loading, login, logout, llmEnabled]
  );
  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth() {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error("useAuth must be used inside <AuthProvider>");
  return ctx;
}
