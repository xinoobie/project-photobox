# D3.2 — Blocking Findings Resolution Design

Repository: `D:\PERCODINGAN AI\Xinoobie-Photobooth`
Mode: **DESIGN ONLY — READ-ONLY terhadap source, tests, migration, schema, config, database.**
Dokumen ini hanya rancangan koreksi untuk enam blocking findings:
`docs/d3-2-decomposition-independent-review.md` bagian 10 (B-1…B-6 / BF-1…BF-6).

Label status yang dipakai:

- **VERIFIED** — fakta yang benar-benar dibaca dari file/baris yang disebut.
- **PROPOSED** — rancangan desain, belum implementasi.
- **REQUIRES IDUN APPROVAL** — keputusan bisnis/operasional yang tidak boleh diasumsikan.
- **NOT VERIFIED** — tidak ada bukti di source yang diperiksa.

---

## 1. Executive summary

| Finding | Resolusi desain | Status |
|---|---|---|
| BF-1 Expected provider identity | Rantai resolusi: accepted `payment_events.provider_id` → alias `transactions.payment_method` yang disetujui → unresolved audit-only | PROPOSED + REQUIRES IDUN APPROVAL untuk alias map |
| BF-2 Reconciliation trigger | Manual/admin sebagai trigger utama; recovery-trigger opsional dengan sinyal eksplisit; scheduled worker ditolak untuk D3.2 | PROPOSED + REQUIRES IDUN APPROVAL |
| BF-3 Retry policy | Timeout 10s, 3 attempts, exp backoff 1s/2s/4s, retry window 30s, retry key stabil, correlation per attempt | PROPOSED + REQUIRES IDUN APPROVAL |
| BF-4 Late PAID taxonomy | Pemisahan observasi → lifecycle decision → effect; `LATE_EXCEPTION_AUDIT_ONLY` tanpa dispatch/entitlement | PROPOSED berbasis D1/D2 VERIFIED |
| BF-5 WP-3 split | Pecah menjadi RP-A…RP-G, semua proposed internal sequencing | PROPOSED + REQUIRES IDUN APPROVAL |
| BF-6 Verdict consistency | Addendum/superseding revision, dokumen lama tidak diubah diam-diam | PROPOSED + REQUIRES IDUN APPROVAL |

**Final recommendation:** **READY WITH CONDITIONS** untuk menjadi rancangan addendum,
bukan izin implementasi. Implementasi tetap diblokir sampai Idun menyetujui
semua approval requests di bagian 7.

---

## 2. BF-1 — Expected provider identity

### 2.1 Fakta VERIFIED

- `transactions` memiliki kolom `payment_method TEXT NOT NULL` dan
  `method_reference TEXT` (`src/database/schema.sql:148-166`).
- Migration menambahkan `transactions.provider_transaction_id TEXT`
  (`src/database/database.py:254-268`).
- `payment_events` memiliki kolom `provider_id` hasil migration D3.1
  (`src/database/database.py:229-250`).
- Tidak ada kolom `transactions.provider_id` yang diverifikasi.
- `PaymentClient._find_method()` memetakan `provider.name.split(" (")[0]`
  dengan `method_id` (`src/payment_engine/client.py:143-146`).
- Registry provider memakai key canonical:
  `Simulation`, `Midtrans`, `Xendit` (`src/payment_engine/providers.py:268-285`).
- Seed test memakai `payment_method='cash'`
  (`tests/conftest.py:90-92`), yang **bukan** key registry di atas.
- `config/config.json` `payment.supported_methods` = `["cash", "qris_manual", "ewallet"]`;
  tidak ada alias provider di sana.
- C1 `ProviderState.provider_id` hanya berasal dari `provider.name`
  (`src/payment_engine/provider_state.py:94-96`), jadi itu adalah observed identity,
  bukan expected identity.
- C1 sudah membandingkan provider transaction ID dengan
  `transactions.provider_transaction_id` (`provider_state.py:305-321`).

### 2.2 Resolution design

```text
expected_provider_id(order_ref):
  1. accepted payment_events.provider_id untuk order_ref yang sama
     (VERIFIED field; hanya jika baris accepted memang ada)
  2. jika tidak ada: alias(transactions.payment_method) → provider registry key
     (alias map PROPOSED + REQUIRES IDUN APPROVAL)
  3. jika alias tidak ada: IDENTITY_UNRESOLVED → audit-only, tanpa transisi
```

