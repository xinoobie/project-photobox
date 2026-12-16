# D3.2 — Final Technical Implementation Plan

Repository: `D:\PERCODINGAN AI\Xinoobie-Photobooth`
Mode dokumen: **READ-ONLY / DESIGN-ONLY. Dokumen ini bukan izin implementasi.**
Status: **IMPLEMENTATION PLAN APPROVED**.
Implementation authorization: **NOT GRANTED**.
Deployment authorization: **NOT GRANTED**.

---

## 0. Verdict

**IMPLEMENTATION PLAN APPROVED.**

Status persetujuan Idun:

| Item | Status |
|---|---|
| Implementation plan | **APPROVED** |
| Implementation authorization | **NOT GRANTED** |
| Deployment authorization | **NOT GRANTED** |

Alasan rencana disetujui:

1. Seluruh keputusan **AR-1 sampai AR-7** dan **PID-1 sampai PID-8** sudah disetujui.
2. Sumber otoritas D3.2 asli dan 16 skenario wajib sudah teridentifikasi dan tidak diubah.
3. Urutan **RP-1 → RP-2 → RP-3 → RP-6 → RP-4 → RP-5 → RP-7** sesuai AR-5; **RP-6 concurrency dirancang sebelum RP-4 dan RP-5**.
4. Konflik teknis nyata terhadap kode existing sudah diidentifikasi dan diberi perlakuan eksplisit dalam rencana ini, bukan dengan membuka kembali keputusan.
5. Semua batasan keamanan utama dipertahankan: ProviderState bukan otorisasi, PAID closed tetap `LATE_EXCEPTION_AUDIT_ONLY`, identity kosong/tidak dikenal/mismatch audit-only, D3.1 tidak diubah.

**Blocker untuk approval rencana: TIDAK ADA — rencana telah disetujui.**

**Implementation authorization: NOT GRANTED.**
**Deployment authorization: NOT GRANTED.**

PID-8 menyetujui design gate, bukan pelaksanaan. AR-7 juga menetapkan design-only.
Karena itu, dokumen ini **tidak** mengizinkan perubahan source, test, schema,
migration, config, database, endpoint, provider, server, atau deployment.

**Acceptance gate wajib sebelum D3.2 dinyatakan selesai:**

1. **Consumer compatibility untuk sentinel `reconciliation`** harus dibuktikan.
2. **Bukti konkurensi multi-process/WAL/cross-host** harus dikumpulkan.

Keduanya belum terpenuhi dan tidak boleh dinyatakan lulus hanya berdasarkan
bukti single-process atau asumsi desain.

---

## 1. Sumber otoritas dan dokumen pendukung

### 1.1 Otorisasi asli

Otorisasi D3.2 asli bukan file standalone di repository, tetapi dirujuk secara eksplisit oleh dokumen repo:

- `C:/Users/Lenovo/AppData/Local/hermes/composer-pastes/pasted_content_2026-11-22_20-02-31-380_01cb24.txt`
  — D3.2 Provider-State Reconciliation, PART A–D, 16 skenario wajib.
- `C:/Users/Lenovo/AppData/Local/hermes/composer-pastes/pasted_content_2026-11-22_08-06-50-218_ce021e.txt`
  — D3 master plan, D3.1–D3.5, checkpoint gate, dan acceptance criteria.

Repo tidak mengubah otorisasi asli. Koreksi urutan validasi D3.1 dicatat sebagai addendum/superseding note di dokumen C0.

### 1.2 Dokumen pendukung yang dipakai

- `docs/d3-2-architecture-decision-addendum.md`
- `docs/d3-2-provider-identity-persistence-design.md`
- `docs/d3-2-implementation-decomposition.md`
- `docs/d3-2-c0-architecture-contract.md`
- `docs/d3-2-c0-scenario-matrix.md`
- `docs/d3-2-readiness-audit.md`
- `docs/d3-2-c1-provider-state-report.md`
- Dokumen D3.1, D1, dan D2 yang menjadi baseline integrasi.

### 1.3 Keputusan yang berlaku

- AR-1: expected identity harus otoritatif; unresolved → `IDENTITY_UNRESOLVED`, audit-only.
- AR-2: trigger manual/admin lewat interface baru; `/reconcile` existing tidak diubah; tidak ada scheduler.
- AR-3: timeout 10s, 3 attempts, backoff 1s/2s, cap 4s, retry window 45s, retry key stabil, correlation ID unik per attempt.
- AR-4: `ReconciliationPolicyOutcome` menggantikan flag deskriptif; PAID closed → `LATE_EXCEPTION_AUDIT_ONLY`.
- AR-5: RP-1…RP-7 sebagai internal sequencing; RP-6 sebelum RP-4/RP-5.
- AR-6: dokumen historis dipertahankan; perubahan lewat addendum.
- AR-7: design-only; tidak ada izin implementasi.
- PID-1: canonical provider ID `simulation`, `midtrans`, `xendit`.
- PID-2: Single Active Provider; Midtrans/Xendit produksi; Simulation khusus testing.
- PID-3: tanpa automatic provider fallback.
- PID-4: provider identity immutable setelah ditetapkan.
- PID-5: provider identity dipersisten atomik saat order dibuat.
- PID-6: berlaku self-service dan staff-assisted.
- PID-7: transaksi lama tanpa identity tetap `IDENTITY_UNRESOLVED`, tanpa tebakan backfill.
- PID-8: design gate APPROVED; izin implementasi TIDAK diberikan.

