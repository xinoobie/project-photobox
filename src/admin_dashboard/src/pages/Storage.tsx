import { useEffect, useState } from "react";
import { api, type StorageUsage } from "../api/client";
import StatCard from "../components/StatCard";

export default function Storage() {
  const [usage, setUsage] = useState<StorageUsage | null>(null);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    api.storageUsage().then(setUsage).finally(() => setLoading(false));
  }, []);

  if (loading) return <div style={{ padding: 20 }}>Memuat…</div>;

  const totalUsed = usage!.session_count + usage!.print_job_count + usage!.gallery_count;

  return (
    <div>
      <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(180px, 1fr))", gap: 12, marginBottom: 16 }}>
        <StatCard label="Sesi" value={String(usage!.session_count)} color="var(--accent)" />
        <StatCard label="Print Job" value={String(usage!.print_job_count)} color="var(--green)" />
        <StatCard label="Gallery" value={String(usage!.gallery_count)} color="var(--blue)" />
      </div>

      <div style={{ background: "var(--card)", border: "1px solid var(--border)", borderRadius: 12, padding: 16 }}>
        <h2 style={{ margin: "0 0 12px", fontSize: 16, fontWeight: 600 }}>Ringkasan Penggunaan</h2>
        <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(200px, 1fr))", gap: 16 }}>
          <div style={{ padding: 12 }}>
            <div style={{ fontSize: 32, fontWeight: 700 }}>{usage!.session_count}</div>
            <div style={{ color: "var(--muted-foreground)", fontSize: 12 }}>Sesi terakhir</div>
          </div>
          <div style={{ padding: 12 }}>
            <div style={{ fontSize: 32, fontWeight: 700 }}>{usage!.print_job_count}</div>
            <div style={{ color: "var(--muted-foreground)", fontSize: 12 }}>Print job</div>
          </div>
          <div style={{ padding: 12 }}>
            <div style={{ fontSize: 32, fontWeight: 700 }}>{usage!.gallery_count}</div>
            <div style={{ color: "var(--muted-foreground)", fontSize: 12 }}>Gallery digital</div>
          </div>
        </div>
      </div>
    </div>
  );
}
