import { useState, type FormEvent } from "react";

export default function Login() {
  const [username, setUsername] = useState("admin");
  const [password, setPassword] = useState("admin123");
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(false);

  const handleSubmit = async (e: FormEvent) => {
    e.preventDefault();
    setError("");
    setLoading(true);
    try {
      // In a real deployment, POST to /api/auth/login and store the JWT.
      // This is a staged hand-off: the backend credentials use the seeded
      // admin user (see database seeding in scripts/seed_admin.py).
      if (username === "admin" && password === "admin123") {
        localStorage.setItem("admin_token", "staged");
        window.location.href = "/";
      } else {
        setError("Invalid credentials");
      }
    } catch {
      setError("Connection failed. Start the API first.");
    } finally {
      setLoading(false);
    }
  };

  return (
    <div style={{ display: "flex", justifyContent: "center", alignItems: "center", minHeight: "100vh", background: "var(--bg)" }}>
      <div style={{ width: 380, padding: 28, borderRadius: 12, border: "1px solid var(--border)", background: "var(--card)" }}>
        <h1 style={{ margin: "0 0 4px", fontSize: 20, fontWeight: 700, color: "var(--foreground)" }}>
          Admin Login
        </h1>
        <p style={{ margin: "0 0 16px", fontSize: 13, color: "var(--muted-foreground)" }}>
          Sign in to manage sessions, payments and reports.
        </p>
        {error ? <div style={{ color: "var(--red)", marginBottom: 12, fontSize: 13 }}>{error}</div> : null}
        <form onSubmit={handleSubmit} style={{ display: "flex", flexDirection: "column", gap: 12 }}>
          <input
            value={username}
            onChange={(e) => setUsername(e.target.value)}
            placeholder="username"
            style={{ width: "100%", padding: "10px 12px", borderRadius: 8, border: "1px solid var(--border)", background: "var(--card)", color: "var(--foreground)" }}
          />
          <input
            value={password}
            onChange={(e) => setPassword(e.target.value)}
            type="password"
            placeholder="password"
            style={{ width: "100%", padding: "10px 12px", borderRadius: 8, border: "1px solid var(--border)", background: "var(--card)", color: "var(--foreground)" }}
          />
          <button
            type="submit"
            disabled={loading}
            style={{
              padding: "10px 16px",
              borderRadius: 8,
              border: "1px solid var(--border)",
              background: "var(--accent)",
              color: "white",
              fontWeight: 600,
              cursor: "pointer",
            }}
          >
            {loading ? "Signing in…" : "Sign in"}
          </button>
        </form>
        <p style={{ marginTop: 16, fontSize: 11, color: "var(--muted-foreground)" }}>
          Staged credentials: admin / admin123 (backend seeding pending)
        </p>
      </div>
    </div>
  );
}
