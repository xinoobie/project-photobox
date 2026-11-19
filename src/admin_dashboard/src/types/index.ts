export type SessionStatus =
  | "active"
  | "complete"
  | "cancelled"
  | "recovered";

export interface Session {
  id: number;
  session_id: string;
  user_id: number;
  package_id: number | null;
  language: string;
  booth_id: string | null;
  branch_id: string | null;
  status: SessionStatus;
  started_at: string | null;
  completed_at: string | null;
  total_photos: number;
  total_prints: number;
  total_revenue: number;
  gallery: MediaGallery | null;
}

export interface SessionDetail extends Session {
  notes: string | null;
}

export interface MediaGallery {
  gallery_id: number;
  qr_code_path: string | null;
  expires_at: string | null;
  is_active: boolean;
  photo_paths: string[];
}

export interface Package {
  id: number;
  name: string;
  description: string | null;
  photo_count: number;
  price: number;
  retake_limit: number;
  is_enabled: boolean;
  category: string | null;
  created_at: string | null;
  updated_at: string | null;
}

export type TransactionStatus = "pending" | "completed" | "failed" | "refunded";

export interface Transaction {
  id: number;
  session_id: number;
  package_name: string;
  amount: number;
  payment_method: string;
  method_reference: string | null;
  status: TransactionStatus;
  voucher_code: string | null;
  discount_amount: number;
  created_at: string | null;
  updated_at: string | null;
  notes: string | null;
}

export interface Voucher {
  id: number;
  code: string;
  discount_type: "percent" | "fixed";
  value: number;
  description: string | null;
  is_active: boolean;
  used: number;
  max_uses: number;
  expires_at: string | null;
  created_at: string | null;
  updated_at: string | null;
}

export interface Camera {
  id: number;
  device_name: string;
  connection_type: string;
  is_enabled: boolean;
  is_dye_sublimation: boolean;
  paper_size: string;
  resolution_dpi: number;
}

export interface Printer {
  id: number;
  name: string;
  device_name: string;
  connection_type: string;
  is_enabled: boolean;
  last_used_at: string | null;
}

export interface StorageUsage {
  session_count: number;
  print_job_count: number;
  gallery_count: number;
}

export interface RevenuePoint {
  date: string;
  sessions: number;
  revenue: number;
  prints: number;
}

export interface AnalyticsReport {
  daily: RevenuePoint[];
  monthly: RevenuePoint[];
  popular: { id: number; name: string; price: number; sessions: number }[];
  total_sessions: number;
  total_revenue: number;
  total_prints: number;
  active_booths: number;
}

export interface Gallery {
  gallery_id: string;
  session_id: string;
  title: string;
  created_at: string;
  expires_at: string | null;
  is_expired: boolean;
  is_active: boolean;
  password_protected: boolean;
  is_public: boolean;
  photo_count: number;
}

export interface UploadQueueItem {
  id: number;
  session_id: string;
  gallery_id: string;
  local_path: string;
  remote_key: string;
  status: "pending" | "uploading" | "completed" | "failed";
  attempts: number;
  max_attempts: number;
  last_error: string | null;
  cloud_url: string | null;
  created_at: string;
  updated_at: string;
}

export interface UploadQueueStats {
  pending: number;
  uploading: number;
  completed: number;
  failed: number;
  total: number;
}

export interface UploadQueueResponse {
  stats: UploadQueueStats;
  items: UploadQueueItem[];
}

export interface AuthUser {
  id: number;
  username: string;
  full_name: string;
  role: string;
  is_active?: boolean;
  can_manage?: boolean;
}

export interface LoginResponse {
  token: string;
  user: AuthUser;
}

export interface SystemSettings {
  [key: string]: string;
}

export interface BackupInfo {
  name: string;
  size_bytes: number;
  created_at: string;
}

export interface PrintJobSummary {
  job_id: string;
  session_id: string;
  photo_path: string;
  quantity: number;
  paper_size: string;
  resolution: number;
  status: string;
  progress: number;
  error: string | null;
  attempts: number;
  max_attempts: number;
  created_at: string;
  started_at: string | null;
  completed_at: string | null;
}

export interface PrintStats {
  pending: number;
  printing: number;
  completed: number;
  failed: number;
  cancelled: number;
  total: number;
}

export interface PreviewInfo {
  path: string;
  name: string;
  url: string;
  paper_size: string;
  resolution: number;
  width: number;
  height: number;
  print_width: number;
  print_height: number;
}

export interface PrinterScan {
  name: string;
  device: string | null;
  connected: boolean;
}
