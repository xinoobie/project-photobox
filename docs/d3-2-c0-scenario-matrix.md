# D3.2 — C0 16-Scenario Matrix

Repository: `D:\PERCODINGAN AI\Xinoobie-Photobooth`
Mode: **C0 only — read-only design document. Tidak ada test yang dijalankan atau ditulis.**
Bahasa: Bahasa Indonesia.

## Sumber skenario

16 skenario diambil persis dari dokumen otorisasi D3.2:

`C:/Users/Lenovo/AppData/Local/hermes/composer-pastes/pasted_content_2026-11-22_20-02-31-380_01cb24.txt`,
bagian **PART B — D3.2 PROVIDER-STATE RECONCILIATION**, sub-bab
“Skenario wajib” (baris 48–65). Tidak ada skenario ke-17 yang ditambahkan.

Teks asli:

1. Internal PENDING, provider PENDING.
2. Internal PENDING, provider PAID.
3. Internal PENDING, provider EXPIRED.
4. Internal PENDING, provider CANCELLED.
5. Internal PENDING, provider FAILED.
6. Provider timeout.
7. Provider unavailable.
8. Unknown provider status.
9. Amount mismatch.
10. Currency mismatch.
11. Provider transaction ID mismatch.
12. Order reference mismatch.
13. Internal PAID, provider belum PAID.
14. Internal EXPIRED/CANCELLED/FAILED, provider kemudian PAID.
15. Reconciliation dipanggil berkali-kali.
16. Dua reconciliation berjalan bersamaan.

## Konvensi matriks

- “Validation result” memakai kosakata D3.1: `accepted`, `quarantined`,
  `rejected`. Untuk error transport/status yang tidak usable, hasil audit
  dinyatakan `rejected` dengan `normalized_status` sesuai kontrak C0.
- Audit record selalu satu baris `payment_events` per percobaan:
  `event_type='reconciliation.attempt'`, `validation_status='reconciliation'`,
  `payload.correlation_id` unik, dan `payload.validation_outcome` sesuai kolom
  “Validation result”. Baris audit tidak mengunci dedup slot D3.1.
- Seed deterministik untuk C1: `order_ref=SIM-ORDER-882111`, amount `25000`,
  currency `IDR`, provider txn `SIM-TXN-882111`, internal session pending.
- “Dispatch” berarti memanggil lifecycle handler D1/D2 yang sudah ada. Entitlement
  hanya boleh berubah lewat `_grant_entitlement` pada jalur PAID normal.
- Jika dokumen asli tidak menyebut initial state (skenario 6–12, 15–16), matriks
  menetapkan PENDING sebagai baseline uji deterministik; ini adalah keputusan
  desain uji, bukan skenario baru.

---

## Matriks