AR-1 tidak dibuka kembali. Kebijakannya tetap: identitas tidak otoritatif → audit-only.
PID-1…PID-7 menyediakan sumber otoritatif yang disetujui untuk implementasi nanti,
yaitu `transactions.provider_id` hasil pemilihan Single Active Provider.

---

## 2. Konflik teknis nyata yang ditemukan dan perlakuan rencana

Konflik berikut bukan pembukaan kembali keputusan. Ini adalah ketidaksesuaian antara
keputusan yang disetujui dan kode existing yang harus ditangani saat implementasi.

| # | Konflik dengan kode existing | Perlakuan dalam rencana | Status |
|---|---|---|---|
| 1 | `MidtransSandboxProvider.create_order()` dan `XenditSandboxProvider.create_order()` fallback ke `SimulationProvider` saat unconfigured | Hapus fallback; unconfigured → `ProviderUnavailableError`; validasi configured sebelum order | Wajib, AC RP-1/F0 |
| 2 | Webhook memakai `list_providers()[0]` sebagai provider | Ganti dengan provider canonical hasil `transactions.provider_id`; observed adapter harus cocok | Wajib, AC RP-1 |
| 3 | `pay_start()` mengembalikan `provider="qris"` hardcoded | Kembalikan canonical provider ID dari expected identity | Wajib, AC F0 |
| 4 | `pay_start()` tidak memanggil `PaymentClient.start_order()` / engine | Tetap pertahankan bentuk order existing; integrasi lewat resolver bersama, bukan switching order flow penuh | Wajib, AC F0 |
| 5 | C1 `entitlement_permitted=True` untuk PAID tanpa status internal | Ganti dengan `ReconciliationPolicyOutcome`; flag tidak jadi otoritas | Wajib, AC RP-2 |
| 6 | `system_settings` belum punya active provider key | Tambah `active_qris_provider_id` dengan admin-only validation | Wajib, AC F0 |
| 7 | Kiosk `PaymentManager` menyimpan transaksi in-memory | Tidak dijadikan authority provider identity; self-service/staff-assisted wajib lewat DB transaction yang sama | Wajib, AC F0 |
| 8 | Terminal behavior PID-2/PID-3 bisa dibaca dua makna | Bedakan konteks: new order invalid → reject order; webhook/reconciliation legacy unresolved → audit-only | Dilock dalam rencana ini |
| 9 | PID-4 mengharuskan immutable tetapi mekanisme trigger belum dipilih | Gunakan guarded UPDATE sebagai mekanisme implementasi pertama; DB trigger ditunda sebagai opsi hardening | Dilock dalam rencana ini |

---

## 3. Prinsip desain yang tidak boleh dilanggar

1. ProviderState adalah fact, bukan authorization.
2. PAID dari provider tidak pernah cukup untuk dispatch atau entitlement.
3. Expected provider identity berasal dari `transactions.provider_id`, bukan `payment_method`, bukan `payment_events.provider_id`, bukan payload webhook, bukan `list_providers()[0]`.
4. Identity kosong, tidak dikenal, atau mismatch → audit-only; tanpa transisi, dispatch, atau entitlement.
5. PAID pada internal closed → `LATE_EXCEPTION_AUDIT_ONLY`; status tidak diubah; entitlement tetap 0.
6. Entitlement hanya lewat jalur D1/D2 existing dan tepat sekali.
7. `package_snapshot` immutable setelah entitlement dibuat.
8. D3.1 webhook ordering tidak diubah:

```text
signature → parse → locate transaction → business validation
→ accepted-only dedup → record → commit → dispatch (accepted only)
```

9. Reconciliation audit memakai `payment_events` dengan `validation_status='reconciliation'`, bukan `accepted`.
10. Tidak ada network call ketika DB transaction sedang terbuka.
11. Tidak ada scheduler/background worker.
12. Tidak ada provider nyata, kredensial produksi, transaksi sungguhan, Ubuntu Server, atau deployment dalam scope.
13. RP-1…RP-7 adalah internal sequencing, bukan phase resmi baru.

---

## 4. Urutan kerja dan dependency

### 4.1 Urutan resmi menurut AR-5

```text
C1 approved
  → F0 (provider identity foundation — prasyarat teknis, bukan RP baru)
  → RP-1 Provider response revalidation
  → RP-2 Transition policy
  → RP-3 Audit writer
  → RP-6 Concurrency protection        (dirancang sebelum RP-4/RP-5)
  → RP-4 Reconciliation orchestration
  → RP-5 Trigger/adapter
  → RP-7 Scenario test coverage
```

F0 bukan phase baru dan bukan RP tambahan. F0 adalah kumpulan pekerjaan fondasi
yang harus ada sebelum RP-1 dapat memvalidasi expected identity.

### 4.2 Dependency ringkas

