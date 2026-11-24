/**
 * Central API client. Reads the backend base URL from VITE_API_BASE_URL
 * (set in .env / Vercel env vars). Automatically attaches the access token
 * and transparently refreshes it once on a 401 before giving up.
 */
import axios from "axios";

const API_BASE_URL = import.meta.env.VITE_API_BASE_URL || "http://localhost:8000";

export const api = axios.create({
  baseURL: `${API_BASE_URL}/api/v1`,
  headers: { "Content-Type": "application/json" },
});

function getStoredTokens() {
  return {
    accessToken: localStorage.getItem("edia_access_token"),
    refreshToken: localStorage.getItem("edia_refresh_token"),
  };
}

export function storeTokens({ access_token, refresh_token }) {
  localStorage.setItem("edia_access_token", access_token);
  localStorage.setItem("edia_refresh_token", refresh_token);
}

export function clearTokens() {
  localStorage.removeItem("edia_access_token");
  localStorage.removeItem("edia_refresh_token");
}

api.interceptors.request.use((config) => {
  const { accessToken } = getStoredTokens();
  if (accessToken) {
    config.headers.Authorization = `Bearer ${accessToken}`;
  }
  return config;
});

let isRefreshing = false;
let pendingQueue = [];

api.interceptors.response.use(
  (response) => response,
  async (error) => {
    const originalRequest = error.config;
    const status = error.response?.status;

    if (status !== 401 || originalRequest._retry || originalRequest.url?.includes("/auth/")) {
      return Promise.reject(error);
    }

    const { refreshToken } = getStoredTokens();
    if (!refreshToken) {
      clearTokens();
      return Promise.reject(error);
    }

    if (isRefreshing) {
      return new Promise((resolve, reject) => {
        pendingQueue.push({ resolve, reject, originalRequest });
      });
    }

    originalRequest._retry = true;
    isRefreshing = true;

    try {
      const { data } = await axios.post(`${API_BASE_URL}/api/v1/auth/refresh`, {
        refresh_token: refreshToken,
      });
      storeTokens(data);
      isRefreshing = false;
      pendingQueue.forEach(({ resolve, originalRequest: req }) => {
        req.headers.Authorization = `Bearer ${data.access_token}`;
        resolve(api(req));
      });
      pendingQueue = [];
      originalRequest.headers.Authorization = `Bearer ${data.access_token}`;
      return api(originalRequest);
    } catch (refreshError) {
      isRefreshing = false;
      pendingQueue.forEach(({ reject }) => reject(refreshError));
      pendingQueue = [];
      clearTokens();
      window.location.href = "/login";
      return Promise.reject(refreshError);
    }
  }
);

export default api;