Aturan:

- Observed identity = `ProviderState.provider_id` dari adapter aktif.
- Expected identity = hasil resolusi di atas, **bukan** `ProviderState.provider_id`.
- Jika observed ≠ expected → `rejected`, audit, tanpa state change.
- Jika order reference mismatch → `rejected`.
- Jika amount/currency mismatch → `quarantined`.
- Jika provider transaction ID mismatch → `quarantined`.
- Jika `transactions.provider_transaction_id` NULL → unresolved identity;
  jangan mengarang ID dari pola `SIM-TXN-...` untuk D3.2; audit-only.
- Jika tidak ada accepted event dan alias map belum disetujui →
  `IDENTITY_UNRESOLVED`, bukan fallback ke SimulationProvider.

### 2.3 Approval requirement

- **REQUIRES IDUN APPROVAL:** sumber utama expected identity dan isi alias map
  (`cash`, `qris_manual`, `ewallet` → canonical provider apa).
- Tanpa keputusan ini, WP-1/WP-A tidak boleh dimulai.

---

## 3. BF-2 — Reconciliation trigger

### 3.1 Fakta VERIFIED

- Endpoint `POST /api/payment/{session_id}/reconcile` ada dan dilindungi
  `require_operator` (`src/api/payment.py:822-843`).
- Endpoint itu hanya untuk transaksi internal `paid` yang belum punya entitlement;
  transaksi non-PAID menghasilkan 409 (`src/api/payment.py:835-836`).
- Tidak ditemukan scheduler/Celery/APScheduler/background worker di `src/`
  (pencarian read-only: tanpa hasil).
- Otorisasi D3.2 meminta pengujian “missing webhook followed by provider-state
  reconciliation” (`pasted_content_2026-11-22_08-06-50-218_ce021e.txt:165`)
  tetapi tidak menentukan trigger teknis.
- `PaymentClient.poll_order()` adalah polling checkout, bukan reconciliation
  trigger (`src/payment_engine/client.py:86-99`).

### 3.2 Evaluasi opsi

| Opsi | Kapan | Allow | Deny | Idempotency | Concurrency | Observability | Operational risk | Status |
|---|---|---|---|---|---|---|---|---|
| Manual/admin-triggered | Operator memanggil trigger eksplisit setelah menduga webhook hilang | Operator authenticated; transaksi ada; expected identity resolvable; tidak ada active claim | Identity unresolved; active reconciliation; terlalu banyak attempt; provider belum dikonfirmasi | Satu `retry_key` per logical run; repeated run creates new key; efek bisnis tetap satu | Claim per order di DB transaksi pendek; loser → conflict audit | Response berisi `retry_key`, `correlation_id`, status; audit row per attempt | Operator error, rate-limiting manual | PROPOSED, REQUIRES IDUN APPROVAL |
| Recovery-triggered | Setelah sinyal recovery eksplisit, misalnya operator menandai “webhook missing” | Sinyal recovery terverifikasi; identity resolvable; tidak ada active claim | Tidak ada sinyal; sinyal tidak terverifikasi; status tidak eligible | Sama seperti manual | Sama | Audit mencatat trigger source = `recovery` | Signal quality; false positive bisa menambah beban provider | PROPOSED, REQUIRES IDUN APPROVAL |
| Scheduled/background worker | Periodic polling otomatis | Hanya jika scheduler baru disetujui dan concurrency multi-worker dibuktikan | Default: tidak diizinkan di D3.2 | Perlu distributed claim | Perlu lock lintas worker | Perlu run ID + metrik | Risiko tertinggi: infra baru, multi-process, provider rate limit | NOT VERIFIED untuk infra; PROPOSED DITOLAK untuk D3.2 |
| Combination | Manual + recovery eksplisit; tanpa scheduler | Keduanya memakai policy dan claim yang sama | Scheduler tetap out-of-scope | Konsisten via retry key | Konsisten via claim | Satu format audit | Pastikan tidak ada double trigger | PROPOSED, REQUIRES IDUN APPROVAL |

### 3.3 Rekomendasi desain

