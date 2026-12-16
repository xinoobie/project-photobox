# D3.2 — Architecture Decision Addendum

Repository: `D:\PERCODINGAN AI\Xinoobie-Photobooth`
Jenis dokumen: **addendum keputusan arsitektur** atas dokumen D3.2 yang sudah ada.
Status: **design-only. Tidak ada izin implementasi.**

Addendum ini mencatat keputusan Idun untuk AR-1…AR-7. Dokumen historis, laporan audit,
decomposition, dan otorisasi D3/D3.2 asli **tidak diubah** dan tetap dipertahankan
sebagai bukti. Jika ada pernyataan lama yang bertentangan, addendum ini yang menjadi
superseding revision untuk status/keputusan arsitektur, bukan untuk menghapus bukti
historis.

---

## 1. Status keputusan

| ID | Keputusan Idun | Status |
|---|---|---|
| AR-1 | Expected provider identity tidak boleh ditetapkan dari `payment_method` atau `payment_events.provider_id` tanpa bukti otoritatif. Jika identitas tidak dapat dipastikan → `IDENTITY_UNRESOLVED`, audit-only. Ini adalah **blocking decision** untuk transisi reconciliation. | **BLOCKED** sampai sumber expected provider identity yang otoritatif ditemukan dan disetujui |
| AR-2 | Manual/admin-triggered melalui interface baru. Endpoint `/reconcile` existing tidak diubah atau dipakai ulang tanpa keputusan terpisah. Scheduler/background worker di luar scope. | **APPROVED** |
| AR-3 | Timeout 10 detik, maksimal 3 attempts, backoff 1s dan 2s, cap 4s, retry window 45 detik. Retry key stabil per logical run; correlation ID unik per attempt. | **APPROVED** |
| AR-4 | `dispatch_permitted` dan `entitlement_permitted` dihapus atau diganti dengan `ReconciliationPolicyOutcome` yang mempertimbangkan konteks transaksi internal. PAID pada transaksi closed → `LATE_EXCEPTION_AUDIT_ONLY`, tanpa dispatch dan entitlement. | **APPROVED** |
| AR-5 | RP-1 sampai RP-7 diadopsi sebagai urutan kerja internal, bukan phase resmi. RP-6 concurrency dirancang sebelum RP-4 dan RP-5. | **APPROVED** dengan revisi urutan |
| AR-6 | Gunakan addendum/superseding revision. Pertahankan dokumen historis dan otorisasi asli. | **APPROVED** — addendum ini adalah implementasi governance tersebut |
| AR-7 | Tetap design-only. Belum ada izin implementasi. | **APPROVED** |

Keputusan yang **sudah disetujui**: AR-2, AR-3, AR-4, AR-5, AR-6, AR-7.
Keputusan yang **masih membutuhkan bukti**: AR-1.

---

## 2. AR-1 — Expected provider identity (BLOCKED)

### Keputusan Idun

> Jangan menetapkan `payment_method` atau `payment_events.provider_id` sebagai
> expected provider identity tanpa bukti otoritatif. Gunakan `IDENTITY_UNRESOLVED`
> dan audit-only jika identitas tidak dapat dipastikan. Tetapkan ini sebagai
> blocking decision untuk transisi reconciliation.

### Status

- **BLOCKED** sampai sumber expected provider identity yang otoritatif ditemukan dan
  disetujui Idun.
- Policy audit-only untuk `IDENTITY_UNRESOLVED` adalah bagian dari keputusan ini,
  tetapi tidak membuka izin transisi.
- Semua jalur reconciliation yang memerlukan transisi state tetap diblokir oleh AR-1.

### Yang tidak boleh dijadikan expected identity tanpa bukti baru

- `transactions.payment_method` — nilai yang diverifikasi adalah teks metode
  pembayaran, bukan identitas provider yang terverifikasi.
- `payment_events.provider_id` — field ini tercatat sebagai observed provider pada
  event lama; tanpa bukti otoritatif, tidak boleh dianggap sebagai expected identity.
- `ProviderState.provider_id` dari adapter aktif — ini observed identity, bukan
  expected identity.

### Konsekuensi

- Jika expected identity tidak tersedia: `IDENTITY_UNRESOLVED` → audit-only, tanpa
  state transition, tanpa dispatch, tanpa entitlement.
- RP-1/RP-2 tidak boleh diimplementasikan sebagai transition authority sebelum
  blocker AR-1 selesai.
- Blocker ini lebih tinggi prioritasnya daripada rencana dual-source sebelumnya.

### Superseded

