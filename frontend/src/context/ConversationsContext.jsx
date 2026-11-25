import { createContext, useCallback, useContext, useEffect, useMemo, useState } from "react";
import { api } from "../lib/api";

const ConversationsContext = createContext(null);

export function ConversationsProvider({ children }) {
  const [sessions, setSessions] = useState([]);
  const [loaded, setLoaded] = useState(false);

  const refresh = useCallback(async () => {
    const { data } = await api.get("/chat/sessions");
    setSessions(data.sessions);
    setLoaded(true);
  }, []);

  useEffect(() => {
    refresh().catch(() => setLoaded(true));
  }, [refresh]);

  const rename = useCallback(async (id, title) => {
    const { data } = await api.patch(`/chat/sessions/${id}`, { title });
    setSessions((list) => list.map((s) => (s.id === id ? data : s)));
  }, []);

  const remove = useCallback(async (id) => {
    await api.delete(`/chat/sessions/${id}`);
    setSessions((list) => list.filter((s) => s.id !== id));
  }, []);

  /** Optimistically put a new/updated conversation at the top. */
  const touch = useCallback((session) => {
    setSessions((list) => [session, ...list.filter((s) => s.id !== session.id)]);
  }, []);

  const value = useMemo(() => ({ sessions, loaded, refresh, rename, remove, touch }), [sessions, loaded, refresh, rename, remove, touch]);
  return <ConversationsContext.Provider value={value}>{children}</ConversationsContext.Provider>;
}

export function useConversations() {
  const ctx = useContext(ConversationsContext);
  if (!ctx) throw new Error("useConversations must be used inside <ConversationsProvider>");
  return ctx;
}