| # | Initial internal state | Provider response | Expected validation result | Expected final internal state | Expected audit record | Retry? | Dispatch / entitlement? |
|---|---|---|---|---|---|---|---|
| 1 | Transaction PENDING; session waiting_payment | `PENDING`, order/amount/currency/txn id valid | `accepted` | Transaction tetap PENDING; session tetap waiting_payment | `reconciliation.attempt`, outcome accepted, before=after=pending, normalized=PENDING | Ya, dengan backoff | Tidak ada dispatch; tidak ada entitlement |
| 2 | Transaction PENDING; session waiting_payment | `PAID`, semua identity/amount/currency valid | `accepted` | Transaction PAID + paid_at; session READY; entitlement tepat 1 dari package snapshot | outcome accepted, before=pending after=paid, normalized=PAID, provider txn id tercatat | Tidak perlu | Dispatch jalur success D1/D2 diizinkan; entitlement mutation diizinkan tepat sekali |
| 3 | Transaction PENDING | `EXPIRED` valid | `accepted` | Transaction EXPIRED; session tidak berubah; entitlement 0 | outcome accepted, before=pending after=expired, normalized=EXPIRED | Tidak | Dispatch handler expired diizinkan; entitlement tidak boleh dibuat |
| 4 | Transaction PENDING | `CANCELLED` valid | `accepted` | Transaction CANCELLED; entitlement 0 | outcome accepted, before=pending after=cancelled, normalized=CANCELLED | Tidak | Dispatch handler cancelled diizinkan; entitlement tidak boleh dibuat |
| 5 | Transaction PENDING | `FAILED` valid | `accepted` | Transaction FAILED; entitlement 0 | outcome accepted, before=pending after=failed, normalized=FAILED | Tidak | Dispatch handler failed diizinkan; entitlement tidak boleh dibuat |
| 6 | Transaction PENDING (baseline uji) | `TIMEOUT` dari controlled timeout adapter | `rejected` | Transaction tetap PENDING; tidak boleh FAILED/PAID | outcome rejected, normalized=TIMEOUT, reason timeout, retryable=true | Ya, exponential backoff | Tidak ada dispatch; tidak ada entitlement |
| 7 | Transaction PENDING (baseline uji) | `PROVIDER_UNAVAILABLE` / connection exception | `rejected` | Transaction tetap PENDING | outcome rejected, normalized=PROVIDER_UNAVAILABLE, retryable=true | Ya, backoff | Tidak ada dispatch; tidak ada entitlement |
| 8 | Transaction PENDING (baseline uji) | `UNKNOWN` status, field lengkap tetapi status tidak dikenal | `rejected` | Transaction tetap PENDING | outcome rejected, normalized=UNKNOWN, reason unknown_status, retryable=true dengan delay/manual | Ya dengan delay/manual | Tidak ada dispatch; tidak ada entitlement |
| 9 | Transaction PENDING, amount internal 25000 | provider amount 10000 | `quarantined` | Transaction tetap PENDING | outcome quarantined, normalized=PAID/status valid tetapi amount mismatch, reason amount_mismatch | Tidak otomatis | Tidak ada dispatch; tidak ada entitlement |
| 10 | Transaction PENDING, currency IDR | provider currency USD | `quarantined` | Transaction tetap PENDING | outcome quarantined, reason currency_mismatch | Tidak otomatis | Tidak ada dispatch; tidak ada entitlement |
| 11 | Transaction PENDING, stored provider txn `SIM-TXN-882111` | provider txn `SIM-TXN-999999` | `quarantined` | Transaction tetap PENDING | outcome quarantined, reason provider_transaction_id_mismatch | Tidak otomatis | Tidak ada dispatch; tidak ada entitlement |
| 12 | Transaction PENDING, method_reference `SIM-ORDER-882111` | provider order_ref `SIM-ORDER-99999` | `rejected` | Transaction tetap PENDING | outcome rejected, reason order_reference_mismatch | Tidak otomatis | Tidak ada dispatch; tidak ada entitlement |
| 13 | Transaction PAID; entitlement sudah ada; session READY | provider masih `PENDING` | `accepted` | Transaction tetap PAID; entitlement tetap 1; session tetap READY | outcome accepted, before=after=paid, normalized=PENDING, reason no_downgrade | Boleh untuk monitoring, tanpa efek bisnis | Tidak ada dispatch state-changing; entitlement tidak berubah |
| 14 | Transaction EXPIRED / CANCELLED / FAILED; entitlement 0 | provider kemudian `PAID`, identity valid | `accepted` | Status closed tetap; `late_payment_exception` tercatat; entitlement tetap 0 | outcome accepted, before=closed after=closed, normalized=PAID, reason late_payment_closed_policy | Tidak | Hanya handler late-payment yang diizinkan; PAID dan entitlement dilarang |
| 15 | Transaction PENDING lalu PAID setelah attempt pertama | `PENDING` berkali-kali, lalu `PAID` sekali, lalu duplikat `PAID` | `accepted` untuk setiap attempt yang valid | Final PAID, entitlement tepat 1, session READY; repeated calls tidak menambah efek | Satu baris audit per attempt dengan correlation id berbeda; outcome accepted; duplicate tidak menambah entitlement | Ya, idempoten | Dispatch hanya attempt yang mengubah PENDING→PAID; entitlement tepat sekali |
| 16 | Transaction PENDING | Dua normalized `PAID` simultan dari dua request | `accepted` untuk satu winner; loser dicatat sebagai duplicate/conflict audit | Final PAID, entitlement tepat 1; tidak ada double state mutation | Dua baris audit attempt; satu correlation id winner, satu loser; reason race_resolved | Ya setelah konflik selesai, tanpa efek bisnis | Satu dispatch only; entitlement tepat sekali |

---

## Catatan verifikasi yang harus dipenuhi C1

Untuk setiap baris, assertion wajib mencakup:

- HTTP/result atau service result yang sesuai.
- `transactions.status`, `transactions.notes`, `sessions.status`.
- Jumlah `entitlements` untuk session yang sama.
- `package_snapshot` tidak berubah setelah entitlement ada.
- `payment_events` audit baris: event_type, validation_status, payload outcome,
  correlation ID, normalized provider status, before/after state.
- Tidak ada network call saat transaksi database terbuka.
- Revalidasi internal state sebelum commit (khusus 2–5, 13–16).
- Untuk 15–16: single business effect dan single entitlement.

## Kesiapan

Matriks ini siap dipakai sebagai spesifikasi test C1. Status implementasi:
**belum dimulai**. Rekomendasi C0 tetap **READY WITH CONDITIONS** sesuai
`docs/d3-2-c0-architecture-contract.md`. STOP; menunggu persetujuan Idun.
