import { useEffect, useState } from "react";
import { api, type AnalyticsReport } from "../api/client";
import StatCard from "../components/StatCard";

export default function Analytics() {
  const [report, setReport] = useState<AnalyticsReport | null>(null);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    api.analytics().then(setReport).finally(() => setLoading(false));
  }, []);

  if (loading) return <div style={{ padding: 20 }}>Memuat…</div>;

  return (
    <div>
      <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(200px, 1fr))", gap: 12, marginBottom: 16 }}>
        <StatCard label="Total Sesi" value={String(report?.total_sessions ?? 0)} color="var(--accent)" />
        <StatCard label="Total Pendapatan" value={`Rp ${report?.total_revenue?.toLocaleString() ?? 0}`} color="var(--green)" />
        <StatCard label="Total Cetak" value={String(report?.total_prints ?? 0)} color="var(--green)" />
        <StatCard label="Booth Aktif" value={String(report?.active_booths ?? 0)} color="var(--amber)" />
      </div>

      <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(420px, 1fr))", gap: 16 }}>
        <div style={{ background: "var(--card)", border: "1px solid var(--border)", borderRadius: 12, padding: 16 }}>
          <h2 style={{ margin: "0 0 12px", fontSize: 16, fontWeight: 600 }}>Laporan Harian</h2>
          <div style={{ overflowX: "auto" }}>
            <table style={{ width: "100%", borderCollapse: "collapse" }}>
              <thead>
                <tr style={{ textAlign: "left", color: "var(--muted-foreground)", fontSize: 12 }}>
                  <th style={{ padding: 6 }}>Tanggal</th>
                  <th style={{ padding: 6 }}>Sesi</th>
                  <th style={{ padding: 6 }}>Pendapatan (Rp)</th>
                  <th style={{ padding: 6 }}>Cetak</th>
                </tr>
              </thead>
              <tbody>
                {report?.daily.map((d) => (
                  <tr key={d.date} style={{ borderBottom: "1px solid var(--border)" }}>
                    <td style={{ padding: 6, fontSize: 13 }}>{d.date}</td>
                    <td style={{ padding: 6, fontSize: 13 }}>{d.sessions}</td>
                    <td style={{ padding: 6, fontSize: 13 }}>{d.revenue.toLocaleString()}</td>
                    <td style={{ padding: 6, fontSize: 13 }}>{d.prints}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>

        <div style={{ background: "var(--card)", border: "1px solid var(--border)", borderRadius: 12, padding: 16 }}>
          <h2 style={{ margin: "0 0 12px", fontSize: 16, fontWeight: 600 }}>Paket Populer</h2>
          <ul style={{ listStyle: "none", margin: 0, padding: 0 }}>
            {report?.popular.map((p) => (
              <li key={p.id} style={{ padding: "8px 0", borderBottom: "1px solid var(--border)" }}>
                <div style={{ fontWeight: 600 }}>{p.name}</div>
                <div style={{ fontSize: 12, color: "var(--muted-foreground)" }}>Rp {p.price.toLocaleString()} — {p.sessions} sesi</div>
              </li>
            ))}
          </ul>
        </div>
      </div>
    </div>
  );
}
