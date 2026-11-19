import { CSSProperties } from "react";

export interface StatCardProps {
  label: string;
  value: string;
  sub?: string;
  color: string;
  style?: CSSProperties;
}

export default function StatCard({ label, value, sub, color, style }: StatCardProps) {
  return (
    <div
      style={{
        background: "var(--card)",
        border: "1px solid var(--border)",
        borderRadius: "12px",
        padding: "16px",
        minWidth: 200,
        boxShadow: "0 1px 3px rgba(0,0,0,0.08)",
        ...style,
      }}
    >
      <div style={{ color: "var(--muted-foreground)", fontSize: 13, fontWeight: 500, marginBottom: 4 }}>
        {label}
      </div>
      <div style={{ fontSize: 24, fontWeight: 700, color: "var(--foreground)", lineHeight: 1.2 }}>
        {value}
      </div>
      {sub ? <div style={{ color: "var(--muted-foreground)", fontSize: 12, marginTop: 2 }}>{sub}</div> : null}
    </div>
  );
}
