import api, { storeTokens, clearTokens } from "./apiClient";

export async function login(email, password) {
  const { data } = await api.post("/auth/login", { email, password });
  storeTokens(data);
  return data.user;
}

export async function bootstrapAdmin({ email, fullName, password }) {
  const { data } = await api.post("/auth/bootstrap-admin", {
    email,
    full_name: fullName,
    password,
    role: "admin",
  });
  return data;
}

export async function createUser({ email, fullName, password, role }) {
  const { data } = await api.post("/auth/users", {
    email,
    full_name: fullName,
    password,
    role,
  });
  return data;
}

export async function getCurrentUser() {
  const { data } = await api.get("/auth/me");
  return data;
}

export function logout() {
  clearTokens();
}
