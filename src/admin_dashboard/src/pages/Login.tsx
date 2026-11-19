import { useState, type FormEvent } from "react";
import { api } from "../api/client";

export default function Login() {
  const [mode, setMode] = useState<"password" | "pin">("password");
  const [username, setUsername] = useState("admin");
  const [password, setPassword] = useState("");
  const [pin, setPin] = useState("");
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(false);

  const finish = (token: string, user: { username: string; role: string }) => {
    localStorage.setItem("admin_token", token);
    localStorage.setItem("admin_user", JSON.stringify(user));
    window.location.href = "/";
  };

  const handleSubmit = async (e: FormEvent) => {
    e.preventDefault();
    setError("");
    setLoading(true);
    try {
      const res = mode === "password"
        ? await api.login(username, password)
        : await api.pinLogin(pin);
      finish(res.token, res.user);
    } catch (err: any) {
      setError(err.response?.data?.detail || "Login gagal. Periksa kredensial.");
    } finally {
      setLoading(false);
    }
  };

  const tab = (m: "password" | "pin", label: string) => (
    <button
      type="button"
      onClick={() => { setMode(m); setError(""); }}
      style={{
        flex: 1, padding: "8px 12px", borderRadius: 8, cursor: "pointer",
        border: "1px solid var(--border)", fontWeight: 600, fontSize: 13,
        background: mode === m ? "var(--accent)" : "var(--card)",
        color: mode === m ? "white" : "var(--muted-foreground)",
      }}
    >
      {label}
    </button>
  );

  return (
    <div style={{ display: "flex", justifyContent: "center", alignItems: "center", minHeight: "100vh", background: "var(--bg)" }}>
      <div style={{ width: 380, padding: 28, borderRadius: 12, border: "1px solid var(--border)", background: "var(--card)" }}>
        <h1 style={{ margin: "0 0 4px", fontSize: 20, fontWeight: 700, color: "var(--foreground)" }}>
          Admin Login
        </h1>
        <p style={{ margin: "0 0 16px", fontSize: 13, color: "var(--muted-foreground)" }}>
          Masuk untuk mengelola sesi, pembayaran, dan laporan.
        </p>

        <div style={{ display: "flex", gap: 8, marginBottom: 16 }}>
          {tab("password", "Password")}
          {tab("pin", "PIN")}
        </div>

        {error ? <div style={{ color: "var(--red)", marginBottom: 12, fontSize: 13 }}>{error}</div> : null}

        <form onSubmit={handleSubmit} style={{ display: "flex", flexDirection: "column", gap: 12 }}>
          {mode === "password" ? (
            <>
              <input value={username} onChange={(e) => setUsername(e.target.value)}
                placeholder="username" autoComplete="username"
                style={{ width: "100%", padding: "10px 12px" }} />
              <input value={password} onChange={(e) => setPassword(e.target.value)}
                type="password" placeholder="password" autoComplete="current-password"
                style={{ width: "100%", padding: "10px 12px" }} />
            </>
          ) : (
            <input value={pin} onChange={(e) => setPin(e.target.value)}
              type="password" inputMode="numeric" placeholder="PIN admin"
              style={{ width: "100%", padding: "10px 12px", letterSpacing: 4 }} />
          )}
          <button type="submit" disabled={loading}
            style={{ padding: "10px 16px", borderRadius: 8, border: "none", background: "var(--accent)", color: "white", fontWeight: 600, cursor: "pointer" }}>
            {loading ? "Memproses…" : "Masuk"}
          </button>
        </form>

        <p style={{ marginTop: 16, fontSize: 11, color: "var(--muted-foreground)" }}>
          Default: admin / admin123 · PIN 123456. Segera ganti password setelah login pertama.
        </p>
      </div>
    </div>
  );
}
