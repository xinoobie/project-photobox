import axios, { AxiosError } from "axios";
import type {
  Session,
  Package,
  Transaction,
  Voucher,
  Camera,
  Printer,
  StorageUsage,
  AnalyticsReport,
  Gallery,
  UploadQueueResponse,
} from "../types";
export type {
  Session,
  Package,
  Transaction,
  Voucher,
  Camera,
  Printer,
  StorageUsage,
  AnalyticsReport,
  Gallery,
  UploadQueueResponse,
};

const API_BASE = import.meta.env.VITE_API_BASE || "/api";

// Raw axios instance (named `http` so it does not collide with the `api`
// wrapper object exported below).
const http = axios.create({
  baseURL: API_BASE,
  headers: { "Content-Type": "application/json" },
});

// Request interceptor (attach auth token if available)
http.interceptors.request.use(
  (config) => {
    const token = localStorage.getItem("admin_token");
    if (token) {
      config.headers.Authorization = `Bearer ${token}`;
    }
    return config;
  },
  (error) => Promise.reject(error)
);

// Response interceptor (global error handling)
http.interceptors.response.use(
  (response) => response,
  (error: AxiosError) => {
    if (error.response?.status === 401) {
      localStorage.removeItem("admin_token");
      window.location.href = "/login";
    }
    return Promise.reject(error);
  }
);

export interface ApiResult<T> {
  data: T;
  status: number;
  statusText: string;
}

// Typed wrapper: every method resolves to the response body (T), not the
// full AxiosResponse, so pages can `setX(await api.listX())` directly.
export const api = {
  get: <T>(url: string): Promise<T> => http.get<T>(url).then((r) => r.data),
  post: <T>(url: string, data?: unknown): Promise<T> =>
    http.post<T>(url, data).then((r) => r.data),
  put: <T>(url: string, data?: unknown): Promise<T> =>
    http.put<T>(url, data).then((r) => r.data),
  del: <T>(url: string): Promise<T> => http.delete<T>(url).then((r) => r.data),
  patch: <T>(url: string, data?: unknown): Promise<T> =>
    http.patch<T>(url, data).then((r) => r.data),

  // ---- sessions ----
  listSessions: (status?: string, limit = 50): Promise<Session[]> =>
    api.get<Session[]>(`/sessions?status=${status || ""}&limit=${limit}`),
  getSession: (id: string): Promise<Session> => api.get<Session>(`/sessions/${id}`),
  createSession: (body: Partial<Session>): Promise<Session> =>
    api.post<Session>("/sessions", body),

  // ---- packages ----
  listPackages: (enabledOnly = true): Promise<Package[]> =>
    api.get<Package[]>(`/packages?enabled_only=${enabledOnly}`),
  createPackage: (body: Partial<Package>): Promise<Package> =>
    api.post<Package>("/packages", body),
  updatePackage: (id: number, body: Partial<Package>): Promise<Package> =>
    api.put<Package>(`/packages/${id}`, body),
  deletePackage: (id: number): Promise<{ ok: boolean }> =>
    api.del<{ ok: boolean }>(`/packages/${id}`),

  // ---- transactions ----
  listTransactions: (
    method?: string,
    status?: string,
    limit = 100
  ): Promise<Transaction[]> =>
    api.get<Transaction[]>(
      `/transactions?payment_method=${method || ""}&status=${status || ""}&limit=${limit}`
    ),
  listSessionTransactions: (
    sessionId: number,
    status?: string
  ): Promise<Transaction[]> =>
    api.get<Transaction[]>(
      `/sessions/${sessionId}/transactions${status ? `?status=${status}` : ""}`
    ),
  verifyTransaction: (id: number, amount: number): Promise<Transaction> =>
    api.post<Transaction>(`/transactions/${id}/verify`, {
      amount_received: amount,
    }),
  refundTransaction: (id: number): Promise<Transaction> =>
    api.post<Transaction>(`/transactions/${id}/refund`),

  // ---- vouchers ----
  listVouchers: (activeOnly = true): Promise<Voucher[]> =>
    api.get<Voucher[]>(`/vouchers?active_only=${activeOnly}`),
  createVoucher: (body: Partial<Voucher>): Promise<Voucher> =>
    api.post<Voucher>("/vouchers", body),
  updateVoucher: (id: number, body: Partial<Voucher>): Promise<Voucher> =>
    api.put<Voucher>(`/vouchers/${id}`, body),

  // ---- hardware ----
  listCameras: (): Promise<Camera[]> => api.get<Camera[]>("/hardware/cameras"),
  listPrinters: (): Promise<Printer[]> => api.get<Printer[]>("/hardware/printers"),

  // ---- storage ----
  storageUsage: (): Promise<StorageUsage> => api.get<StorageUsage>("/storage"),

  // ---- analytics ----
  analytics: (): Promise<AnalyticsReport> => api.get<AnalyticsReport>("/analytics"),

  // ---- health ----
  health: (): Promise<{ status: string; database: string }> =>
    api.get<{ status: string; database: string }>("/health"),

  // ---- digital delivery ----
  listGalleries: (): Promise<Gallery[]> => api.get<Gallery[]>("/galleries"),
  uploadQueue: (): Promise<UploadQueueResponse> =>
    api.get<UploadQueueResponse>("/upload-queue"),
  processQueue: (drainAll = false): Promise<Record<string, number>> =>
    api.post<Record<string, number>>(`/upload-queue/process?drain_all=${drainAll}`),
  retryQueue: (): Promise<{ reset: number }> =>
    api.post<{ reset: number }>("/upload-queue/retry"),
};

export default api;
