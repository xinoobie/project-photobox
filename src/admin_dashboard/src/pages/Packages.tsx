import { useEffect, useState, type FormEvent } from "react";
import { api, type Package } from "../api/client";
import StatCard from "../components/StatCard";

export default function Packages() {
  const [packages, setPackages] = useState<Package[]>([]);
  const [loading, setLoading] = useState(true);
  const [open, setOpen] = useState(false);
  const [form, setForm] = useState({ name: "", price: "", photoCount: "10", retakeLimit: "3", category: "" });

  useEffect(() => {
    load();
  }, []);

  const load = async () => {
    setLoading(true);
    try {
      setPackages(await api.listPackages());
    } catch {
      setPackages([]);
    } finally {
      setLoading(false);
    }
  };

  const openAdd = () => { setOpen(true); setForm({ name: "", price: "0", photoCount: "10", retakeLimit: "3", category: "" }); };
  const closeAdd = () => setOpen(false);

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    try {
      const p = await api.createPackage({
        name: form.name,
        price: parseFloat(form.price),
        photo_count: parseInt(form.photoCount, 10),
        retake_limit: parseInt(form.retakeLimit, 10),
        category: form.category || null,
        is_enabled: true,
      });
      setPackages((prev) => [...prev, p]);
      closeAdd();
    } catch (err: any) {
      alert("Gagal simpan: " + (err.response?.data?.detail || err.message));
    }
  };

  return (
    <div>
      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: 16 }}>
        <div>
          <h2 style={{ margin: 0, fontSize: 18, fontWeight: 600 }}>Packages</h2>
          <p style={{ margin: 0, fontSize: 13, color: "var(--muted-foreground)" }}>Kelola paket foto untuk penjualan.</p>
        </div>
        <button onClick={openAdd} style={{ padding: "8px 14px", borderRadius: 8, border: "1px solid var(--border)", background: "var(--accent)", color: "white", fontWeight: 600, cursor: "pointer", fontSize: 13 }}>
          + Tambah Package
        </button>
      </div>

      <div style={{ border: "1px solid var(--border)", borderRadius: 12, overflow: "hidden" }}>
        <table style={{ width: "100%", borderCollapse: "collapse", fontSize: 13 }}>
          <thead>
            <tr style={{ background: "var(--card)", borderBottom: "2px solid var(--border)" }}>
              <th style={{ padding: 10, textAlign: "left" }}>Nama</th>
              <th style={{ padding: 10, textAlign: "left" }}>Foto</th>
              <th style={{ padding: 10, textAlign: "left" }}>Harga (Rp)</th>
              <th style={{ padding: 10, textAlign: "left" }}>Retake</th>
              <th style={{ padding: 10, textAlign: "left" }}>Kategori</th>
              <th style={{ padding: 10, textAlign: "left" }}>Status</th>
            </tr>
          </thead>
          <tbody>
            {loading ? (
              <tr><td colSpan={6} style={{ padding: 16, textAlign: "center", color: "var(--muted-foreground)" }}>Memuat…</td></tr>
            ) : packages.length === 0 ? (
              <tr><td colSpan={6} style={{ padding: 16, textAlign: "center", color: "var(--muted-foreground)" }}>Tidak ada package</td></tr>
            ) : (
              packages.map((p) => (
                <tr key={p.id} style={{ borderBottom: "1px solid var(--border)" }}>
                  <td style={{ padding: 10 }}>{p.name}</td>
                  <td style={{ padding: 10 }}>{p.photo_count}</td>
                  <td style={{ padding: 10 }}>{p.price.toLocaleString()}</td>
                  <td style={{ padding: 10 }}>{p.retake_limit}</td>
                  <td style={{ padding: 10 }}>{p.category || "-"}</td>
                  <td style={{ padding: 10 }}>
                    <span style={{ color: p.is_enabled ? "var(--green)" : "var(--muted-foreground)", fontWeight: 500 }}>
                      {p.is_enabled ? "Aktif" : "Non-aktif"}
                    </span>
                  </td>
                </tr>
              ))
            )}
          </tbody>
        </table>
      </div>

      {open ? (
        <div style={{ position: "fixed", inset: 0, background: "rgba(0,0,0,0.4)", display: "flex", alignItems: "center", justifyContent: "center", zIndex: 100 }}>
          <form onSubmit={submit} style={{ background: "var(--card)", padding: 20, borderRadius: 12, width: 400, display: "flex", flexDirection: "column", gap: 12 }}>
            <h3 style={{ margin: 0, fontSize: 16, fontWeight: 600 }}>Tambah Package</h3>
            <input value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} placeholder="Nama package" style={{ width: "100%", padding: 8 }} />
            <input type="number" value={form.price} onChange={(e) => setForm({ ...form, price: e.target.value })} placeholder="Harga (Rp)" step="0.01" style={{ width: "100%", padding: 8 }} />
            <input type="number" value={form.photoCount} onChange={(e) => setForm({ ...form, photoCount: e.target.value })} placeholder="Jumlah foto" style={{ width: "100%", padding: 8 }} />
            <input type="number" value={form.retakeLimit} onChange={(e) => setForm({ ...form, retakeLimit: e.target.value })} placeholder="Batas retake" style={{ width: "100%", padding: 8 }} />
            <input value={form.category} onChange={(e) => setForm({ ...form, category: e.target.value })} placeholder="Kategori (opsional)" style={{ width: "100%", padding: 8 }} />
            <div style={{ display: "flex", gap: 8, justifyContent: "flex-end" }}>
              <button type="button" onClick={closeAdd} style={{ padding: "8px 12px", borderRadius: 8, border: "1px solid var(--border)", background: "var(--card)", cursor: "pointer" }}>Batal</button>
              <button type="submit" style={{ padding: "8px 12px", borderRadius: 8, border: "none", background: "var(--accent)", color: "white", cursor: "pointer", fontWeight: 600 }}>Simpan</button>
            </div>
          </form>
        </div>
      ) : null}
    </div>
  );
}
