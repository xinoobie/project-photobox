import { useEffect, useState } from "react";
import { api, type Session } from "../api/client";
import StatCard from "../components/StatCard";

export default function Sessions() {
  const [sessions, setSessions] = useState<Session[]>([]);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    api.listSessions().then(setSessions).finally(() => setLoading(false));
  }, []);

  const statusStyles: Record<string, { background: string; color: string }> = {
    active: { background: "rgba(217,119,6,0.1)", color: "var(--amber)" },
    complete: { background: "rgba(22,163,74,0.1)", color: "var(--green)" },
    completed: { background: "rgba(22,163,74,0.1)", color: "var(--green)" },
    cancelled: { background: "rgba(220,38,38,0.1)", color: "var(--red)" },
    recovered: { background: "rgba(37,99,235,0.1)", color: "var(--accent)" },
    refunded: { background: "rgba(220,38,38,0.1)", color: "var(--red)" },
  };

  return (
    <div>
      <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(180px, 1fr))", gap: 12, marginBottom: 16 }}>
        <StatCard label="Total Sessions" value={String(sessions.length)} color="var(--accent)" />
        <StatCard label="Aktif" value={String(sessions.filter(s => s.status === "active").length)} color="var(--amber)" />
        <StatCard label="Selesai" value={String(sessions.filter(s => s.status === "complete").length)} color="var(--green)" />
        <StatCard label="Dibatalkan" value={String(sessions.filter(s => s.status === "cancelled").length)} color="var(--red)" />
      </div>

      <div style={{ border: "1px solid var(--border)", borderRadius: 12, overflow: "hidden" }}>
        <table style={{ width: "100%", borderCollapse: "collapse", fontSize: 13 }}>
          <thead>
            <tr style={{ background: "var(--card)", borderBottom: "2px solid var(--border)" }}>
              <th style={{ padding: 10, textAlign: "left" }}>ID Sesi</th>
              <th style={{ padding: 10, textAlign: "left" }}>Package</th>
              <th style={{ padding: 10, textAlign: "left" }}>Status</th>
              <th style={{ padding: 10, textAlign: "left" }}>Foto</th>
              <th style={{ padding: 10, textAlign: "left" }}>Cetak</th>
              <th style={{ padding: 10, textAlign: "left" }}>Pendapatan</th>
              <th style={{ padding: 10, textAlign: "left" }}>Mulai</th>
            </tr>
          </thead>
          <tbody>
            {loading ? (
              <tr><td colSpan={7} style={{ padding: 16, textAlign: "center", color: "var(--muted-foreground)" }}>Memuat…</td></tr>
            ) : sessions.length === 0 ? (
              <tr><td colSpan={7} style={{ padding: 16, textAlign: "center", color: "var(--muted-foreground)" }}>Tidak ada sesi</td></tr>
            ) : (
              sessions.map((s) => (
                <tr key={s.id} style={{ borderBottom: "1px solid var(--border)" }}>
                  <td style={{ padding: 10, fontFamily: "monospace", fontSize: 12 }}>{s.session_id}</td>
                  <td style={{ padding: 10 }}>{s.package_id ?? "-"}</td>
                  <td style={{ padding: 10 }}>
                    <span style={{ ...(statusStyles[s.status] || {}), fontSize: 12, fontWeight: 500, padding: "2px 8px", borderRadius: 6 }}>
                      {s.status}
                    </span>
                  </td>
                  <td style={{ padding: 10 }}>{s.total_photos}</td>
                  <td style={{ padding: 10 }}>{s.total_prints}</td>
                  <td style={{ padding: 10 }}>{s.total_revenue.toLocaleString()}</td>
                  <td style={{ padding: 10, fontSize: 12 }}>
                    {s.started_at ? new Date(s.started_at).toLocaleString() : "-"}
                  </td>
                </tr>
              ))
            )}
          </tbody>
        </table>
      </div>
    </div>
  );
}
