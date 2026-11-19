import StatCard from "../components/StatCard";
import { api, type AnalyticsReport } from "../api/client";
import { useEffect, useState } from "react";
import { Link } from "react-router-dom";

export default function Dashboard() {
  const [report, setReport] = useState<AnalyticsReport | null>(null);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    api
      .analytics()
      .then(setReport)
      .finally(() => setLoading(false));
  }, []);

  if (loading) return <div style={{ padding: 20 }}>Loading…</div>;

  const kpis = [
    { label: "Total Sessions", value: String(report?.total_sessions ?? 0), color: "var(--accent)" },
    { label: "Revenue", value: `Rp ${report?.total_revenue?.toLocaleString() ?? 0}`, color: "var(--green)" },
    { label: "Total Prints", value: String(report?.total_prints ?? 0), color: "var(--blue)" },
    { label: "Active Booths", value: String(report?.active_booths ?? 0), color: "var(--amber)" },
  ];

  return (
    <div>
      <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(200px, 1fr))", gap: 16, marginBottom: 20 }}>
        {kpis.map((k) => (
          <StatCard key={k.label} label={k.label} value={k.value} color={k.color} />
        ))}
      </div>

      <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(420px, 1fr))", gap: 16 }}>
        <div style={{ background: "var(--card)", border: "1px solid var(--border)", borderRadius: 12, padding: 16 }}>
          <h2 style={{ margin: "0 0 12px", fontSize: 16, fontWeight: 600 }}>Revenue — Daily</h2>
          <div style={{ overflowX: "auto" }}>
            <table style={{ width: "100%", borderCollapse: "collapse" }}>
              <thead>
                <tr style={{ textAlign: "left", color: "var(--muted-foreground)", fontSize: 12 }}>
                  <th style={{ padding: 6 }}>Date</th>
                  <th style={{ padding: 6 }}>Sessions</th>
                  <th style={{ padding: 6 }}>Revenue (Rp)</th>
                  <th style={{ padding: 6 }}>Prints</th>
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
          <h2 style={{ margin: "0 0 12px", fontSize: 16, fontWeight: 600 }}>Popular Packages</h2>
          <div style={{ overflowX: "auto" }}>
            <table style={{ width: "100%", borderCollapse: "collapse" }}>
              <thead>
                <tr style={{ textAlign: "left", color: "var(--muted-foreground)", fontSize: 12 }}>
                  <th style={{ padding: 6 }}>Name</th>
                  <th style={{ padding: 6 }}>Price (Rp)</th>
                  <th style={{ padding: 6 }}>Sessions</th>
                </tr>
              </thead>
              <tbody>
                {report?.popular.map((p) => (
                  <tr key={p.id} style={{ borderBottom: "1px solid var(--border)" }}>
                    <td style={{ padding: 6, fontSize: 13 }}>{p.name}</td>
                    <td style={{ padding: 6, fontSize: 13 }}>{p.price.toLocaleString()}</td>
                    <td style={{ padding: 6, fontSize: 13 }}>{p.sessions}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      </div>
    </div>
  );
}
