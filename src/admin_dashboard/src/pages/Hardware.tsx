import { useEffect, useState } from "react";
import { api, type Camera, type Printer } from "../api/client";

export default function Hardware() {
  const [cameras, setCameras] = useState<Camera[]>([]);
  const [printers, setPrinters] = useState<Printer[]>([]);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    api.listCameras().then(setCameras).finally(() => setLoading(false));
    api.listPrinters().then(setPrinters).finally(() => setLoading(false));
  }, []);

  const statusStyle = (enabled: boolean) => ({
    color: enabled ? "var(--green)" : "var(--muted-foreground)",
  });

  return (
    <div>
      <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(320px, 1fr))", gap: 16 }}>
        <div style={{ background: "var(--card)", border: "1px solid var(--border)", borderRadius: 12, padding: 16 }}>
          <h2 style={{ margin: "0 0 12px", fontSize: 16, fontWeight: 600 }}>Kamera</h2>
          {loading ? (
            <div style={{ textAlign: "center", color: "var(--muted-foreground)" }}>Memuat…</div>
          ) : cameras.length === 0 ? (
            <div style={{ textAlign: "center", color: "var(--muted-foreground)" }}>Tidak ada kamera terdaftar</div>
          ) : (
            <ul style={{ listStyle: "none", margin: 0, padding: 0 }}>
              {cameras.map((c) => (
                <li key={c.id} style={{ padding: "8px 0", borderBottom: "1px solid var(--border)" }}>
                  <span style={{ fontWeight: 600 }}>{c.device_name}</span>
                  <span style={{ marginLeft: 8, ...statusStyle(c.is_enabled)} }>
                    {c.is_enabled ? "Aktif" : "Non-aktif"}
                  </span>
                </li>
              ))}
            </ul>
          )}
        </div>

        <div style={{ background: "var(--card)", border: "1px solid var(--border)", borderRadius: 12, padding: 16 }}>
          <h2 style={{ margin: "0 0 12px", fontSize: 16, fontWeight: 600 }}>Printer</h2>
          {loading ? (
            <div style={{ textAlign: "center", color: "var(--muted-foreground)" }}>Memuat…</div>
          ) : printers.length === 0 ? (
            <div style={{ textAlign: "center", color: "var(--muted-foreground)" }}>Tidak ada printer terdaftar</div>
          ) : (
            <ul style={{ listStyle: "none", margin: 0, padding: 0 }}>
              {printers.map((p) => (
                <li key={p.id} style={{ padding: "8px 0", borderBottom: "1px solid var(--border)" }}>
                  <span style={{ fontWeight: 600 }}>{p.name} ({p.device_name})</span>
                  <span style={{ marginLeft: 8, ...statusStyle(p.is_enabled)} }>
                    {p.is_enabled ? "Aktif" : "Non-aktif"}
                  </span>
                </li>
              ))}
            </ul>
          )}
        </div>
      </div>
    </div>
  );
}