Rancangan “accepted `payment_events.provider_id` → alias `payment_method` →
`IDENTITY_UNRESOLVED`” dalam `docs/d3-2-blocking-findings-resolution-design.md`
bagian BF-1 **disupersede** oleh keputusan Idun di atas. Dokumen lama tetap
dipertahankan sebagai histori.

---

## 3. AR-2 — Reconciliation trigger

### Keputusan Idun

- Gunakan **manual/admin-triggered** melalui **interface baru**.
- Jangan mengubah atau menggunakan ulang endpoint `/reconcile` tanpa keputusan
  terpisah.
- Scheduler/background worker berada di luar scope D3.2.

### Status

**APPROVED.**

### Konsekuensi implementasi

- RP-5 boleh merancang interface baru untuk trigger manual/admin.
- Endpoint `POST /api/payment/{session_id}/reconcile` existing tetap dipertahankan
  dengan semantics saat ini: PAID→entitlement recovery.
- Tidak ada scheduler, worker, cron, atau periodic polling yang boleh ditambahkan
  dalam scope ini.
- Actor dan alasan rekonsiliasi harus tetap tercatat dalam audit payload ketika
  interface baru dirancang nanti; ini adalah detail desain lanjutan, bukan izin
  implementasi sekarang.

---

## 4. AR-3 — Retry policy

### Keputusan Idun

| Parameter | Nilai disetujui |
|---|---|
| Request timeout | 10 detik |
| Maximum attempts | 3 |
| Backoff | 1s, lalu 2s |
| Backoff cap | 4s |
| Retry window | 45 detik |
| Retry key | Stabil per logical run |
| Correlation ID | Unik per attempt |

### Status

**APPROVED.**

### Konsekuensi

- Nilai 45 detik menggantikan konflik retry window 30 detik pada rancangan sebelumnya.
- Rancangan timeout/backoff ini bukan konfigurasi aktual; ia menjadi kontrak yang
  disetujui untuk D3.2 ketika implementasi akhirnya diizinkan.
- Correlation ID per attempt tetap selaras dengan C0/C1.
- Retry key stabil per logical run dipakai untuk mengelompokkan audit attempts;
  manual recovery memulai logical run baru.

### Superseded

Retry window `30.0s` dalam `docs/d3-2-blocking-findings-resolution-design.md`
bagian BF-3 **disupersede** menjadi `45s`. Angka `30.0s` dan `1.5s` pada
`src/payment_engine/client.py` tetap merupakan code default existing untuk polling
checkout, bukan konfigurasi reconciliation.

---

## 5. AR-4 — Authorization model dan late PAID

### Keputusan Idun

- Hapus atau ganti `dispatch_permitted` dan `entitlement_permitted` dengan
  `ReconciliationPolicyOutcome`.
- `ReconciliationPolicyOutcome` harus mempertimbangkan konteks transaksi internal.
- PAID pada transaksi closed harus menjadi `LATE_EXCEPTION_AUDIT_ONLY`.
- Tidak ada dispatch dan tidak ada entitlement untuk late PAID pada closed state.

### Status

**APPROVED.**

### Konsekuensi

- PAID dari provider adalah fact, bukan authorization.
- C1 descriptive flags tidak boleh dipakai sebagai business authority.
- Late note D1/D2 tetap diizinkan sebagai audit note, bukan lifecycle dispatch.
- Semua effect harus melewati policy + revalidasi status internal.

### Superseded

Penggunaan `dispatch_permitted` / `entitlement_permitted` sebagai field yang
masih dipertahankan dalam C1 **disupersede** oleh keputusan ini. Bukti C1 dan
test 34-nya tetap historis; perubahan/ Penghapusan field hanya boleh terjadi saat
implementasi diizinkan.

---

## 6. AR-5 — RP-1…RP-7 sequencing

### Keputusan Idun

- RP-1 sampai RP-7 diadopsi sebagai **urutan kerja internal**.
- Mereka **bukan** phase resmi.
- RP-6 concurrency dirancang **sebelum** RP-4 dan RP-5.

### Status

**APPROVED dengan revisi urutan.**

### Urutan yang berlaku

```text
C1 approved
  → RP-1 Provider response revalidation
  → RP-2 Transition policy
  → RP-3 Audit writer
  → RP-6 Concurrency protection        (dirancang lebih awal)
  → RP-4 Reconciliation orchestration
  → RP-5 Trigger/adapter
  → RP-7 Scenario test coverage
```

### Konsekuensi

- RP-6 tidak lagi menunggu implementasi RP-4/RP-5 untuk desain claim/concurrency.
- RP-4 dan RP-5 harus memakai desain claim RP-6 sejak awal.
- Tidak ada phase baru yang diakui; semua tetap proposed internal sequencing.

