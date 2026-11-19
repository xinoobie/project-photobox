import { useEffect, useState } from "react";
import { api, type Gallery, type UploadQueueResponse } from "../api/client";
import StatCard from "../components/StatCard";

export default function Delivery() {
  const [galleries, setGalleries] = useState<Gallery[]>([]);
  const [queue, setQueue] = useState<UploadQueueResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [msg, setMsg] = useState("");

  const load = async () => {
    setLoading(true);
    try {
      const [g, q] = await Promise.all([api.listGalleries(), api.uploadQueue()]);
      setGalleries(g);
      setQueue(q);
    } catch {
      setMsg("Gagal memuat data delivery");
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => { load(); }, []);

  const process = async () => {
    const r = await api.processQueue(true);
    setMsg(`Diproses: ${r.completed ?? 0} selesai, ${r.failed ?? 0} gagal`);
    load();
  };
  const retry = async () => {
    const r = await api.retryQueue();
    setMsg(`${r.reset} upload di-reset untuk dicoba lagi`);
    load();
  };

  const stats = queue?.stats;

  return (
    <div>
      <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(160px, 1fr))", gap: 12, marginBottom: 16 }}>
        <StatCard label="Gallery" value={String(galleries.length)} color="var(--accent)" />
        <StatCard label="Pending" value={String(stats?.pending ?? 0)} color="var(--amber)" />
        <StatCard label="Completed" value={String(stats?.completed ?? 0)} color="var(--green)" />
        <StatCard label="Failed" value={String(stats?.failed ?? 0)} color="var(--red)" />
      </div>

      <div style={{ display: "flex", gap: 8, marginBottom: 16, alignItems: "center" }}>
        <button onClick={process} style={{ padding: "8px 14px", borderRadius: 8, border: "none", background: "var(--accent)", color: "white", fontWeight: 600, cursor: "pointer", fontSize: 13 }}>
          Proses Upload
        </button>
        <button onClick={retry} style={{ padding: "8px 14px", borderRadius: 8, border: "1px solid var(--border)", background: "var(--card)", cursor: "pointer", fontSize: 13 }}>
          Retry Failed
        </button>
        <button onClick={load} style={{ padding: "8px 14px", borderRadius: 8, border: "1px solid var(--border)", background: "var(--card)", cursor: "pointer", fontSize: 13 }}>
          Refresh
        </button>
        {msg ? <span style={{ color: "var(--green)", fontSize: 13 }}>{msg}</span> : null}
      </div>

      <div style={{ background: "var(--card)", border: "1px solid var(--border)", borderRadius: 12, padding: 16, marginBottom: 16 }}>
        <h2 style={{ margin: "0 0 12px", fontSize: 16, fontWeight: 600 }}>Digital Galleries</h2>
        <div style={{ overflowX: "auto" }}>
          <table style={{ width: "100%", borderCollapse: "collapse", fontSize: 13 }}>
            <thead>
              <tr style={{ textAlign: "left", color: "var(--muted-foreground)", fontSize: 12, borderBottom: "2px solid var(--border)" }}>
                <th style={{ padding: 8 }}>Gallery ID</th>
                <th style={{ padding: 8 }}>Sesi</th>
                <th style={{ padding: 8 }}>Foto</th>
                <th style={{ padding: 8 }}>Password</th>
                <th style={{ padding: 8 }}>Kedaluwarsa</th>
                <th style={{ padding: 8 }}>Status</th>
              </tr>
            </thead>
            <tbody>
              {loading ? (
                <tr><td colSpan={6} style={{ padding: 16, textAlign: "center", color: "var(--muted-foreground)" }}>Memuat…</td></tr>
              ) : galleries.length === 0 ? (
                <tr><td colSpan={6} style={{ padding: 16, textAlign: "center", color: "var(--muted-foreground)" }}>Belum ada gallery</td></tr>
              ) : galleries.map((g) => (
                <tr key={g.gallery_id} style={{ borderBottom: "1px solid var(--border)" }}>
                  <td style={{ padding: 8, fontFamily: "monospace", fontSize: 12 }}>{g.gallery_id}</td>
                  <td style={{ padding: 8 }}>{g.session_id}</td>
                  <td style={{ padding: 8 }}>{g.photo_count}</td>
                  <td style={{ padding: 8 }}>{g.password_protected ? "🔒 Ya" : "Tidak"}</td>
                  <td style={{ padding: 8, fontSize: 12 }}>{g.expires_at ? new Date(g.expires_at).toLocaleDateString() : "Tidak ada"}</td>
                  <td style={{ padding: 8 }}>
                    <span style={{ color: !g.is_active ? "var(--muted-foreground)" : g.is_expired ? "var(--red)" : "var(--green)", fontWeight: 500 }}>
                      {!g.is_active ? "Non-aktif" : g.is_expired ? "Kedaluwarsa" : "Aktif"}
                    </span>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>

      <div style={{ background: "var(--card)", border: "1px solid var(--border)", borderRadius: 12, padding: 16 }}>
        <h2 style={{ margin: "0 0 12px", fontSize: 16, fontWeight: 600 }}>Upload Queue (offline-safe)</h2>
        <div style={{ overflowX: "auto" }}>
          <table style={{ width: "100%", borderCollapse: "collapse", fontSize: 13 }}>
            <thead>
              <tr style={{ textAlign: "left", color: "var(--muted-foreground)", fontSize: 12, borderBottom: "2px solid var(--border)" }}>
                <th style={{ padding: 8 }}>#</th>
                <th style={{ padding: 8 }}>Remote Key</th>
                <th style={{ padding: 8 }}>Status</th>
                <th style={{ padding: 8 }}>Percobaan</th>
                <th style={{ padding: 8 }}>Error</th>
              </tr>
            </thead>
            <tbody>
              {(queue?.items ?? []).length === 0 ? (
                <tr><td colSpan={5} style={{ padding: 16, textAlign: "center", color: "var(--muted-foreground)" }}>Antrian kosong</td></tr>
              ) : (queue?.items ?? []).map((it) => (
                <tr key={it.id} style={{ borderBottom: "1px solid var(--border)" }}>
                  <td style={{ padding: 8 }}>{it.id}</td>
                  <td style={{ padding: 8, fontFamily: "monospace", fontSize: 12 }}>{it.remote_key}</td>
                  <td style={{ padding: 8 }}>
                    <span style={{ fontWeight: 500, color: it.status === "completed" ? "var(--green)" : it.status === "failed" ? "var(--red)" : "var(--amber)" }}>
                      {it.status}
                    </span>
                  </td>
                  <td style={{ padding: 8 }}>{it.attempts}/{it.max_attempts}</td>
                  <td style={{ padding: 8, fontSize: 12, color: "var(--muted-foreground)" }}>{it.last_error || "-"}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
}