| Item | Depends on | Alasan |
|---|---|---|
| F0 | C1, PID-1…PID-7 | RP-1 butuh `transactions.provider_id` dan active provider config |
| RP-1 | C1, C0, F0 | Validasi butuh expected identity |
| RP-2 | RP-1, AR-4 | Policy butuh hasil revalidation |
| RP-3 | RP-2, C0 audit decision | Audit writer butuh outcome policy |
| RP-6 | RP-3, AR-3, AR-5 | Claim design harus dipakai RP-4/RP-5 |
| RP-4 | RP-1, RP-2, RP-3, RP-6 | Orchestration tidak boleh menulis tanpa policy + claim |
| RP-5 | RP-4, RP-6, AR-2 | Trigger tidak boleh bypass policy/claim |
| RP-7 | RP-1…RP-6 | Evidence final dan 16 skenario |

---

## 5. F0 — Provider identity foundation

F0 adalah prasyarat teknis untuk RP-1.

### 5.1 Perubahan schema dan migration

**File existing yang diubah:**

- `src/database/schema.sql`
- `src/database/models.py`
- `src/database/database.py`

**Perubahan:**

1. Tambahkan kolom pada tabel `transactions`:

```sql
provider_id TEXT
```

Karakteristik:

- nullable;
- tanpa default yang mengarang provider;
- tidak ada backfill otomatis;
- tidak ada DROP/RESET table;
- canonical values: `simulation`, `midtrans`, `xendit`.

2. Tambahkan migration idempotent di `Database._run_migrations()` dengan pola
`PRAGMA table_info(transactions)` seperti migration `provider_transaction_id`.

```sql
ALTER TABLE transactions ADD COLUMN provider_id TEXT
```

3. Tambahkan default setting Single Active Provider di `system_settings`:

```sql
INSERT OR IGNORE INTO system_settings (key, value, description, updated_at)
VALUES (
  'active_qris_provider_id',
  '',
  'Single active QRIS provider: midtrans|xendit',
  '2026-11-24T00:00:00Z'
);
```

4. alignment ORM: tambahkan `provider_id` ke `Transaction`. Tambahkan juga
`currency` dan `provider_transaction_id` ke ORM karena keduanya sudah ada di DB
dan dipakai validasi ProviderState; tanpa ini `getattr()` menghasilkan `None`.

5. Tidak gunakan `src/database/migrations.py` karena direktori versioned migration
tidak dipakai; ikuti pola `_run_migrations()` existing.

6. DB trigger immutability **tidak** masuk implementasi pertama. Gunakan guarded
UPDATE sebagai mekanisme. Trigger `BEFORE UPDATE OF provider_id ... RAISE(ABORT)`
tetap opsi hardening terpisah.

### 5.2 Acceptance criteria F0-schema

- Fresh DB memiliki `transactions.provider_id`.
- Existing DB mendapat kolom tanpa kehilangan data.
- Migration dijalankan dua kali tanpa error.
- Legacy rows memiliki `provider_id = NULL`.
- Tidak ada backfill dari `payment_method`, `payment_events.provider_id`, atau `method_reference`.
- D3.1 partial unique index tidak berubah.
- Test: `tests/test_d32_provider_id_migration.py`.

### 5.3 Single Active Provider configuration

**File existing yang diubah:**

- `src/database/schema.sql` — default setting.
- `src/database/database.py` — migration seed setting.
- `src/api/system.py` — whitelist dan validasi.
- `src/admin_dashboard/src/pages/Settings.tsx` — selector admin.
- `src/admin_dashboard/src/api/client.ts` — type/API setting.

Aturan konfigurasi:

```text
system_settings['active_qris_provider_id'] ∈ {'', 'midtrans', 'xendit'}
```

- Satu nilai aktif saja.
- `midtrans`/`xendit` harus `is_configured=True` sebelum dipakai.
- `simulation` tidak tersedia sebagai pilihan customer/admin production; test
  memakai test double, bukan config.
- `''` atau unknown → active provider unresolved; `pay_start` ditolak.
- Hanya admin yang dapat mengubah setting; operator hanya dapat membaca.
- Pergantian setting hanya memengaruhi order baru.

### 5.4 PaymentClient, PaymentEngine, registry, dan `pay_start()`

**File existing yang diubah:**

- `src/payment_engine/provider_identity.py` — baru.
- `src/payment_engine/providers.py` — strict canonical resolver/no fallback.
- `src/payment_engine/client.py` — provider selection strict; `OrderResult.provider` canonical.
- `src/payment_engine/engine.py` — helper resolver pass-through.
- `src/api/payment.py` — `pay_start()` dan webhook identity resolution.
- `src/api/system.py` — active provider setting.

Alur `pay_start()`:

```text
1. operator/self-service POST /{session_id}/start
2. baca active_qris_provider_id
3. resolver canonical → midtrans|xendit
4. validasi adapter configured/available via engine/client registry
5. tulis atomik:
   UPDATE transactions
      SET provider_id=:pid,
          method_reference=COALESCE(method_reference,:ref),
          updated_at=:now
    WHERE id=:txn_id AND status IN ('pending','waiting_payment')
      AND (provider_id IS NULL OR provider_id=:pid)
6. commit
7. kembalikan order existing tanpa mengubah format order_id/qr_code/reference
   dengan provider = canonical provider ID
```

Aturan:

