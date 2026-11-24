import api from "./apiClient";

export async function sendMessage(sessionId, message) {
  const { data } = await api.post("/chat/messages", {
    session_id: sessionId || null,
    message,
  });
  return data;
}

export async function listSessions() {
  const { data } = await api.get("/chat/sessions");
  return data;
}

export async function getSession(sessionId) {
  const { data } = await api.get(`/chat/sessions/${sessionId}`);
  return data;
}

export async function deleteSession(sessionId) {
  await api.delete(`/chat/sessions/${sessionId}`);
}

export async function searchDocuments(query, field, limit = 10) {
  const { data } = await api.post("/search", { query, field, limit });
  return data;
}
