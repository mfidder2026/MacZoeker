import axios from "axios";

const BACKEND_URL = process.env.REACT_APP_BACKEND_URL;
export const API = `${BACKEND_URL}/api`;

// Optionele API-sleutel; moet gelijk zijn aan API_TOKEN in backend/.env.
const API_TOKEN = process.env.REACT_APP_API_TOKEN;

export const api = axios.create({
  baseURL: API,
  headers: API_TOKEN ? { "X-API-Key": API_TOKEN } : {},
});

// Sessie van de beheerder; alleen de instellingen vragen hierom.
const TOKEN_KEY = "maczoeker_admin_token";
const adminAuth = () => ({ headers: { Authorization: `Bearer ${sessionStorage.getItem(TOKEN_KEY)}` } });

export const isLoggedIn = () => !!sessionStorage.getItem(TOKEN_KEY);
export const login = (password) =>
  api.post("/auth/login", { password }).then((r) => sessionStorage.setItem(TOKEN_KEY, r.data.token));
export const logout = () => sessionStorage.removeItem(TOKEN_KEY);

export const getLatest = () => api.get("/latest").then((r) => r.data);
export const getRuns = () => api.get("/scan/runs").then((r) => r.data);
export const runScan = () => api.post("/scan/run").then((r) => r.data);
export const cancelScan = () => api.post("/scan/cancel").then((r) => r.data);
export const getCurrentRun = () => api.get("/scan/current").then((r) => r.data);
export const getSettings = () => api.get("/settings", adminAuth()).then((r) => r.data);
export const updateSettings = (payload) => api.put("/settings", payload, adminAuth()).then((r) => r.data);
export const getLatestReport = () => api.get("/reports/latest").then((r) => r.data);
export const getReport = (id) => api.get(`/reports/${id}`).then((r) => r.data);
export const sendTestEmail = () => api.post("/email/test", null, adminAuth()).then((r) => r.data);
