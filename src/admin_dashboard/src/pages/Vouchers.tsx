import { useEffect, useState, type FormEvent } from "react";
import { api, type Voucher } from "../api/client";

export default function Vouchers() {
  const [vouchers, setVouchers] = useState<Voucher[]>([]);
  const [loading, setLoading] = useState(true);
  const [open, setOpen] = useState(false);
  const [form, setForm] = useState({ code: "", discount_type: "percent", value: "", description: "", max_uses: "0" });

  useEffect(() => {
    api.listVouchers().then(setVouchers).finally(() => setLoading(false));
  }, []);

  const openAdd = () => { setOpen(true); setForm({ code: "", discount_type: "percent", value: "0", description: "", max_uses: "0" }); };
  const closeAdd = () => setOpen(false);

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    try {
      const v = await api.createVoucher({
        code: form.code,
        discount_type: form.discount_type as "percent" | "fixed",
        value: parseFloat(form.value),
        max_uses: parseInt(form.max_uses, 10),
        description: form.description || null,
      });
      setVouchers((prev) => [...prev, v]);
      closeAdd();
    } catch (err: any) {
      alert("Gagal simpan: " + (err.response?.data?.detail || err.message));
    }
  };

  return (
    <div>
      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: 16 }}>
        <div>
          <h2 style={{ margin: 0, fontSize: 18, fontWeight: 600 }}>Voucher</h2>
          <p style={{ margin: 0, fontSize: 13, color: "var(--muted-foreground)" }}>Buat kode diskon untuk transaksi.</p>
        </div>
        <button onClick={openAdd} style={{ padding: "8px 14px", borderRadius: 8, border: "1px solid var(--border)", background: "var(--accent)", color: "white", fontWeight: 600, cursor: "pointer", fontSize: 13 }}>
          + Tambah Voucher
        </button>
      </div>

      <div style={{ border: "1px solid var(--border)", borderRadius: 12, overflow: "hidden" }}>
        <table style={{ width: "100%", borderCollapse: "collapse", fontSize: 13 }}>
          <thead>
            <tr style={{ background: "var(--card)", borderBottom: "2px solid var(--border)" }}>
              <th style={{ padding: 10, textAlign: "left" }}>Kode</th>
              <th style={{ padding: 10, textAlign: "left" }}>Jenis</th>
              <th style={{ padding: 10, textAlign: "left" }}>Nilai</th>
              <th style={{ padding: 10, textAlign: "left" }}>Deskripsi</th>
              <th style={{ padding: 10, textAlign: "left" }}>Sisa pakai</th>
              <th style={{ padding: 10, textAlign: "left" }}>Status</th>
            </tr>
          </thead>
          <tbody>
            {loading ? (
              <tr><td colSpan={6} style={{ padding: 16, textAlign: "center", color: "var(--muted-foreground)" }}>Memuat…</td></tr>
            ) : vouchers.length === 0 ? (
              <tr><td colSpan={6} style={{ padding: 16, textAlign: "center", color: "var(--muted-foreground)" }}>Tidak ada voucher</td></tr>
            ) : (
              vouchers.map((v) => (
                <tr key={v.id} style={{ borderBottom: "1px solid var(--border)" }}>
                  <td style={{ padding: 10, fontFamily: "monospace" }}>{v.code}</td>
                  <td style={{ padding: 10 }}>{v.discount_type}</td>
                  <td style={{ padding: 10 }}>{v.discount_type === "percent" ? `${v.value}%` : `Rp ${v.value.toLocaleString()}`}</td>
                  <td style={{ padding: 10 }}>{v.description || "-"}</td>
                  <td style={{ padding: 10 }}>{v.max_uses > 0 ? `${v.max_uses - v.used}/${v.max_uses}` : "Tidak terbatas"}</td>
                  <td style={{ padding: 10 }}>
                    <span style={{ color: v.is_active ? "var(--green)" : "var(--muted-foreground)", fontWeight: 500 }}>
                      {v.is_active ? "Aktif" : "Non-aktif"}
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
            <h3 style={{ margin: 0, fontSize: 16, fontWeight: 600 }}>Tambah Voucher</h3>
            <input value={form.code} onChange={(e) => setForm({ ...form, code: e.target.value })} placeholder="Kode kupon" style={{ width: "100%", padding: 8 }} />
            <div style={{ display: "flex", gap: 8 }}>
              <select value={form.discount_type} onChange={(e) => setForm({ ...form, discount_type: e.target.value })} style={{ flex: 1, padding: 8 }}>
                <option value="percent">Persen (%)</option>
                <option value="fixed">Nilai tetap (Rp)</option>
              </select>
            </div>
            <input type="number" value={form.value} onChange={(e) => setForm({ ...form, value: e.target.value })} placeholder="Nilai diskon" style={{ width: "100%", padding: 8 }} />
            <input type="number" value={form.max_uses} onChange={(e) => setForm({ ...form, max_uses: e.target.value })} placeholder="Maksimal pakai (0 = tak terbatas)" style={{ width: "100%", padding: 8 }} />
            <textarea value={form.description} onChange={(e) => setForm({ ...form, description: e.target.value })} placeholder="Deskripsi (opsional)" style={{ width: "100%", padding: 8, resize: "vertical" }} />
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