- Active provider tidak tersedia → 409/422; TANPA fallback.
- `provider_id` sudah ada dan sama → idempotent no-op.
- `provider_id` sudah ada dan berbeda → conflict/audit-only; tidak overwrite.
- Simulation untuk customer → ditolak.
- Self-service dan staff-assisted memakai endpoint yang sama, keduanya tersimpan di DB.
- Tidak ada perubahan format `order_id`, `qr_code`, `expires_at`, atau perilaku `verify` existing tanpa AC terpisah.

### 5.5 Webhook identity gate

Webhook tetap memakai urutan D3.1. Perubahan hanya:

- `provider = list_providers()[0]` diganti dengan adapter yang cocok dengan `txn.provider_id`.
- Expected = `txn.provider_id`.
- Observed = canonical ID adapter yang memproses webhook.
- Jika expected NULL/unknown → `IDENTITY_UNRESOLVED`, audit-only.
- Jika observed NULL/unknown → `IDENTITY_UNRESOLVED`, audit-only.
- Jika observed != expected → `PROVIDER_IDENTITY_MISMATCH`, audit-only/rejected.
- Tidak ada state transition, dispatch, atau entitlement dari delivery tersebut.

### 5.6 Acceptance criteria F0-integration

- `pay_start()` Midtrans aktif → `provider_id='midtrans'`.
- `pay_start()` Xendit aktif → `provider_id='xendit'`.
- Active provider unconfigured → order ditolak, tanpa Simulation fallback.
- `provider_id` immutable: second write berbeda → conflict.
- Webhook expected==observed → lanjut validasi D3.1.
- Webhook expected NULL/unknown/mismatch → audit-only, state statis.
- D3.1 focused suite tetap hijau.
- Test: `tests/test_d32_provider_identity.py`.

---

## 6. RP-1 — Provider response revalidation

**Purpose:** memvalidasi ProviderState fact terhadap expected identity dan internal data tanpa mutasi.

**Depends:** C1, C0, F0.

**File yang diubah/dibuat:**

- `src/payment_engine/provider_state.py`
- `src/payment_engine/provider_identity.py`
- `tests/test_d32_provider_state.py` — update assertion identity
- `tests/test_d32_provider_identity.py` — baru

**Scope:**

- canonical ID resolver: `simulation|midtrans|xendit`;
- expected identity: `transactions.provider_id`;
- observed identity: adapter canonical ID;
- order ref vs `method_reference`;
- provider txn ID vs `provider_transaction_id`;
- amount/currency;
- status normalization;
- error classification.

**Invariant:**

- RP-1 adalah facts/revalidation saja.
- Tidak ada DB write, dispatch, entitlement, scheduler, atau provider network call baru.
- Tidak ada fallback ke observed identity.
- `payment_method` dan `payment_events.provider_id` tidak dipakai sebagai expected identity.

**Acceptance criteria:**

- Identity unresolved/unknown/mismatch → audit-only/rejected; state tidak berubah.
- Amount/currency/provider txn mismatch → quarantined; state tidak berubah.
- Order reference mismatch → rejected; state tidak berubah.
- C1 34 tests tetap lulus setelah perbaikan assertion.
- Tidak ada test yang dilemahkan.

**Stop conditions:**

- Ada fallback ke observed identity atau Simulation.
- Expected identity tidak tersedia.
- Ada test D3.1/C1 yang dihapus atau dilemahkan.

---

## 7. RP-2 — Transition policy

**Purpose:** mengganti flag deskriptif C1 dengan keputusan kebijakan murni yang memakai konteks internal.

**Depends:** RP-1.

**File yang diubah/dibuat:**

- `src/payment_engine/reconciliation_policy.py` — baru
- `src/payment_engine/provider_state.py` — hapus/deprecate `dispatch_permitted`/`entitlement_permitted`
- `tests/test_d32_reconciliation_policy.py` — baru
- `tests/test_d32_provider_state.py` — update assertion flag

**Keluaran `ReconciliationPolicyOutcome` minimal:**

```text
TO_PAID
NO_OP_ALREADY_PAID
LATE_EXCEPTION_AUDIT_ONLY
AUDIT_ONLY
REJECT_IDENTITY_MISMATCH
QUARANTINE_BUSINESS_MISMATCH
```

**Input wajib:**

- internal transaction status;
- normalized provider status;
- expected/observed provider identity;
- order reference;
- provider transaction ID;
- amount/currency;
- entitlement state;
- payment event history;
- duplicate/concurrency claim;
- retryability.

**Acceptance criteria:**

- Internal PENDING + valid PAID → `TO_PAID`.
- Internal EXPIRED/CANCELLED/FAILED + PAID → `LATE_EXCEPTION_AUDIT_ONLY`; entitlement 0; dispatch 0.
- Internal PAID + provider PENDING → `NO_OP_ALREADY_PAID`; tidak ada downgrade.
- TIMEOUT/UNAVAILABLE/UNKNOWN/INVALID_RESPONSE → `AUDIT_ONLY`; tidak FAILED/PAID.
- Policy adalah pure function: tidak DB write, tidak network, tidak entitlement.
- Flag lama tidak dipakai layer efek.

**Stop conditions:**

- PAID saja dianggap otoritas.
- Flag `*_permitted` masih dipakai sebagai business authority.
- Policy menyentuh DB atau provider.

