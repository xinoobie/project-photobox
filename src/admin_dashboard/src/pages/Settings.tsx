import { useEffect, useState } from "react";
import { api, type BackupInfo, type SystemSettings } from "../api/client";

export default function Settings() {
  const [settings, setSettings] = useState<SystemSettings>({});
  const [backups, setBackups] = useState<BackupInfo[]>([]);
  const [retention, setRetention] = useState("90");
  const [msg, setMsg] = useState("");
  const [pw, setPw] = useState({ old: "", next: "" });

  const load = async () => {
    try {
      const s = await api.getSettings();
      setSettings(s);
      setRetention(s.retention_days || "90");
      setBackups(await api.listBackups());
    } catch {
      setMsg("Gagal memuat pengaturan");
    }
  };
  useEffect(() => { load(); }, []);

  const saveRetention = async () => {
    const days = parseInt(retention, 10);
    if (!days || days < 1) { setMsg("Retention minimal 1 hari"); return; }
    await api.setRetention(days);
    setMsg(`Retention disimpan: ${days} hari`);
    load();
  };

  const toggle = async (key: string) => {
    const next = settings[key] === "true" ? "false" : "true";
    await api.updateSettings({ [key]: next });
    load();
  };

  const backup = async () => {
    const info = await api.createBackup("manual", true);
    setMsg(`Backup dibuat: ${info.name}`);
    load();
  };
  const restore = async (name: string) => {
    if (!confirm(`Restore dari ${name}? Data saat ini akan ditimpa.`)) return;
    await api.restoreBackup(name);
    setMsg(`Restore selesai: ${name}`);
    load();
  };
  const cleanup = async () => {
    if (!confirm("Hapus foto yang melewati masa retention?")) return;
    const r = await api.cleanupStorage();
    setMsg(`${r.removed} foto lama dibersihkan`);
  };
  const changePw = async () => {
    try {
      await api.changePassword(pw.old, pw.next);
      setMsg("Password diganti");
      setPw({ old: "", next: "" });
    } catch (err: any) {
      setMsg(err.response?.data?.detail || "Gagal ganti password");
    }
  };

  const card = { background: "var(--card)", border: "1px solid var(--border)", borderRadius: 12, padding: 16, marginBottom: 16 } as const;
  const btn = { padding: "8px 14px", borderRadius: 8, border: "1px solid var(--border)", background: "var(--card)", cursor: "pointer", fontSize: 13 } as const;

  return (
    <div>
      <h2 style={{ margin: "0 0 4px", fontSize: 18, fontWeight: 600 }}>Pengaturan Sistem</h2>
      <p style={{ margin: "0 0 16px", fontSize: 13, color: "var(--muted-foreground)" }}>
        Retensi data, kiosk, backup, dan keamanan akun.
      </p>
      {msg ? <div style={{ color: "var(--green)", marginBottom: 12, fontSize: 13 }}>{msg}</div> : null}

      <div style={card}>
        <h3 style={{ margin: "0 0 12px", fontSize: 15, fontWeight: 600 }}>Retensi Data Pelanggan</h3>
        <div style={{ display: "flex", gap: 8, alignItems: "center", flexWrap: "wrap" }}>
          <input type="number" value={retention} onChange={(e) => setRetention(e.target.value)} style={{ width: 100, padding: 8 }} />
          <span style={{ fontSize: 13, color: "var(--muted-foreground)" }}>hari</span>
          <button onClick={saveRetention} style={{ ...btn, background: "var(--accent)", color: "white", border: "none", fontWeight: 600 }}>Simpan</button>
          <button onClick={cleanup} style={btn}>Bersihkan Foto Lama</button>
        </div>
        <p style={{ margin: "8px 0 0", fontSize: 12, color: "var(--muted-foreground)" }}>
          Foto hanya dihapus setelah melewati masa retensi ini (kebijakan eksplisit).
        </p>
      </div>

      <div style={card}>
        <h3 style={{ margin: "0 0 12px", fontSize: 15, fontWeight: 600 }}>Mode Kiosk & Auto-Start</h3>
        <div style={{ display: "flex", gap: 12, flexWrap: "wrap" }}>
          <button onClick={() => toggle("kiosk_mode")} style={btn}>
            Kiosk Mode: <b style={{ color: settings.kiosk_mode === "true" ? "var(--green)" : "var(--muted-foreground)" }}>{settings.kiosk_mode === "true" ? "ON" : "OFF"}</b>
          </button>
          <button onClick={() => toggle("auto_start")} style={btn}>
            Auto-Start: <b style={{ color: settings.auto_start === "true" ? "var(--green)" : "var(--muted-foreground)" }}>{settings.auto_start === "true" ? "ON" : "OFF"}</b>
          </button>
        </div>
        <p style={{ margin: "8px 0 0", fontSize: 12, color: "var(--muted-foreground)" }}>
          Flag konfigurasi. Lockdown OS / startup diterapkan manual oleh operator (lihat README).
        </p>
      </div>

      <div style={card}>
        <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: 12 }}>
          <h3 style={{ margin: 0, fontSize: 15, fontWeight: 600 }}>Backup & Restore</h3>
          <button onClick={backup} style={{ ...btn, background: "var(--accent)", color: "white", border: "none", fontWeight: 600 }}>+ Backup Sekarang</button>
        </div>
        <table style={{ width: "100%", borderCollapse: "collapse", fontSize: 13 }}>
          <thead>
            <tr style={{ textAlign: "left", color: "var(--muted-foreground)", fontSize: 12, borderBottom: "2px solid var(--border)" }}>
              <th style={{ padding: 8 }}>Nama</th>
              <th style={{ padding: 8 }}>Ukuran</th>
              <th style={{ padding: 8 }}>Dibuat</th>
              <th style={{ padding: 8 }}>Aksi</th>
            </tr>
          </thead>
          <tbody>
            {backups.length === 0 ? (
              <tr><td colSpan={4} style={{ padding: 16, textAlign: "center", color: "var(--muted-foreground)" }}>Belum ada backup</td></tr>
            ) : backups.map((b) => (
              <tr key={b.name} style={{ borderBottom: "1px solid var(--border)" }}>
                <td style={{ padding: 8, fontFamily: "monospace", fontSize: 12 }}>{b.name}</td>
                <td style={{ padding: 8 }}>{(b.size_bytes / 1024).toFixed(1)} KB</td>
                <td style={{ padding: 8, fontSize: 12 }}>{new Date(b.created_at).toLocaleString()}</td>
                <td style={{ padding: 8 }}>
                  <button onClick={() => restore(b.name)} style={{ ...btn, padding: "4px 10px", fontSize: 12 }}>Restore</button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      <div style={card}>
        <h3 style={{ margin: "0 0 12px", fontSize: 15, fontWeight: 600 }}>Ganti Password</h3>
        <div style={{ display: "flex", gap: 8, flexWrap: "wrap", alignItems: "center" }}>
          <input type="password" value={pw.old} onChange={(e) => setPw({ ...pw, old: e.target.value })} placeholder="Password lama" style={{ padding: 8 }} />
          <input type="password" value={pw.next} onChange={(e) => setPw({ ...pw, next: e.target.value })} placeholder="Password baru (min 6)" style={{ padding: 8 }} />
          <button onClick={changePw} style={{ ...btn, background: "var(--accent)", color: "white", border: "none", fontWeight: 600 }}>Ganti</button>
        </div>
      </div>
    </div>
  );
}