- Trigger utama D3.2: **manual/admin-triggered** dengan endpoint atau internal service
  yang jelas; **jangan** memakai endpoint `/reconcile` existing tanpa keputusan eksplisit,
  karena semanticsnya saat ini hanya PAID→entitlement recovery.
- Recovery-trigger hanya boleh ditambahkan jika Idun menyetujui definisi sinyal
  “missing webhook”.
- Scheduled/background worker **out-of-scope** untuk D3.2 karena tidak ada
  scheduler VERIFIED dan klaim multi-process belum terbukti.

---

## 4. BF-3 — Retry policy

### 4.1 Angka VERIFIED dari source

| Nilai | Sumber | Label | Catatan |
|---|---|---|---|
| `30.0` detik | `src/payment_engine/client.py:86` `poll_order(timeout: float = 30.0)` | EXISTING VERIFIED CONFIGURATION (default function, bukan config file) | Default polling checkout; belum diputuskan dipakai untuk reconciliation |
| `1.5` detik | `src/payment_engine/client.py:31` `_DEFAULT_POLL_SLOWDOWN = 1.5` | EXISTING VERIFIED CONFIGURATION (default function) | Poll slowdown checkout; bukan backoff reconciliation |

Tidak ada key timeout/backoff/retry di `config/config.json` (pemeriksaan read-only).

### 4.2 Rancangan konkret

| Item | Nilai / aturan | Alasan | Label |
|---|---|---|---|
| Request timeout | `10.0` detik | Cukup untuk adapter lokal/sandbox; lebih pendek dari default poll 30s agar operator tidak menunggu lama | PROPOSED DEFAULT + REQUIRES IDUN APPROVAL |
| Maximum attempts | `3` (1 initial + 2 retries) | Menangani transient timeout/unavailable tanpa loop tak berujung | PROPOSED DEFAULT + REQUIRES IDUN APPROVAL |
| Backoff strategy | exponential: attempt 2 setelah `1.0`s, attempt 3 setelah `2.0`s | Deterministik, mudah diuji, tidak menambah dependensi | PROPOSED DEFAULT + REQUIRES IDUN APPROVAL |
| Backoff cap | `4.0` detik | Mencegah retry terlalu jauh jika policy diubah di masa depan | PROPOSED DEFAULT + REQUIRES IDUN APPROVAL |
| Retry window | `30.0` detik total per logical run | Mengikat seluruh attempts agar tidak melewati batas operasional; selaras dengan angka poll existing, tetapi bukan konfigurasi aktual | PROPOSED DEFAULT + REQUIRES IDUN APPROVAL |
| Retry key | `retry_key = sha256(order_ref + payment_method + logical_run_id)` | Stabil lintas retry dalam satu logical run; logical run_id baru dibuat untuk manual recovery | PROPOSED + REQUIRES IDUN APPROVAL |
| Correlation ID | Unik per attempt, mengikuti C0/C1 | Audit per attempt tetap traceable | VERIFIED dari C0/C1; dipertahankan |
| Terminal conditions | accepted DA, rejected/quarantined DA, attempt=3, retry window=30s, identity unresolved, provider mismatch, closed late PAID | Menghindari retry pada kondisi yang tidak bisa membaik otomatis | PROPOSED + REQUIRES IDUN APPROVAL |
| Manual recovery | Operator membuat logical run baru dengan retry_key baru setelah kondisi diperbaiki | Tidak menyembunyikan kegagalan; audit lama tetap ada | PROPOSED + REQUIRES IDUN APPROVAL |

Aturan tambahan:

- Timeout dan unavailable **retryable**.
- Unknown status retryable hanya setelah delay/manual review, bukan auto-PAID/FAILED.
- Invalid response, amount/currency mismatch, txn-id mismatch, order-ref mismatch:
  **non-auto-retryable**.
- Setiap attempt menulis audit row dengan `retry_key` sama dan `correlation_id` unik.

---

## 5. BF-4 — Late PAID taxonomy

### 5.1 Pemisahan tiga hal

1. **Provider observation:** facts mengatakan `normalized_status = PAID`.
   Ini adalah VERIFIED observasi C1; bukan keputusan bisnis.
2. **Payment lifecycle decision:** policy menilai eligibility transaksi internal
   (pending/expired/cancelled/failed/paid/entitlement/history). PROPOSED.