---

## 8. RP-3 — Audit writer

**Purpose:** mencatat setiap reconciliation attempt secara append-only tanpa mengubah dedup D3.1.

**Depends:** RP-2, C0 audit decision.

**File yang diubah/dibuat:**

- `src/api/payment_reconciliation.py` atau service module — bagian audit writer
- `src/database/database.py` — idealnya tidak berubah
- `tests/test_d32_reconciliation.py` — baru

**Konvensi audit:**

```text
event_type        = 'reconciliation.attempt'
validation_status = 'reconciliation'   # sentinel, BUKAN 'accepted'
```

Payload allowlist:

```text
source, actor, reason, attempt, retry_key, correlation_id,
provider_id expected/observed, provider_status_raw, normalized_status,
order_ref, provider_transaction_id, amount, currency,
internal_status_before/after, validation_outcome, validation_reason,
retryable, observed_at, retrieved_at
```

Dilarang: header, cookie, Authorization, API key, token, secret, credential,
full query string, qr_code, raw provider body.

**Acceptance criteria:**

- Satu baris audit per attempt.
- `retry_key` stabil per logical run; `correlation_id` unik per attempt.
- Actor dan reason tercatat.
- Tidak mengunci accepted-dedup slot D3.1.
- Tidak ada `validation_status='accepted'` untuk reconciliation.
- Append-only: tidak update/delete audit.
- Consumer compatibility untuk sentinel `reconciliation` diuji.
- D3.1 36 focused tests tetap hijau.

**Stop conditions:**

- Ada tabel/migrasi audit baru tanpa persetujuan.
- Audit ditulis sebagai `accepted`.
- Audit writer menyentuh `transactions`, `sessions`, atau `entitlements`.

---

## 9. RP-6 — Concurrency protection

**Purpose:** menjamin satu business effect untuk attempts paralel. Dirancang sebelum RP-4 dan RP-5 sesuai AR-5.

**Depends:** RP-3, AR-3, AR-5.

**File yang diubah/dibuat:**

- service module RP-4 — claim guard
- `tests/test_d32_reconciliation.py` — scenario 15/16
- `tests/test_d31_concurrency.py` — referensi pola, tidak dilemahkan

**Desain claim tanpa tabel baru:**

1. Provider retrieval dilakukan di luar DB transaction.
2. Masuk short DB transaction.
3. Re-read transaksi, entitlement, dan decision.
4. Claim = guarded status transition:

```sql
UPDATE transactions
   SET status = :next_status, ...
 WHERE id = :txn_id
   AND status = :expected_before_status
```

5. `rowcount=1` → winner; `rowcount=0` → loser/conflict audit.
6. Hanya winner yang dispatch dan, untuk `TO_PAID`, memanggil `_grant_entitlement` tepat sekali.
7. Loser menulis audit `race_resolved`, tanpa dispatch/entitlement.

**Retry binding:**

- timeout 10 detik;
- maksimal 3 attempts;
- backoff 1s lalu 2s;
- cap 4s;
- retry window 45 detik;
- retry key stabil per logical run;
- correlation ID unik per attempt;
- manual recovery = logical run baru.

**Acceptance criteria:**

- Skenario 16: dua PAID simultan → satu winner, satu conflict audit, entitlement tepat 1.
- Skenario 15: repeated calls → satu business effect.
- DB failure sebelum/during entitlement → rollback, tanpa partial state.
- Tidak ada klaim multi-process/WAL/cross-host tanpa bukti.

**Stop conditions:**

- Race hanya dibuktikan sequential.
- Double entitlement atau partial state muncul.
- Klaim konkurensi produksi tanpa evidence.

---

## 10. RP-4 — Reconciliation orchestration

**Purpose:** menjalankan retrieval → RP-1 → RP-2 → short DB transaction → RP-3 dengan aman.

**Depends:** RP-1, RP-2, RP-3, RP-6.

**File yang diubah/dibuat:**

- `src/payment_engine/reconciliation_service.py` — baru
- `src/payment_engine/reconciliation_retry.py` — baru/opsional digabung service
- `src/api/payment_reconciliation.py` — orchestration endpoint/service
- `src/api/payment.py` — hanya helper lifecycle existing yang diekspos, bukan ubah semantics
- `tests/test_d32_reconciliation.py`

**Decision flow:**

```text
resolve expected identity
→ retrieve provider state with controlled timeout
→ RP-1 revalidation
→ RP-2 policy
→ if audit-only/reject/quarantine: RP-3 audit; STOP
→ RP-6 claim inside short DB transaction
→ re-read internal state + entitlement
→ re-evaluate policy
→ if changed: rollback + conflict audit; STOP
→ execute narrow effect via D1/D2 handler
→ TO_PAID only: _grant_entitlement once
→ RP-3 audit
→ commit
```

**Invariant keras:**

- Tidak ada network call antara begin dan commit.
- Tidak ada entitlement logic baru.
- Tidak ada lifecycle handler baru.
- Closed payment tidak dihidupkan.
- `package_snapshot` tidak diubah.

**Acceptance criteria:**