### Superseded

Dependency graph pada
`docs/d3-2-blocking-findings-resolution-design.md` bagian BF-5 yang menempatkan
RP-6 setelah RP-5 **disupersede** oleh urutan di atas.

---

## 7. AR-6 — Document governance

### Keputusan Idun

- Gunakan addendum/superseding revision.
- Pertahankan dokumen historis dan otorisasi asli.
- Jangan mengubah status approval secara diam-diam.

### Status

**APPROVED.**

### Penerapan

Addendum ini:

- tidak mengubah otorisasi D3/D3.2 asli;
- tidak mengubah decomposition, independent review, C0/C1 reports, atau design doc;
- hanya menambahkan keputusan arsitektur baru dan penanda superseding;
- menyimpan seluruh dokumen historis sebagai bukti.

### Superseded status

| Dokumen historis | Bagian yang disupersede | Tidak dihapus |
|---|---|---|
| `docs/d3-2-implementation-decomposition.md` | Rekomendasi `READY FOR IMPLEMENTATION PLAN APPROVAL` dan AP-3/AP-5/AP-6 | Seluruh isi dan bukti tetap |
| `docs/d3-2-blocking-findings-resolution-design.md` | BF-1 identity chain, BF-3 retry window, BF-5 RP-6 order | Seluruh isi dan bukti tetap |
| `docs/d3-2-decomposition-independent-review.md` | Tidak disupersede sebagai verdict historis; tetap `READY WITH CONDITIONS` | Seluruh isi tetap |
| Otorisasi D3/D3.2 asli | Tidak disupersede | Tetap otoritatif |

---

## 8. AR-7 — Design-only gate

### Keputusan Idun

Tetap design-only. Belum ada izin implementasi.

### Status

**APPROVED.**

### Konsekuensi

- Tidak ada WP-1…WP-5 atau RP-1…RP-7 yang boleh dimulai.
- Tidak ada source, test, migration, schema, config, database, endpoint, provider,
  server, atau deployment yang boleh diubah.
- Semua keputusan di addendum ini adalah arsitektur/planning, bukan execution order.
- Addendum ini tidak menciptakan izin implementasi.

---

## 9. Ringkasan blocker yang tersisa

| Blocker | Status | Dampak |
|---|---|---|
| AR-1 expected provider identity otoritatif | **BLOCKED** | Semua transisi reconciliation diblokir; hanya `IDENTITY_UNRESOLVED` audit-only yang diizinkan secara policy |
| Izin implementasi | **Tidak ada** | AR-7 menetapkan design-only; tidak ada RP/WP yang boleh dimulai |
| Detail interface admin trigger | Belum didesain | AR-2 menyetujui prinsip interface baru, bukan implementasi/endpoint konkret |
| Bukti consumer compatibility untuk sentinel `reconciliation` | NOT VERIFIED | Perlu diuji saat implementasi diizinkan nanti |
| Multi-process/WAL/cross-host concurrency | NOT VERIFIED | Tidak boleh diklaim aman berdasarkan test single-process |

---

## 10. Safety invariants yang berlaku

1. Expected provider identity harus otoritatif; jika tidak ada → `IDENTITY_UNRESOLVED`, audit-only.
2. `payment_method`, `payment_events.provider_id`, dan observed `ProviderState.provider_id`
   tidak boleh dijadikan expected identity tanpa bukti otoritatif.
3. PAID observation adalah fact, bukan authorization.
4. PAID pada closed transaction → `LATE_EXCEPTION_AUDIT_ONLY`, tanpa dispatch/entitlement.
5. Entitlement hanya lewat jalur D1/D2 yang disetujui dan tepat sekali.
6. Trigger reconciliation memakai interface manual/admin baru; `/reconcile` existing tidak diubah.
7. Tidak ada scheduler/background worker dalam scope ini.
8. Timeout 10s, 3 attempts, backoff 1s/2s, cap 4s, retry window 45s.
9. Retry key stabil per logical run; correlation ID unik per attempt.
10. RP-6 concurrency dirancang sebelum RP-4/RP-5.
11. Dokumen historis dan otorisasi asli tidak diubah.
12. Tidak ada implementasi sampai Idun memberikan izin terpisah.

---

## 11. Final status

Addendum ini mencatat arsitektur yang disetujui Idun untuk D3.2.

**AR-1 tetap BLOCKED** sampai sumber expected provider identity yang otoritatif
ditemukan dan disetujui. **AR-7 tetap design-only**, sehingga tidak ada
implementasi RP/WP yang boleh dimulai.

**STOP dan tunggu keputusan Idun berikutnya.**