3. **Business side effects:** audit, late note, lifecycle dispatch, entitlement.
   PROPOSED berbasis D1/D2 VERIFIED.

Definisi efek:

- `audit_effect`: selalu ada untuk setiap attempt.
- `late_exception_note`: pendekatan D1/D2 yang diizinkan; menambah marker
  `late_payment_exception` pada `transactions.notes`; **bukan** lifecycle dispatch.
- `lifecycle_dispatch`: pemanggilan `_apply_success_event` / handler状态-changing.
- `entitlement_creation`: pemanggilan `_grant_entitlement`.

### 5.2 Matriks tindakan

| Kondisi | Provider observation | Lifecycle decision | Audit | Late note | Lifecycle dispatch | Entitlement | Status |
|---|---|---|---|---|---|---|---|
| Internal pending, PAID valid | PAID | `TO_PAID` | before=pending after=paid | tidak | success handler satu kali | tepat 1 via D1/D2 | PROPOSED berbasis D1/D2 VERIFIED |
| Internal expired, PAID valid | PAID | `LATE_EXCEPTION_AUDIT_ONLY` | before=after=expired | ya, jika policy mengizinkan | **tidak** | **0** | PROPOSED |
| Internal cancelled, PAID valid | PAID | `LATE_EXCEPTION_AUDIT_ONLY` | before=after=cancelled | ya | **tidak** | **0** | PROPOSED |
| Internal failed, PAID valid | PAID | `LATE_EXCEPTION_AUDIT_ONLY` | before=after=failed | ya | **tidak** | **0** | PROPOSED |
| Internal closed umum, PAID valid | PAID | `LATE_EXCEPTION_AUDIT_ONLY` | before=after=closed | ya | **tidak** | **0** | PROPOSED |
| Internal paid, entitlement sudah ada | PAID | `NO_OP_ALREADY_PAID` | before=after=paid, reason no_downgrade | tidak | **tidak** | unchanged | PROPOSED |
| Provider identity mismatch | PAID/any | `REJECT_IDENTITY_MISMATCH` | outcome rejected | tidak | **tidak** | **0** | PROPOSED |
| Amount/currency/txn-id mismatch | PAID-shaped | `QUARANTINE_BUSINESS_MISMATCH` | outcome quarantined | tidak | **tidak** | **0** | PROPOSED |

Aturan keras: **PAID observation saja tidak pernah menghasilkan lifecycle dispatch
atau entitlement creation.** Semua effect harus lewat policy + revalidasi status.

Bukti D1/D2: closed-state handler hanya mencatat late exception, tidak mengubah
status atau memberi entitlement (`docs/d1-closure-report.md:16-18`,
`docs/d2-payment-terminal-state-report.md:35-39,46-48`,
`src/api/payment.py:602,615-area`).

---

## 6. BF-5 — Proposed revised work package structure

Tidak ada phase resmi baru. Semua nama berikut adalah **PROPOSED INTERNAL SEQUENCING**.

### RP-1 — Provider response revalidation

- **Scope:** expected provider identity, alias map, order ref, amount, currency,
  provider txn id, observed vs expected identity.
- **Dependencies:** C1 ProviderState; AP BF-1 disetujui.
- **Out-of-scope:** DB mutation, dispatch, entitlement, trigger.
- **Acceptance:** identity mismatch rejected; amount/currency/txn mismatch quarantined;
  identity unresolved audit-only.
- **Stop:** alias map belum disetujui; ada fallback ke observed identity.
- **Required approval:** BF-1.

### RP-2 — Transition policy

- **Scope:** `ReconciliationPolicyOutcome`, taxonomy BF-4, pure function, no DB write.
- **Dependencies:** RP-1; C0 ordering lock.
- **Out-of-scope:** provider network, DB write, entitlement, audit writer.
- **Acceptance:** PAID closed → `LATE_EXCEPTION_AUDIT_ONLY`, no dispatch/entitlement;
  PAID pending → `TO_PAID` hanya jika semua checks lolos.
- **Stop:** flag C1 masih dipakai sebagai otoritas; policy mempercayai PAID saja.
- **Required approval:** BF-4 dan penghapusan/rename flag C1.

### RP-3 — Audit writer