- Skenario 1–14 berperilaku sesuai matrix.
- Late PAID closed → `LATE_EXCEPTION_AUDIT_ONLY`, entitlement 0.
- Revalidasi internal state sebelum commit terbukti.
- Rollback saat conflict/DB failure terbukti.
- Audit tanpa secret.

**Stop conditions:**

- Network call di dalam DB transaction.
- State berubah tanpa policy.
- Entitlement diberikan di luar D1/D2 path.

---

## 11. RP-5 — Manual/admin trigger

**Purpose:** menyediakan trigger rekonsiliasi manual/admin baru dengan actor dan reason.

**Depends:** RP-4, RP-6, AR-2.

**Endpoint usulan baru:**

```text
POST /api/admin/payments/{session_id}/reconcile
Body: { "reason": "..." }
Auth: require_admin
```

Endpoint existing `POST /api/payment/{session_id}/reconcile` **tidak diubah**.

**File yang diubah/dibuat:**

- `src/api/payment_reconciliation.py`
- `src/api/auth.py` — referensi `require_admin`/`require_operator`, tanpa mengubah role model
- `src/admin_dashboard/src/pages/Transactions.tsx` — tombol/aksi reconcile, opsional setelah backend
- `tests/test_d32_reconciliation.py`

**Aturan:**

- Admin/operator sesuai `require_admin` dapat memicu.
- Non-admin → 403.
- Reason wajib non-empty.
- Actor diambil dari user terautentikasi, bukan request body.
- Source = `manual`.
- Tidak ada recovery scheduler/background worker.
- Trigger tidak boleh bypass policy.
- Deny conditions: identity unresolved, active claim, attempts habis, retry window expired, provider unconfirmed.

**Acceptance criteria:**

- Audit payload memuat actor, reason, source.
- Policy reject → tidak ada mutasi state/entitlement.
- Endpoint existing `/reconcile` tetap PAID→entitlement recovery dan tidak dipakai ulang.
- Negative test role dan deny conditions lulus.

**Stop conditions:**

- Scheduler diusulkan.
- Endpoint existing diubah.
- Reason/actor tidak tercatat.

---

## 12. RP-7 — Scenario test coverage dan final evidence

**Purpose:** membuktikan 16 skenario wajib, regression, dan evidence akhir.

**Depends:** RP-1…RP-6.

**File baru saat implementasi:**

- `tests/test_d32_reconciliation.py`
- `docs/d3-2-provider-reconciliation-report.md`
- `docs/d3-2-test-evidence-report.md`
- `docs/d3-2-residual-risk-report.md`

Dokumen laporan tersebut **tidak dibuat sekarang**; hanya direncanakan sesuai otorisasi D3.2 asli saat implementasi diizinkan.

**Acceptance criteria umum:**

- 16/16 skenario lulus.
- C1 34, D3.1 36, payment API 14, lifecycle 19, concurrency 7 tetap lulus.
- Full suite dua kali di fresh process, 0 failed/0 errors, identik.
- Tidak ada test dilemahkan/dilewati.
- Tidak ada skenario ke-17.
- Angka aktual dari hasil run, bukan target hafalan.

---

## 13. Pemetaan 16 skenario D3.2

Catatan: skenario 6–12 dan 15–16 tidak menyebut initial state di otorisasi asli.
Baseline PENDING adalah keputusan test design C0, bukan skenario baru.

| # | Skenario asli | Test wajib | Expected decision/state | Audit/effect | Acceptance inti |
|---|---|---|---|---|---|
| 1 | Internal PENDING, provider PENDING | `test_s01_pending_pending_no_transition` | Tetap PENDING | accepted; retry backoff | Tidak ada dispatch/entitlement |
| 2 | Internal PENDING, provider PAID | `test_s02_pending_paid_transition` | PENDING → PAID | dispatch D1/D2 success sekali | Entitlement tepat 1 |
| 3 | Internal PENDING, provider EXPIRED | `test_s03_pending_expired_transition` | PENDING → EXPIRED | expired handler sekali | Entitlement 0 |
| 4 | Internal PENDING, provider CANCELLED | `test_s04_pending_cancelled_transition` | PENDING → CANCELLED | cancel handler sekali | Entitlement 0 |
| 5 | Internal PENDING, provider FAILED | `test_s05_pending_failed_transition` | PENDING → FAILED | failed handler sekali | Entitlement 0 |
| 6 | Provider timeout | `test_s06_timeout_no_failed_no_paid` | Tetap PENDING | rejected; retryable=true | Jangan FAILED/PAID |
| 7 | Provider unavailable | `test_s07_unavailable_no_mutation` | Tetap PENDING | rejected; retryable=true | Tanpa fallback |
| 8 | Unknown provider status | `test_s08_unknown_no_mutation` | Tetap PENDING | rejected; unknown_status | Tanpa transisi |
| 9 | Amount mismatch | `test_s09_amount_mismatch_quarantine` | Tetap PENDING | quarantined; amount_mismatch | Tanpa retry otomatis |
| 10 | Currency mismatch | `test_s10_currency_mismatch_quarantine` | Tetap PENDING | quarantined; currency_mismatch | Tanpa retry otomatis |
| 11 | Provider txn ID mismatch | `test_s11_txn_id_mismatch_quarantine` | Tetap PENDING | quarantined; txn_id_mismatch | Tidak reka ID |
| 12 | Order reference mismatch | `test_s12_order_ref_mismatch_rejected` | Tetap PENDING | rejected; order_reference_mismatch | Cocok dengan `method_reference` |
| 13 | Internal PAID, provider belum PAID | `test_s13_paid_provider_pending_no_downgrade` | Tetap PAID | accepted; no_downgrade | Entitlement tetap 1 |
| 14 | Closed + provider PAID | `test_s14_late_paid_closed_no_entitlement` | Closed tetap | `LATE_EXCEPTION_AUDIT_ONLY` | Dispatch 0, entitlement 0 |
| 15 | Reconciliation berulang | `test_s15_repeated_reconciliation_idempotent` | Final PAID | satu audit per attempt | Satu effect, ent=1 |
| 16 | Dua reconciliation bersamaan | `test_s16_concurrent_reconciliation_single_effect` | Satu winner | winner + conflict audit | Satu dispatch, ent=1 |

