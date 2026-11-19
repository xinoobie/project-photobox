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
  AuthUser,
  LoginResponse,
  SystemSettings,
  BackupInfo,
  PrintJobSummary,
  PrintStats,
  PreviewInfo,
  PrinterScan,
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
  AuthUser,
  LoginResponse,
  SystemSettings,
  BackupInfo,
  PrintJobSummary,
  PrintStats,
  PreviewInfo,
  PrinterScan,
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

  // ---- auth ----
  login: (username: string, password: string): Promise<LoginResponse> =>
    api.post<LoginResponse>("/auth/login", { username, password }),
  pinLogin: (pin: string): Promise<LoginResponse> =>
    api.post<LoginResponse>("/auth/pin", { pin }),
  me: (): Promise<AuthUser> => api.get<AuthUser>("/auth/me"),
  changePassword: (oldPassword: string, newPassword: string): Promise<{ ok: boolean }> =>
    api.post<{ ok: boolean }>("/auth/change-password",
      { old_password: oldPassword, new_password: newPassword }),

  // ---- users (admin) ----
  listUsers: (): Promise<AuthUser[]> => api.get<AuthUser[]>("/users"),
  createUser: (body: { username: string; password: string; role: string; full_name?: string; pin?: string }): Promise<AuthUser> =>
    api.post<AuthUser>("/users", body),
  updateUser: (id: number, body: Partial<AuthUser> & { password?: string; pin?: string }): Promise<AuthUser> =>
    api.put<AuthUser>(`/users/${id}`, body),

  // ---- system / settings ----
  getSettings: (): Promise<SystemSettings> => api.get<SystemSettings>("/settings"),
  updateSettings: (settings: SystemSettings): Promise<SystemSettings> =>
    api.put<SystemSettings>("/settings", { settings }),
  getRetention: (): Promise<{ retention_days: number }> =>
    api.get<{ retention_days: number }>("/settings/retention"),
  setRetention: (days: number): Promise<{ retention_days: number }> =>
    api.put<{ retention_days: number }>("/settings/retention", { retention_days: days }),
  cleanupStorage: (): Promise<{ removed: number }> =>
    api.post<{ removed: number }>("/storage/cleanup"),

  // ---- backup / restore ----
  createBackup: (label = "", includePhotos = true): Promise<BackupInfo> =>
    api.post<BackupInfo>("/backup", { label, include_photos: includePhotos }),
  listBackups: (): Promise<BackupInfo[]> => api.get<BackupInfo[]>("/backups"),
  restoreBackup: (name: string): Promise<{ name: string; restored: string[] }> =>
    api.post<{ name: string; restored: string[] }>(`/restore/${name}`),

  // ---- printing ----
  listPrintJobs: (status?: string, sessionId?: string): Promise<PrintJobSummary[]> =>
    api.get<PrintJobSummary[]>(
      `/print/jobs?status=${status || ""}&session_id=${sessionId || ""}`),
  printStats: (): Promise<PrintStats> => api.get<PrintStats>("/print/stats"),
  scanPrinters: (): Promise<PrinterScan[]> => api.get<PrinterScan[]>("/print/printers"),
  retryPrintJob: (jobId: string): Promise<{ ok: boolean }> =>
    api.post<{ ok: boolean }>(`/print/jobs/${jobId}/retry`),
  cancelPrintJob: (jobId: string): Promise<{ ok: boolean }> =>
    api.post<{ ok: boolean }>(`/print/jobs/${jobId}/cancel`),
  printPreview: (photoPath: string, paperSize = "4x6", resolution = 300): Promise<PreviewInfo> =>
    api.post<PreviewInfo>("/print/preview",
      { photo_path: photoPath, paper_size: paperSize, resolution }),
};

export default api;
