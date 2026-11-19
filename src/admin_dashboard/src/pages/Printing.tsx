import { useEffect, useState } from "react";
import { api, type PrintJobSummary, type PrintStats, type PrinterScan, type PreviewInfo } from "../api/client";
import StatCard from "../components/StatCard";

export default function Printing() {
  const [jobs, setJobs] = useState<PrintJobSummary[]>([]);
  const [stats, setStats] = useState<PrintStats | null>(null);
  const [printers, setPrinters] = useState<PrinterScan[]>([]);
  const [filter, setFilter] = useState("");
  const [preview, setPreview] = useState<PreviewInfo | null>(null);
  const [msg, setMsg] = useState("");

  const load = async () => {
    try {
      const [j, s, p] = await Promise.all([
        api.listPrintJobs(filter || undefined),
        api.printStats(),
        api.scanPrinters(),
      ]);
      setJobs(j); setStats(s); setPrinters(p);
    } catch {
      setMsg("Gagal memuat data cetak");
    }
  };
  useEffect(() => { load(); }, [filter]);

  const retry = async (id: string) => {
    try { await api.retryPrintJob(id); setMsg("Job dijadwalkan ulang"); load(); }
    catch (e: any) { setMsg(e.response?.data?.detail || "Tidak bisa retry"); }
  };
  const showPreview = async (job: PrintJobSummary) => {
    try { setPreview(await api.printPreview(job.photo_path, job.paper_size, 300)); }
    catch (e: any) { setMsg(e.response?.data?.detail || "Preview gagal"); }
  };

  const statusColor = (s: string) =>
    s === "completed" ? "var(--green)" : s === "failed" ? "var(--red)" : s === "printing" ? "var(--accent)" : "var(--amber)";

  return (
    <div>
      <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(150px, 1fr))", gap: 12, marginBottom: 16 }}>
        <StatCard label="Pending" value={String(stats?.pending ?? 0)} color="var(--amber)" />
        <StatCard label="Printing" value={String(stats?.printing ?? 0)} color="var(--accent)" />
        <StatCard label="Completed" value={String(stats?.completed ?? 0)} color="var(--green)" />
        <StatCard label="Failed" value={String(stats?.failed ?? 0)} color="var(--red)" />
      </div>

      <div style={{ display: "flex", gap: 8, alignItems: "center", marginBottom: 16, flexWrap: "wrap" }}>
        <select value={filter} onChange={(e) => setFilter(e.target.value)} style={{ padding: 8 }}>
          <option value="">Semua status</option>
          <option value="pending">Pending</option>
          <option value="printing">Printing</option>
          <option value="completed">Completed</option>
          <option value="failed">Failed</option>
          <option value="cancelled">Cancelled</option>
        </select>
        <button onClick={load} style={{ padding: "8px 14px", borderRadius: 8, border: "1px solid var(--border)", background: "var(--card)", cursor: "pointer", fontSize: 13 }}>Refresh</button>
        {msg ? <span style={{ color: "var(--green)", fontSize: 13 }}>{msg}</span> : null}
        <span style={{ marginLeft: "auto", fontSize: 13, color: "var(--muted-foreground)" }}>
          Printer: {printers.map((p) => `${p.name} (${p.connected ? "online" : "offline"})`).join(", ") || "-"}
        </span>
      </div>

      <div style={{ border: "1px solid var(--border)", borderRadius: 12, overflow: "hidden" }}>
        <table style={{ width: "100%", borderCollapse: "collapse", fontSize: 13 }}>
          <thead>
            <tr style={{ background: "var(--card)", borderBottom: "2px solid var(--border)", textAlign: "left" }}>
              <th style={{ padding: 10 }}>Job</th>
              <th style={{ padding: 10 }}>Sesi</th>
              <th style={{ padding: 10 }}>Kertas</th>
              <th style={{ padding: 10 }}>Status</th>
              <th style={{ padding: 10 }}>Percobaan</th>
              <th style={{ padding: 10 }}>Error</th>
              <th style={{ padding: 10 }}>Aksi</th>
            </tr>
          </thead>
          <tbody>
            {jobs.length === 0 ? (
              <tr><td colSpan={7} style={{ padding: 16, textAlign: "center", color: "var(--muted-foreground)" }}>Belum ada job cetak</td></tr>
            ) : jobs.map((j) => (
              <tr key={j.job_id} style={{ borderBottom: "1px solid var(--border)" }}>
                <td style={{ padding: 10, fontFamily: "monospace", fontSize: 11 }}>{j.job_id.slice(0, 8)}</td>
                <td style={{ padding: 10 }}>{j.session_id}</td>
                <td style={{ padding: 10 }}>{j.paper_size} @{j.resolution}dpi ×{j.quantity}</td>
                <td style={{ padding: 10 }}>
                  <span style={{ color: statusColor(j.status), fontWeight: 500 }}>{j.status}</span>
                  {j.status === "printing" ? <span style={{ color: "var(--muted-foreground)" }}> {Math.round(j.progress)}%</span> : null}
                </td>
                <td style={{ padding: 10 }}>{j.attempts}/{j.max_attempts}</td>
                <td style={{ padding: 10, fontSize: 12, color: "var(--muted-foreground)", maxWidth: 200, overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>{j.error || "-"}</td>
                <td style={{ padding: 10, display: "flex", gap: 6 }}>
                  <button onClick={() => showPreview(j)} style={{ padding: "4px 10px", borderRadius: 6, border: "1px solid var(--border)", background: "var(--card)", cursor: "pointer", fontSize: 12 }}>Preview</button>
                  {j.status === "failed" || j.status === "cancelled" ? (
                    <button onClick={() => retry(j.job_id)} style={{ padding: "4px 10px", borderRadius: 6, border: "none", background: "var(--accent)", color: "white", cursor: "pointer", fontSize: 12 }}>Retry</button>
                  ) : null}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      {preview ? (
        <div onClick={() => setPreview(null)} style={{ position: "fixed", inset: 0, background: "rgba(0,0,0,0.6)", display: "flex", alignItems: "center", justifyContent: "center", zIndex: 100, cursor: "pointer" }}>
          <div onClick={(e) => e.stopPropagation()} style={{ background: "var(--card)", padding: 16, borderRadius: 12, maxWidth: 560, cursor: "default" }}>
            <div style={{ display: "flex", justifyContent: "space-between", marginBottom: 8 }}>
              <b style={{ fontSize: 14 }}>Print Preview — {preview.paper_size} @{preview.resolution}dpi</b>
              <button onClick={() => setPreview(null)} style={{ border: "none", background: "none", cursor: "pointer", fontSize: 16 }}>✕</button>
            </div>
            <img src={preview.url} alt="print preview" style={{ maxWidth: "100%", maxHeight: 480, border: "1px solid var(--border)", borderRadius: 8 }} />
            <div style={{ fontSize: 12, color: "var(--muted-foreground)", marginTop: 8 }}>
              Output cetak: {preview.print_width}×{preview.print_height}px
            </div>
          </div>
        </div>
      ) : null}
    </div>
  );
}