Setiap test wajib memeriksa:

- `transactions.status` dan `transactions.notes`;
- `sessions.status`;
- jumlah `entitlements`;
- `package_snapshot` tidak berubah;
- audit row: `event_type`, `validation_status`, `payload.validation_outcome`, `correlation_id`, normalized status, before/after;
- tidak ada network call saat DB transaction open;
- revalidasi internal sebelum commit;
- single effect untuk 15/16;
- identity gate expected vs observed aktif.

---

## 14. Daftar file yang akan diubah saat implementasi

### 14.1 Existing files

| File | Area | Perubahan |
|---|---|---|
| `src/database/schema.sql` | schema | `transactions.provider_id`, default active provider setting |
| `src/database/models.py` | ORM | `provider_id`, `currency`, `provider_transaction_id` alignment |
| `src/database/database.py` | migration | idempotent ADD COLUMN + seed setting |
| `src/payment_engine/providers.py` | registry | canonical ID, strict configured check, hapus fallback Simulation |
| `src/payment_engine/client.py` | PaymentClient | strict provider selection, canonical `OrderResult.provider` |
| `src/payment_engine/engine.py` | PaymentEngine | pass-through resolver, tetap ORM-free |
| `src/payment_engine/provider_state.py` | C1 | identity validation, hapus/deprecate flags, timeout wrapper bila perlu |
| `src/api/payment.py` | API | `pay_start()` canonical persist, webhook identity gate, expose lifecycle helper |
| `src/api/system.py` | admin config | whitelist + validasi `active_qris_provider_id` |
| `src/api/auth.py` | auth | referensi role; tidak mengubah model role |
| `src/admin_dashboard/src/pages/Settings.tsx` | admin UI | selector active provider |
| `src/admin_dashboard/src/api/client.ts` | admin UI | type/settings method |
| `src/admin_dashboard/src/pages/Transactions.tsx` | admin UI | tombol reconcile manual, opsional |
| `tests/conftest.py` | test fixture | seed provider identity untuk determinisme; jangan lemahkan test lama |
| `tests/test_d32_provider_state.py` | test | update assertion flag C1 |

### 14.2 File baru saat implementasi

| File | Tujuan |
|---|---|
| `src/payment_engine/provider_identity.py` | canonical resolver + expected/observed gate |
| `src/payment_engine/reconciliation_policy.py` | `ReconciliationPolicyOutcome` murni |
| `src/payment_engine/reconciliation_service.py` | orchestration + audit + claim integration |
| `src/payment_engine/reconciliation_retry.py` | retry/timeout binding, bisa digabung service |
| `src/api/payment_reconciliation.py` | interface manual/admin + service adapter |
| `tests/test_d32_provider_id_migration.py` | fresh/existing/repeated migration |
| `tests/test_d32_provider_identity.py` | resolver, immutability, no fallback, legacy NULL |
| `tests/test_d32_reconciliation_policy.py` | policy pure, late PAID, no authorization flags |
| `tests/test_d32_reconciliation.py` | 16 skenario + audit + trigger |
| `tests/test_d32_reconciliation_retry.py` | retry/timeout terminal conditions |
| `docs/d3-2-provider-reconciliation-report.md` | deliverable implementasi nanti |
| `docs/d3-2-test-evidence-report.md` | deliverable implementasi nanti |
| `docs/d3-2-residual-risk-report.md` | deliverable implementasi nanti |

---

## 15. Test command dan bukti yang harus dikumpulkan

Semua perintah dijalankan hanya setelah izin implementasi terpisah diberikan.
Gunakan venv2 dan `-p no:cacheprovider`.

```bash
PY="D:/PERCODINGAN AI/Xinoobie-Photobooth/venv2/Scripts/python.exe"

"$PY" -m pytest tests/test_d32_provider_id_migration.py -v -p no:cacheprovider
"$PY" -m pytest tests/test_d32_provider_identity.py -v -p no:cacheprovider
"$PY" -m pytest tests/test_d32_provider_state.py -v -p no:cacheprovider
"$PY" -m pytest tests/test_d32_reconciliation_policy.py -v -p no:cacheprovider
"$PY" -m pytest tests/test_d32_reconciliation.py -v -p no:cacheprovider
"$PY" -m pytest tests/test_d32_reconciliation_retry.py -v -p no:cacheprovider

"$PY" -m pytest tests/test_d3_webhook_business_validation.py \
  tests/test_d31_idempotency_scenarios.py \
  tests/test_d31_migration.py \
  tests/test_d31_concurrency.py -v -p no:cacheprovider

"$PY" -m pytest tests/test_payment_api.py -v -p no:cacheprovider
"$PY" -m pytest tests/test_payment_closed_terminal_lifecycle.py \
  tests/test_payment_expired_lifecycle.py -v -p no:cacheprovider

"$PY" -m pytest tests/ -q -p no:cacheprovider
"$PY" -m pytest tests/ -q -p no:cacheprovider
```

