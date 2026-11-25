/**
 * API client. Attaches the access token and, on a 401, refreshes it once
 * (a single in-flight refresh shared by every request that hit the 401)
 * before retrying. If the refresh fails the user is signed out.
 */
import axios from "axios";

export const API_BASE = (import.meta.env.VITE_API_BASE_URL || "http://localhost:8000").replace(/\/$/, "");
export const API_V1 = `${API_BASE}/api/v1`;

const ACCESS = "intellidoc.access";
const REFRESH = "intellidoc.refresh";

export const tokens = {
  get access() {
    return localStorage.getItem(ACCESS);
  },
  get refresh() {
    return localStorage.getItem(REFRESH);
  },
  set({ access_token, refresh_token }) {
    localStorage.setItem(ACCESS, access_token);
    localStorage.setItem(REFRESH, refresh_token);
  },
  clear() {
    localStorage.removeItem(ACCESS);
    localStorage.removeItem(REFRESH);
  },
};

const listeners = new Set();
/** Called with no args when the session can't be recovered. */
export function onSessionExpired(fn) {
  listeners.add(fn);
  return () => listeners.delete(fn);
}

export const api = axios.create({ baseURL: API_V1 });

api.interceptors.request.use((config) => {
  if (tokens.access) config.headers.Authorization = `Bearer ${tokens.access}`;
  return config;
});

let refreshing = null;

export async function refreshTokens() {
  if (!tokens.refresh) throw new Error("no refresh token");
  if (!refreshing) {
    refreshing = axios
      .post(`${API_V1}/auth/refresh`, { refresh_token: tokens.refresh })
      .then(({ data }) => {
        tokens.set(data);
        return data;
      })
      .catch((err) => {
        tokens.clear();
        listeners.forEach((fn) => fn());
        throw err;
      })
      .finally(() => {
        refreshing = null;
      });
  }
  return refreshing;
}

api.interceptors.response.use(
  (res) => res,
  async (error) => {
    const original = error.config;
    const isAuthCall = original?.url?.startsWith("/auth/") && !original.url.startsWith("/auth/me");
    if (error.response?.status !== 401 || original?._retried || isAuthCall || !tokens.refresh) {
      return Promise.reject(error);
    }
    original._retried = true;
    await refreshTokens();
    original.headers.Authorization = `Bearer ${tokens.access}`;
    return api(original);
  }
);

/** Human-readable message from an axios error. */
export function errorMessage(err, fallback = "Something went wrong. Please try again.") {
  if (err?.response?.data?.detail && typeof err.response.data.detail === "string") return err.response.data.detail;
  if (err?.code === "ERR_NETWORK") return "Can't reach the server. Check that the backend is running.";
  return fallback;
}

/** fetch() with the same auth + one refresh-and-retry, for streaming responses. */
export async function authorizedFetch(path, options = {}) {
  const run = () =>
    fetch(`${API_V1}${path}`, {
      ...options,
      headers: { ...(options.headers || {}), Authorization: `Bearer ${tokens.access}` },
    });
  let res = await run();
  if (res.status === 401 && tokens.refresh) {
    await refreshTokens();
    res = await run();
  }
  return res;
}
