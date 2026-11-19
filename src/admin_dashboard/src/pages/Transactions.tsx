import { useEffect, useState, type FormEvent } from "react";
import { api, type Transaction, type Package, type Camera, type Printer, type StorageUsage } from "../api/client";
import StatCard from "../components/StatCard";

type Filter = { paymentMethod: string; status: string };

export default function Transactions() {
  const [rows, setRows] = useState<Transaction[]>([]);
  const [loading, setLoading] = useState(true);
  const [filter, setFilter] = useState<Filter>({ paymentMethod: "", status: "" });
  const [msg, setMsg] = useState("");

  useEffect(() => {
    load();
  }, [filter]);

  const load = async () => {
    setLoading(true);
    try {
      const data = await api.listTransactions(filter.paymentMethod, filter.status);
      setRows(data);
      setMsg("");
    } catch (e: any) {
      setMsg("Gagal memuat transaksi");
    } finally {
      setLoading(false);
    }
  };

  const handleRefund = async (id: number) => {
    if (!confirm("Refund this transaction?")) return;
    try {
      await api.refundTransaction(id);
      setMsg("Refund diproses");
      load();
    } catch {
      setMsg("Gagal melakukan refund");
    }
  };

  const statusLabel = (s: string) => {
    switch (s) {
      case "completed": return "Lunas";
      case "pending": return "Menunggu";
      case "failed": return "Gagal";
      case "refunded": return "Dana kembali";
      default: return s;
    }
  };

  const methodLabels: Record<string, string> = {
    cash: "Tunai",
    qris_manual: "QRIS Manual",
    ewallet: "E-Wallet",
    gateway: "Gateway Online",
  };

  return (
    <div>
      <div style={{ display: "flex", gap: 12, flexWrap: "wrap", marginBottom: 16, alignItems: "center" }}>
        <div style={{ flex: 1, minWidth: 200 }}>
          <label style={{ display: "block", fontSize: 12, color: "var(--muted-foreground)", marginBottom: 4 }}>Metode</label>
          <select
            value={filter.paymentMethod}
            onChange={(e) => setFilter({ ...filter, paymentMethod: e.target.value })}
            style={{ width: "100%", padding: 8 }}
          >
            <option value="">Semua metode</option>
            <option value="cash">Cash</option>
            <option value="qris_manual">QRIS Manual</option>
            <option value="ewallet">E-Wallet</option>
            <option value="gateway">Gateway</option>
          </select>
        </div>
        <div style={{ flex: 1, minWidth: 200 }}>
          <label style={{ display: "block", fontSize: 12, color: "var(--muted-foreground)", marginBottom: 4 }}>Status</label>
          <select
            value={filter.status}
            onChange={(e) => setFilter({ ...filter, status: e.target.value })}
            style={{ width: "100%", padding: 8 }}
          >
            <option value="">Semua status</option>
            <option value="pending">Menunggu</option>
            <option value="completed">Lunas</option>
            <option value="failed">Gagal</option>
            <option value="refunded">Dana kembali</option>
          </select>
        </div>
        <button onClick={load} style={{ padding: "8px 14px", borderRadius: 8, border: "1px solid var(--border)", background: "var(--card)", cursor: "pointer", fontWeight: 500 }}>
          Refresh
        </button>
      </div>

      {msg ? <div style={{ color: "var(--green)", marginBottom: 8 }}>{msg}</div> : null}

      <div style={{ border: "1px solid var(--border)", borderRadius: 12, overflow: "hidden" }}>
        <table style={{ width: "100%", borderCollapse: "collapse", fontSize: 13 }}>
          <thead>
            <tr style={{ background: "var(--card)", borderBottom: "2px solid var(--border)" }}>
              <th style={{ padding: 10, textAlign: "left" }}>ID Transaksi</th>
              <th style={{ padding: 10, textAlign: "left" }}>Package</th>
              <th style={{ padding: 10, textAlign: "left" }}>Metode</th>
              <th style={{ padding: 10, textAlign: "left" }}>Jumlah</th>
              <th style={{ padding: 10, textAlign: "left" }}>Status</th>
              <th style={{ padding: 10, textAlign: "left" }}>Voucher</th>
              <th style={{ padding: 10, textAlign: "left" }}>Aksi</th>
            </tr>
          </thead>
          <tbody>
            {loading ? (
              <tr><td colSpan={7} style={{ padding: 16, textAlign: "center", color: "var(--muted-foreground)" }}>Memuat…</td></tr>
            ) : rows.length === 0 ? (
              <tr><td colSpan={7} style={{ padding: 16, textAlign: "center", color: "var(--muted-foreground)" }}>Tidak ada transaksi</td></tr>
            ) : (
              rows.map((t) => (
                <tr key={t.id} style={{ borderBottom: "1px solid var(--border)" }}>
                  <td style={{ padding: 10, fontFamily: "monospace", fontSize: 12 }}>{t.id}</td>
                  <td style={{ padding: 10 }}>{t.package_name}</td>
                  <td style={{ padding: 10 }}>{methodLabels[t.payment_method] || t.payment_method}</td>
                  <td style={{ padding: 10 }}>{t.amount.toLocaleString()}</td>
                  <td style={{ padding: 10 }}>
                    <span style={{ color: t.status === "completed" ? "var(--green)" : t.status === "pending" ? "var(--amber)" : "var(--red)", fontWeight: 500 }}>
                      {statusLabel(t.status)}
                    </span>
                  </td>
                  <td style={{ padding: 10 }}>{t.voucher_code || "-"}</td>
                  <td style={{ padding: 10 }}>
                    {t.status === "completed" ? (
                      <button onClick={() => handleRefund(t.id)} style={{ background: "var(--red)", color: "white", border: "none", padding: "4px 10px", borderRadius: 6, cursor: "pointer", fontSize: 12 }}>
                        Refund
                      </button>
                    ) : null}
                  </td>
                </tr>
              ))
            )}
          </tbody>
        </table>
      </div>
    </div>
  );
}
