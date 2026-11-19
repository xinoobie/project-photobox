import { Link, Outlet, useLocation } from "react-router-dom";
import "./layout.css";

const navItems = [
  { path: "/", label: "Dashboard" },
  { path: "/transactions", label: "Transactions" },
  { path: "/sessions", label: "Sessions" },
  { path: "/packages", label: "Packages" },
  { path: "/hardware", label: "Hardware" },
  { path: "/printing", label: "Printing" },
  { path: "/storage", label: "Storage" },
  { path: "/analytics", label: "Analytics" },
  { path: "/vouchers", label: "Vouchers" },
  { path: "/delivery", label: "Delivery" },
  { path: "/users", label: "Users" },
  { path: "/settings", label: "Settings" },
];

export default function Layout() {
  const location = useLocation();
  let user = { username: "admin", role: "admin" };
  try {
    const raw = localStorage.getItem("admin_user");
    if (raw) user = JSON.parse(raw);
  } catch { /* ignore */ }
  const logout = () => {
    localStorage.removeItem("admin_token");
    localStorage.removeItem("admin_user");
    window.location.href = "/login";
  };

  return (
    <div style={{ display: "flex", height: "100vh", overflow: "hidden" }}>
      <aside
        style={{
          width: 240,
          background: "var(--card)",
          borderRight: "1px solid var(--border)",
          display: "flex",
          flexDirection: "column",
          padding: 16,
          gap: 8,
          overflowY: "auto",
        }}
      >
        <div style={{ fontWeight: 700, fontSize: 18, color: "var(--foreground)", marginBottom: 16 }}>
          Xinoobie Photobooth
        </div>
        {navItems.map((item) => (
          <Link
            key={item.path}
            to={item.path}
            style={{
              display: "flex",
              alignItems: "center",
              gap: 8,
              padding: "10px 12px",
              borderRadius: 8,
              textDecoration: "none",
              fontWeight: 500,
              fontSize: 14,
              color: location.pathname === item.path ? "var(--accent)" : "var(--muted-foreground)",
              background: location.pathname === item.path ? "var(--accent)/10" : "transparent",
              border: location.pathname === item.path ? `2px solid var(--accent)` : "1px solid var(--border)",
              transition: "all 0.15s",
            }}
          >
            {item.label}
          </Link>
        ))}
      </aside>

      <main
        style={{
          flex: 1,
          display: "flex",
          flexDirection: "column",
          overflow: "auto",
          background: "var(--bg)",
        }}
      >
        <header
          style={{
            display: "flex",
            alignItems: "center",
            justifyContent: "space-between",
            padding: "12px 20px",
            borderBottom: "1px solid var(--border)",
            background: "var(--card)",
          }}
        >
          <div>
            <h1 style={{ margin: 0, fontSize: 18, fontWeight: 700, color: "var(--foreground)" }}>
              Admin Dashboard
            </h1>
            <p style={{ margin: 0, fontSize: 12, color: "var(--muted-foreground)" }}>
              Overview of sessions, payments, hardware & storage
            </p>
          </div>
          <div style={{ display: "flex", alignItems: "center", gap: 12 }}>
            <div style={{ display: "flex", alignItems: "center", gap: 8, padding: "8px 12px", border: "1px solid var(--border)", borderRadius: 8, background: "var(--card)" }}>
              <span style={{ fontSize: 12 }}>👤</span>
              <span style={{ fontWeight: 500, color: "var(--foreground)", fontSize: 13 }}>{user.username}</span>
              <span style={{ fontSize: 11, color: "var(--muted-foreground)" }}>({user.role})</span>
            </div>
            <button onClick={logout} style={{ padding: "8px 12px", border: "1px solid var(--border)", borderRadius: 8, background: "var(--card)", cursor: "pointer", fontSize: 12, color: "var(--red)", fontWeight: 600 }}>
              Logout
            </button>
            <div style={{ padding: "6px 12px", border: "1px solid var(--border)", borderRadius: 8, background: "var(--card)", fontSize: 12, color: "var(--muted-foreground)" }}>
              <span style={{ display: "block", fontWeight: 500 }}>v0.1.0</span>
            </div>
          </div>
        </header>

        <div style={{ padding: 20 }}>
          <Outlet />
        </div>
      </main>
    </div>
  );
}