Bukti wajib:

- baseline `git status --short`, `git diff --stat`, `git diff --name-status`, `git ls-files --others --exclude-standard`, `git log -5 --oneline`;
- exit code dan pass/fail count aktual untuk setiap perintah;
- dua full-suite run fresh process dengan hasil identik;
- DB before/after: transactions, sessions, entitlements, payment_events;
- bukti `validation_status='reconciliation'` tidak mengunci dedup slot;
- bukti tidak ada secret di payload audit;
- bukti `package_snapshot` immutable;
- bukti satu entitlement untuk skenario 2, 15, 16;
- bukti late PAID entitlement 0;
- batasan konkurensi single-process dicatat, tidak diklaim multi-process.

---

## 16. Rollback strategy dan batasan deployment

### 16.1 Rollback per layer

1. **Schema/migration**
   - Sebelum migrasi, backup file DB lokal.
   - Migration bersifat additive; rollback code dapat meninggalkan kolom tanpa merusak data.
   - Jika harus memulihkan skema, restore dari backup.
   - Jangan `DROP COLUMN`, `DELETE`, `RESET`, atau backfill otomatis sebagai rollback cepat.

2. **Backend**
   - Simpan baseline file sebelum perubahan.
   - Rollback = kembalikan file backend ke versi baseline.
   - Jangan `git reset`, `clean`, `checkout`, `stash`, atau `commit`.

3. **API/admin**
   - Jika interface manual/admin bermasalah, nonaktifkan route/file baru dengan revert kode.
   - Endpoint `/reconcile` existing tidak boleh dijadikan pengganti.

4. **Config**
   - Jika active provider salah, admin menetapkan ulang melalui validasi.
   - Jangan fallback ke Simulation.

5. **Data**
   - Audit append-only dipertahankan.
   - Jangan menghapus payment event saat rollback.

### 16.2 Deployment limits

- Windows development laptop only.
- Repository lokal saja.
- Tidak ada Ubuntu Server.
- Tidak ada deploy.
- Tidak ada koneksi Midtrans/Xendit nyata.
- Tidak ada production credentials atau transaksi sungguhan.
- Tidak ada D3.3, D3.4, D3.5, atau D12.
- Tidak ada perubahan fitur photobooth lain.
- Production rollout memerlukan approval dan ops plan terpisah.

---

## 17. Risiko yang tetap harus diuji saat implementasi

| Risiko | Mitigasi dalam rencana | Status |
|---|---|---|
| Midtrans/Xendit fallback lama masih aktif | Hapus fallback; AC no fallback | Direncanakan |
| Webhook masih memakai `list_providers()[0]` | Ganti dengan expected provider adapter | Direncanakan |
| `entitlement_permitted` disalahpakai | Policy outcome menggantikan flag | Direncanakan |
| Kiosk in-memory bukan DB authority | Self-service/staff-assisted wajib lewat DB transaction yang sama | Direncanakan |
| Sentinel `reconciliation` tidak kompatibel dengan consumer lama | Consumer compatibility test; STOP bila gagal | **ACCEPTANCE GATE — WAJIB sebelum D3.2 selesai** |
| Multi-process/WAL/cross-host concurrency | Tidak diklaim; bukti harus dikumpulkan | **ACCEPTANCE GATE — WAJIB sebelum D3.2 selesai** |
| Active provider configuration detail | `system_settings['active_qris_provider_id']` dengan validasi admin | Direncanakan |
| Perubahan order behavior `pay_start()` | Preserve format order/qr/reference; AC eksplisit | Direncanakan |

---

## 18. Kesimpulan akhir

**Implementation plan: APPROVED.**
**Implementation authorization: NOT GRANTED.**
**Deployment authorization: NOT GRANTED.**

Tidak ada keputusan arsitektur yang dibuka kembali. Semua keputusan
**AR-1 sampai AR-7** dan **PID-1 sampai PID-8** tetap berlaku. Konflik teknis
yang ditemukan bukan konflik keputusan, melainkan ketidaksesuaian kode existing
yang sudah diberi perlakuan dalam rencana.

D3.2 belum dapat dinyatakan selesai sebelum kedua acceptance gate terpenuhi:

1. Consumer compatibility untuk sentinel `reconciliation`.
2. Bukti konkurensi multi-process/WAL/cross-host.

**Implementasi TIDAK diizinkan.**
**Deployment TIDAK diizinkan.**

**Verdict akhir: IMPLEMENTATION PLAN APPROVED — IMPLEMENTATION NOT AUTHORIZED — DEPLOYMENT NOT AUTHORIZED.**

**STOP.**