- **Scope:** `payment_events` row dengan `event_type='reconciliation.attempt'`,
  `validation_status='reconciliation'`, payload allowlist, `retry_key`,
  `correlation_id`, before/after status.
- **Dependencies:** RP-2; C0 audit decision.
- **Out-of-scope:** new table, new migration, overwrite audit, secret storage.
- **Acceptance:** audit per attempt; tidak mengunci accepted-dedup slot;
  tidak mengubah webhook D3.1.
- **Stop:** ada usulan `accepted` untuk reconciliation; init proof consumer lama gagal.
- **Required approval:** BF-3/BF-6 addendum audit; consumer compatibility test.

### RP-4 — Reconciliation orchestration

- **Scope:** retrieval → RP-1 → RP-2 → short DB txn → RP-3; no network in txn.
- **Dependencies:** RP-1, RP-2, RP-3.
- **Out-of-scope:** entitlement logic baru, lifecycle handler baru, scheduler.
- **Acceptance:** decision flow C0/C0 addendum; revalidasi status sebelum commit;
  rollback on conflict.
- **Stop:** network call di dalam transaksi; state berubah tanpa policy.
- **Required approval:** BF-5 structure.

### RP-5 — Trigger/adapter

- **Scope:** manual/admin trigger utama; opsional recovery trigger dengan sinyal eksplisit.
- **Dependencies:** RP-4; BF-2 diputuskan.
- **Out-of-scope:** scheduler/background worker; perubahan endpoint `/reconcile`
  existing tanpa approval.
- **Acceptance:** operator auth; trigger source tercatat; deny conditions BF-2 dipatuhi.
- **Stop:** scheduler diusulkan; sinyal recovery tidak jelas; endpoint existing diubah diam-diam.
- **Required approval:** BF-2.

### RP-6 — Concurrency protection

- **Scope:** claim per order, winner/loser audit, two simultaneous attempts, retry key.
- **Dependencies:** RP-3, RP-4.
- **Out-of-scope:** klaim multi-process/WAL/cross-host.
- **Acceptance:** scenario 16 single effect; loser conflict audit; ent=1.
- **Stop:** race dibuktikan sequential saja; partial state terlihat.
- **Required approval:** BF-3 retry key + concurrency semantics.

### RP-7 — Scenario test coverage

- **Scope:** 16 scenario tests, DB evidence, audit rows, retry/concurrency,
  D1/D2 regression, full suite x2.
- **Dependencies:** RP-1…RP-6.
- **Out-of-scope:** weakening/skipping tests; invented scenario 17.
- **Acceptance:** 16/16 green; C1 34; D3.1 36; payment API 14; lifecycle 19;
  268+ tests full suite; 0 failed/0 errors.
- **Stop:** assertion dilemahkan; angka tidak aktual.
- **Required approval:** BF-6 addendum + acceptance criteria.

###依赖关系

```text
C1 approved
  → RP-1 (identity)
  → RP-2 (policy)
  → RP-3 (audit)
  → RP-4 (orchestration)
  → RP-5 (trigger)
  → RP-6 (concurrency)
  → RP-7 (16-scenario + regression)
```

RP-1 dan RP-2 dapat dirancang bersama, tetapi tidak boleh dikodekan sebelum
BF-1/BF-4 disetujui. RP-5 tidak boleh mulai sebelum BF-2. RP-6 tidak boleh
mengklaim production concurrency.

---

## 7. Decision matrix

| Decision | Choice | Status | Approval needed |
|---|---|---|---|
| Expected identity source | accepted event provider_id → approved alias map → unresolved audit-only | PROPOSED | Ya (BF-1) |
| Wrong provider detection | observed ≠ expected → rejected; mismatch others → quarantined | PROPOSED | Ya (BF-1) |
| Trigger | manual primary; recovery optional with explicit signal; no scheduler | PROPOSED | Ya (BF-2) |
| Timeout | 10s proposed; 30s existing poll default not automatically adopted | PROPOSED + VERIFIED fact | Ya (BF-3) |
| Attempts/backoff | 3 attempts, 1/2/4s, 30s window | PROPOSED | Ya (BF-3) |
| Retry identity | stable retry_key per logical run; unique correlation per attempt | PROPOSED | Ya (BF-3) |
| Late PAID | `LATE_EXCEPTION_AUDIT_ONLY`, no dispatch/entitlement | PROPOSED based on VERIFIED D1/D2 | Ya (BF-4) |
| WP-3 | split into RP-1…RP-7 | PROPOSED | Ya (BF-5) |
| Verdict | decomposition addendum changes plan status to READY WITH CONDITIONS | PROPOSED | Ya (BF-6) |

