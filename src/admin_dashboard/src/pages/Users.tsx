import { useEffect, useState, type FormEvent } from "react";
import { api, type AuthUser } from "../api/client";

export default function Users() {
  const [users, setUsers] = useState<AuthUser[]>([]);
  const [loading, setLoading] = useState(true);
  const [open, setOpen] = useState(false);
  const [msg, setMsg] = useState("");
  const [form, setForm] = useState({ username: "", password: "", full_name: "", role: "operator", pin: "" });

  const load = async () => {
    setLoading(true);
    try { setUsers(await api.listUsers()); }
    catch { setMsg("Gagal memuat pengguna (butuh role admin)"); }
    finally { setLoading(false); }
  };
  useEffect(() => { load(); }, []);

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    try {
      await api.createUser({
        username: form.username, password: form.password,
        role: form.role, full_name: form.full_name || form.username,
        pin: form.pin || undefined,
      });
      setOpen(false);
      setForm({ username: "", password: "", full_name: "", role: "operator", pin: "" });
      setMsg("Pengguna dibuat");
      load();
    } catch (err: any) {
      setMsg(err.response?.data?.detail || "Gagal membuat pengguna");
    }
  };

  const toggleActive = async (u: AuthUser) => {
    await api.updateUser(u.id, { is_active: !u.is_active });
    load();
  };
  const toggleRole = async (u: AuthUser) => {
    await api.updateUser(u.id, { role: u.role === "admin" ? "operator" : "admin" });
    load();
  };

  return (
    <div>
      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: 16 }}>
        <div>
          <h2 style={{ margin: 0, fontSize: 18, fontWeight: 600 }}>Pengguna & Role</h2>
          <p style={{ margin: 0, fontSize: 13, color: "var(--muted-foreground)" }}>
            Admin (akses penuh) dan Operator (baca/jalankan).
          </p>
        </div>
        <button onClick={() => setOpen(true)} style={{ padding: "8px 14px", borderRadius: 8, border: "none", background: "var(--accent)", color: "white", fontWeight: 600, cursor: "pointer", fontSize: 13 }}>
          + Tambah Pengguna
        </button>
      </div>

      {msg ? <div style={{ color: "var(--green)", marginBottom: 12, fontSize: 13 }}>{msg}</div> : null}

      <div style={{ border: "1px solid var(--border)", borderRadius: 12, overflow: "hidden" }}>
        <table style={{ width: "100%", borderCollapse: "collapse", fontSize: 13 }}>
          <thead>
            <tr style={{ background: "var(--card)", borderBottom: "2px solid var(--border)", textAlign: "left" }}>
              <th style={{ padding: 10 }}>Username</th>
              <th style={{ padding: 10 }}>Nama</th>
              <th style={{ padding: 10 }}>Role</th>
              <th style={{ padding: 10 }}>Status</th>
              <th style={{ padding: 10 }}>Aksi</th>
            </tr>
          </thead>
          <tbody>
            {loading ? (
              <tr><td colSpan={5} style={{ padding: 16, textAlign: "center", color: "var(--muted-foreground)" }}>Memuat…</td></tr>
            ) : users.map((u) => (
              <tr key={u.id} style={{ borderBottom: "1px solid var(--border)" }}>
                <td style={{ padding: 10, fontWeight: 600 }}>{u.username}</td>
                <td style={{ padding: 10 }}>{u.full_name}</td>
                <td style={{ padding: 10 }}>
                  <span style={{ color: u.role === "admin" ? "var(--accent)" : "var(--muted-foreground)", fontWeight: 500 }}>{u.role}</span>
                </td>
                <td style={{ padding: 10 }}>
                  <span style={{ color: u.is_active ? "var(--green)" : "var(--red)", fontWeight: 500 }}>
                    {u.is_active ? "Aktif" : "Non-aktif"}
                  </span>
                </td>
                <td style={{ padding: 10, display: "flex", gap: 6 }}>
                  <button onClick={() => toggleRole(u)} style={{ padding: "4px 10px", borderRadius: 6, border: "1px solid var(--border)", background: "var(--card)", cursor: "pointer", fontSize: 12 }}>
                    Jadikan {u.role === "admin" ? "operator" : "admin"}
                  </button>
                  <button onClick={() => toggleActive(u)} style={{ padding: "4px 10px", borderRadius: 6, border: "1px solid var(--border)", background: "var(--card)", cursor: "pointer", fontSize: 12 }}>
                    {u.is_active ? "Non-aktifkan" : "Aktifkan"}
                  </button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      {open ? (
        <div style={{ position: "fixed", inset: 0, background: "rgba(0,0,0,0.4)", display: "flex", alignItems: "center", justifyContent: "center", zIndex: 100 }}>
          <form onSubmit={submit} style={{ background: "var(--card)", padding: 20, borderRadius: 12, width: 400, display: "flex", flexDirection: "column", gap: 12 }}>
            <h3 style={{ margin: 0, fontSize: 16, fontWeight: 600 }}>Tambah Pengguna</h3>
            <input value={form.username} onChange={(e) => setForm({ ...form, username: e.target.value })} placeholder="Username" style={{ width: "100%", padding: 8 }} />
            <input value={form.full_name} onChange={(e) => setForm({ ...form, full_name: e.target.value })} placeholder="Nama lengkap" style={{ width: "100%", padding: 8 }} />
            <input type="password" value={form.password} onChange={(e) => setForm({ ...form, password: e.target.value })} placeholder="Password" style={{ width: "100%", padding: 8 }} />
            <input value={form.pin} onChange={(e) => setForm({ ...form, pin: e.target.value })} placeholder="PIN (opsional)" style={{ width: "100%", padding: 8 }} />
            <select value={form.role} onChange={(e) => setForm({ ...form, role: e.target.value })} style={{ width: "100%", padding: 8 }}>
              <option value="operator">Operator</option>
              <option value="admin">Admin</option>
            </select>
            <div style={{ display: "flex", gap: 8, justifyContent: "flex-end" }}>
              <button type="button" onClick={() => setOpen(false)} style={{ padding: "8px 12px", borderRadius: 8, border: "1px solid var(--border)", background: "var(--card)", cursor: "pointer" }}>Batal</button>
              <button type="submit" style={{ padding: "8px 12px", borderRadius: 8, border: "none", background: "var(--accent)", color: "white", cursor: "pointer", fontWeight: 600 }}>Simpan</button>
            </div>
          </form>
        </div>
      ) : null}
    </div>
  );
}