---

## 8. Unresolved assumptions

| Assumption | Status | Why unresolved |
|---|---|---|
| Alias map values for `cash`, `qris_manual`, `ewallet` | NOT VERIFIED / REQUIRES IDUN APPROVAL | Config has methods but no provider mapping |
| Accepted `payment_events.provider_id` can be primary anchor | PROPOSED | Field VERIFIED, but policy use needs approval |
| Recovery signal “missing webhook” exists | NOT VERIFIED | No verified signal source in source |
| 10s timeout / 3 attempts / 1-2-4s backoff / 30s window | PROPOSED + REQUIRES IDUN APPROVAL | No config keys exist |
| Consumer tolerance for `validation_status='reconciliation'` | NOT VERIFIED | C0 approved, writer and consumer proof not yet implemented |
| Multi-process/WAL/cross-host concurrency | NOT VERIFIED | Only single-process evidence exists |
| Real provider `get_order()` status implementation | NOT VERIFIED | Only SimulationProvider returns None; live providers do not implement status retrieval |
| Existing `/reconcile` endpoint semantics may be changed | REQUIRES IDUN APPROVAL | Currently PAID-only recovery; changing it risks D1/D2 regression |

---

## 9. Approval requests for Idun

| ID | Approval requested | Consequence if approved | Consequence if not approved |
|---|---|---|---|
| AR-1 | Expected provider identity source and alias map | RP-1 can implement identity validation | WP-1/RP-1 blocked; no reconciliation transition |
| AR-2 | Trigger: manual primary, recovery optional, scheduler out-of-scope | RP-5 can define interface and audit trigger source | Trigger remains ambiguous; RP-5 blocked |
| AR-3 | Retry numbers and retry key | RP-3/RP-6 can implement bounded retry | Scenario 6/7/15/16 cannot be implemented deterministically |
| AR-4 | Late PAID taxonomy and removal/rename of C1 flags | RP-2 can make PAID non-authoritative | Entitlement risk remains; implementation unsafe |
| AR-5 | RP-1…RP-7 split as proposed sequencing | WP-3 replaced by testable packages | WP-3 remains too broad and blocking |
| AR-6 | Addendum/superseding revision model | Plan status can move to READY WITH CONDITIONS without silent edits | Historical documents remain inconsistent |
| AR-7 | Explicit decision not to start D3.2 implementation yet | Work stays design-only | Risk of accidental WP implementation |

---

## 10. Safety invariants

1. ProviderState PAID is a fact, never an authorization.
2. Expected provider identity must be resolvable before any transition.
3. observed ≠ expected → rejected, no state change.
4. amount/currency/txn-id mismatch → quarantined, no state change.
5. PAID on closed transaction → `LATE_EXCEPTION_AUDIT_ONLY`, no entitlement.
6. Late note is allowed D1/D2 audit note, not lifecycle dispatch.
7. Entitlement only via `_grant_entitlement`, once, with immutable package snapshot.
8. D3.1 accepted-dedup slot unchanged; reconciliation audit uses sentinel `reconciliation`.
9. No provider network call inside an open DB transaction.
10. Every attempt audited; no audit overwrite/delete.
11. Retry bounded; manual recovery starts a new logical run.
12. Multi-process/WAL/cross-host safety is never claimed without evidence.
13. No source/test/migration/config/database modified during this design task.

---

## 11. Final recommendation

**READY WITH CONDITIONS** — sebagai rancangan addendum untuk menutup BF-1…BF-6.

Tidak ada implementasi yang boleh dimulai. Semua AR-1…AR-7 harus diputuskan Idun,
dan addendum/revision harus ditulis sebelum decomposition atau laporan audit
historis dianggap diperbarui.

Dokumen ini hanya file baru. Tidak ada source, test, migration, schema,
konfigurasi, database, endpoint, provider, server, atau deploy yang diubah.

**STOP dan tunggu keputusan Idun.**
