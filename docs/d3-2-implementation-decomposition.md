# D3.2 — Implementation Decomposition & Authorization Redesign

Repository: `D:\PERCODINGAN AI\Xinoobie-Photobooth`
Mode: **READ-ONLY planning. Tidak ada source/test/migration/config/database change.**
Dokumen ini adalah **addendum korektif** atas `docs/d3-2-readiness-audit.md`;
dokumen historis tidak dihapus atau ditimpa.

## Rekomendasi akhir: **READY FOR IMPLEMENTATION PLAN APPROVAL**

Rekomendasi ini **hanya** menyetujui rencana dan decomposition di bawah.
Bukan izin untuk menulis kode, menjalankan work package, memulai D3.3–D3.5,
integrasi provider, deploy, atau produksi.

---

## 0. Ringkasan eksekutif

1. **C2 bukan phase resmi.** Tidak ada “C2” dalam otorisasi D3 asli maupun
   otorisasi D3.2 asli. Label C2 muncul hanya dari breakdown internal kita di
   `docs/d3-2-readiness-audit.md` (“Phase C2 — Validasi respons provider”).
2. Otoritas ruang lingkup adalah **D3.2 — Provider-State Reconciliation**
   dengan 16 skenario wajib, business rules, technical requirements, dan PART C
   database/test requirements dari dokumen otorisasi asli.
3. C1 sudah menyelesaikan sebagian besar “validasi respons provider” versi
   internal, sehingga makna C2 saat ini ambigu. Karena itu sisa pekerjaan
   dibagi menjadi **proposed work packages WP-1…WP-5**, bukan C2/C3/C4 resmi.
4. Temuan kritis C2 readiness tetap berlaku: `dispatch_permitted` dan
   `entitlement_permitted` di C1 hanya deskriptif, dan C1 menetapkan
   `entitlement_permitted=True` untuk `PAID` tanpa memeriksa status internal.
5. PAID dari provider **sendiri** tidak boleh pernah memberi entitlement atau
   dispatch. Harus ada layer policy terpisah yang memakai konteks internal.
6. Rencana ini mengusulkan penghapusan/penggantian flag tersebut, policy
   evaluator baru, retrieval dengan timeout aktif, audit writer memakai
   `payment_events`, serta pengujian 16 skenario dan dua full-suite run.

---

## 1. Sumber dokumen (verifiable references)

| ID | Sumber | Bagian / baris | Kegunaan |
|---|---|---|---|
| S1 | `C:/Users/Lenovo/AppData/Local/hermes/composer-pastes/pasted_content_2026-11-22_08-06-50-218_ce021e.txt` | 41–80, 93–105, 133–152, 154–177, 194–208 | Otorisasi D3 asli: scope D3.1–D3.5, sequence checkpoint, tests, acceptance criteria |
| S2 | `C:/Users/Lenovo/AppData/Local/hermes/composer-pastes/pasted_content_2026-11-22_20-02-31-380_01cb24.txt` | 15–38, 40–91, 93–109, 111–126, 128–148 | Otorisasi D3.2 asli: PART A precheck, PART B 16 skenario + rules, PART C tests, PART D control, deliverables |
| S3 | `C:/Users/Lenovo/AppData/Local/hermes/composer-pastes/pasted_content_2026-11-23_07-02-35-241_2dee71.txt` | C0 only; Decision 1–3 | C0 authorization dan decision lock |
| S4 | `C:/Users/Lenovo/AppData/Local/hermes/composer-pastes/pasted_content_2026-11-23_07-24-35-774_2e846c.txt` | C1 only; implementation scope + stop conditions | C1 authorization |
| S5 | `docs/d3-2-readiness-audit.md` | Phase C0–C5 | Sumber internal label C2; **bukan otorisasi Idun** |
| S6 | `docs/d3-2-c0-architecture-contract.md` | §1.2–1.7, §2, §3 | Kontrak ProviderState, urutan, audit sentinel |
| S7 | `docs/d3-2-c0-scenario-matrix.md` | 16 baris matriks | Daftar 16 skenario asli dan ekspektasi C0 |
| S8 | `docs/d3-2-c1-provider-state-report.md` | §1–7 | Implementasi dan bukti C1 aktual |
| S9 | `docs/d3-2-c2-readiness-audit.md` | §1, §2.2, §3.9, §10 | Temuan NOT READY dan flag mismatch |
| S10 | `src/payment_engine/provider_state.py` | seluruh file | Implementasi C1 aktual |
| S11 | `tests/test_d32_provider_state.py` | seluruh file | 34 test ProviderState aktual |

Baseline saat planning: **9 tracked modified, 127 untracked**. Tidak ada git
write, deploy, provider nyata, produksi, atau Ubuntu Server.

---

## 2. Part A — Original scope and exact acceptance criteria

### 2.1 Definisi asli D3.2

Otorisasi D3 asli mendefinisikan D3.2 sebagai:

> “Implement a controlled mechanism to query authoritative provider status.”
> Aturan: jangan percaya frontend status; provider timeout tidak boleh otomatis
> FAILED/PAID; unknown status tidak boleh mengubah internal state; verifikasi
> transaction identity, amount, currency, provider transaction ID; late PAID
> setelah EXPIRED/CANCELLED/FAILED mengikuti closed-payment policy; tidak ada
> automatic entitlement untuk transisi late-payment yang belum disetujui; dan
> tidak ada network call di dalam open database transaction. [S1]

Otorisasi D3.2 asli memperinci:

- Ambil status transaksi langsung dari provider melalui **adapter yang sudah
  ada**; jangan integrasi provider baru; SimulationProvider hanya untuk
  skenario yang kontraknya sesuai. [S2]
- 16 skenario wajib dan business rules/technical requirements yang mengikat. [S2]
- PART C: uji fresh DB, existing DB, migration berulang, database exception,
  reconciliation duplicate, reconciliation concurrency, D1/D2 gold, full regression. [S2]
- PART D: catat git status/diff/untracked, pertahankan pekerjaan sebelumnya,
  tampilkan perubahan, tes aktual, bukti DB, residual risk; dilarang git
  reset/clean/checkout/stash/commit otomatis. [S2]
- Deliverable asli: `docs/d3-2-provider-reconciliation-report.md`,
  `docs/d3-2-test-evidence-report.md`,
  `docs/d3-2-residual-risk-report.md`. [S2]

### 2.2 PART A precheck gate

Dokumen D3.2 asli mensyaratkan precheck D3.1:

```text
signature → idempotency → business validation → record → dispatch
```

Precheck historis menemukan idempotency poisoning dan STOP terjadi; perbaikan
D3.1 kemudian disetujui terpisah, mengubah urutan menjadi:

```text
signature → business validation → accepted-only dedup → record → commit → dispatch
```

Urutan revisi ini sudah dikunci C0 dan diimplementasikan D3.1 corrective
repair. [S6][S8] Dokumen lama tetap dipertahankan; koreksi ini adalah addendum.

### 2.3 Acceptance criteria asli yang harus dipenuhi

Dari acceptance criteria D3 asli [S1] dan persyaratan D3.2 [S2]:

| AC | Kriteria asli | Status saat ini |
|---|---|---|
| AC-1 | Webhook validation covers business transaction identity and amount/currency | D3.1 repaired, green |
| AC-2 | Provider status reconciliation is authoritative and safe | **Belum lengkap** — C1 baru normalisasi/validasi murni |
| AC-3 | Recovery is idempotent | **Belum di-D3.2** — perlu WP-4 |
| AC-4 | Late-payment policy remains enforced | **Berisiko** — flag C1 salah untuk scenario 14 |
| AC-5 | No double entitlement occurs | D3.1 green; D3.2 perlu dibuktikan |
| AC-6 | Database exceptions do not leave partial business state | Perlu WP-3/WP-4 |
| AC-7 | Reconciliation runs are auditable | C0 sentinel disetujui; writer belum ada |
| AC-8 | Fresh/existing migration tests pass if migration introduced | Tidak ada migrasi baru; pastikan tetap |
| AC-9 | D1/D2 regression tests pass | Hijau pada C1: 19 lifecycle + 14 payment API |
| AC-10 | Full test suite passes | C1: 268 passed dua run |
| AC-11 | All residual risks documented | C1 report ada; D3.2 final report belum |
| AC-12 | 16 mandatory D3.2 scenarios covered | Belum; lihat §4 |
| AC-13 | No real provider integration/credentials/deployment/production/Ubuntu | Dipertahankan |
| AC-14 | Deliverables D3.2 asli dibuat | Belum (3 dokumen final D3.2) |

---

## 3. Mengapa C2 bukan phase resmi

- Kata “C2” tidak ditemukan dalam otorisasi D3 asli [S1] atau otorisasi D3.2
  asli [S2].
- Otorisasi C0 dan C1 justru menyatakan “Do not start C1–C5” / “Do not begin
  C2–C5” dan hanya membuka satu checkpoint pada satu waktu. [S3][S4]
- Label “C2” pertama kali muncul sebagai **Phase C2 — Validasi respons
  provider** di `docs/d3-2-readiness-audit.md`, dokumen internal kita sendiri. [S5]
- C1 sudah mengimplementasikan normalisasi, status mapping, validasi, exception
  classification, dan test double — yaitu sebagian besar isi “Phase C2”
  versi internal tersebut. [S8][S10][S11]

Kesimpulan: menyebut sisa pekerjaan sebagai “C2 implementation” akan
mengarang otorisasi. Dokumen ini memakai **WP-1…WP-5** sebagai proposed
sequencing only.

---

## 4. Part B — Authorization redesign

### 4.1 Pemisahan tiga layer

| Layer | Tanggung jawab | Tidak boleh melakukan |
|---|---|---|
| 1. ProviderState facts | Normalisasi observasi adapter: status, identity, amount, currency, timestamp, correlation, error class, sanitized input | Memberi izin PAID, dispatch, entitlement, atau mutasi DB |
| 2. Payment transition policy | Menggabungkan facts + konteks internal: status txn, history entitlement, event history, lifecycle conditions, duplicate/concurrency claim | Menulis DB, memanggil provider, atau mengubah state |
| 3. Business authorization/effect | Memeriksa policy decision, merevalidasi txn di transaksi DB pendek, lalu menjalankan handler D1/D2 dan audit writer | Mengambil keputusan hanya dari ProviderState/PAID |

### 4.2 Evaluasi flag C1

| Opsi | Penilaian | Keputusan |
|---|---|---|
| Biarkan `dispatch_permitted` / `entitlement_permitted` | Berbahaya: konsumen akan mengira ini authorization control; C1 sudah men-set entitlement True untuk PAID tanpa status internal | **Ditolak** |
| Rename menjadi `descriptive_*_candidate` | Lebih aman, tetapi tetap menyimpan metadata yang menyesatkan | Boleh hanya sebagai sementara; bukan akhir |
| Replace dengan explicit policy outcome yang butuh internal context | Sesuai lock C0, aman untuk late PAID, repeated, concurrent | **Dipilih** |

Keputusan desain:

- Hapus `dispatch_permitted` dan `entitlement_permitted` dari
  `ProviderValidationOutcome` pada WP-1.
- Jika kompatibilitas sementara diperlukan, tandai sebagai deprecated,
  non-authoritative `descriptive_*_candidate`; jangan pernah dibaca oleh
  effect layer.
- Tambahkan `ReconciliationPolicyOutcome` baru yang hanya dapat dihasilkan
  dengan `txn_snapshot`, entitlement state, event history, dan concurrency
  claim.

### 4.3 Input minimal policy

Policy wajib mengevaluasi:

1. Current internal transaction state (`pending`, `paid`, `expired`,
   `cancelled`, `failed`, closed/refunded).
2. Provider status ternormalisasi.
3. Order reference vs `transactions.method_reference`.
4. Provider transaction identity vs stored `provider_transaction_id`.
5. Amount dan currency.
6. Existing payment state dan `payment_events` history.
7. Closed/expired/cancelled lifecycle conditions.
8. Existing entitlement state untuk session.
9. Duplicate atau concurrent reconciliation attempt.
10. Provider identity expected (sumber harus disetujui Idun — lihat AP-3).
11. Retryability dan timeout classification.

### 4.4 Perilaku late PAID (scenario 14)

| Internal state | Provider PAID valid | Policy decision | Status | Dispatch | Entitlement | Audit |
|---|---|---|---|---|---|---|
| `pending` | Ya | `TO_PAID` | `paid` | success handler D1/D2 sekali | tepat 1 via `_grant_entitlement` | before=pending after=paid |
| `paid` | Ya | `NO_OP_ALREADY_PAID` | tetap `paid` | tidak ada | tidak berubah | no_downgrade |
| `expired` | Ya | `LATE_EXCEPTION_AUDIT_ONLY` | tetap `expired` | tanpa lifecycle dispatch; boleh `late_payment_exception` note | **0 / tidak berubah** | before=after=expired, reason late_payment_closed_policy |
| `cancelled` | Ya | `LATE_EXCEPTION_AUDIT_ONLY` | tetap `cancelled` | sama | 0 | sama |
| `failed` | Ya | `LATE_EXCEPTION_AUDIT_ONLY` | tetap `failed` | sama | 0 | sama |

Aturan keras: **PAID provider response saja tidak pernah cukup** untuk
entitlement atau dispatch.

### 4.5 Decision flow yang diusulkan

```text
facts    = normalize_provider_state(adapter.get_order(order_ref))
check    = validate_provider_state(facts, txn_snapshot)   # no DB write
if check.status != accepted:
    audit(check, no_effect=True); stop

policy   = evaluate_reconciliation_policy(
               facts, check, txn_snapshot, entitlement_state,
               event_history, concurrency_claim)
if policy.decision == AUDIT_ONLY or NO_OP:
    audit(policy, no_effect=True); stop

begin short DB transaction
    txn_fresh = re-read transaction FOR UPDATE style / guarded revalidate
    policy2   = re-evaluate(policy inputs with txn_fresh)
    if policy2.decision changed: rollback; audit conflict; stop
    execute narrow effect (status transition and/or late note)
    if decision == TO_PAID: call _grant_entitlement only here
    append audit row with sentinel 'reconciliation'
commit
```

Tidak ada network call antara `begin` dan `commit`.

---

## 5. Part C — Exact 16-scenario implementation mapping

Singkatan: PO = provider observation; IC = internal checks; Audit = row
`payment_events` dengan `event_type='reconciliation.attempt'` dan
`validation_status='reconciliation'`; Dispatch = lifecycle effect; Ent =
entitlement effect.

| # | Required PO | Required IC | Allowed transition | Audit behavior | Retry | Dispatch | Ent | Concurrency | Required test |
|---|---|---|---|---|---|---|---|---|---|
| 1 | PENDING, order/amount/currency/txn id valid | txn exists, status pending, identity valid | none; pending stays | accepted, before=after=pending, normalized=PENDING | Ya, backoff | none | none | repeated no-op | `test_s01_pending_pending_no_transition` |
| 2 | PAID, all fields valid | re-read pending, entitlement absent, snapshot available | pending → paid | accepted, before=pending after=paid | Tidak setelah sukses | success handler once | exactly 1 via D1/D2 | one winner only | `test_s02_pending_paid_transition` |
| 3 | EXPIRED valid | status pending | pending → expired | accepted, before=pending after=expired | Tidak | expired handler once | none | one transition | `test_s03_pending_expired_transition` |
| 4 | CANCELLED valid | status pending | pending → cancelled | accepted, before=pending after=cancelled | Tidak | cancel handler once | none | one transition | `test_s04_pending_cancelled_transition` |
| 5 | FAILED valid | status pending | pending → failed | accepted, before=pending after=failed | Tidak | failed handler once | none | one transition | `test_s05_pending_failed_transition` |
| 6 | TIMEOUT from controlled adapter | txn exists; status read but unchanged | none | rejected, normalized=TIMEOUT, retryable=true | Ya, exponential backoff | none | none | no mutation under race | `test_s06_timeout_no_failed_no_paid` |
| 7 | PROVIDER_UNAVAILABLE / connection error | txn exists; no provider fields trusted | none | rejected, normalized=PROVIDER_UNAVAILABLE | Ya, backoff | none | none | no mutation | `test_s07_unavailable_no_mutation` |
| 8 | UNKNOWN status, fields complete | status internal unchanged | none | rejected, normalized=UNKNOWN, reason unknown_status | Ya, delay/manual | none | none | no mutation | `test_s08_unknown_no_mutation` |
| 9 | PAID-shaped response with amount mismatch | amount compare with txn | none | quarantined, reason amount_mismatch | Tidak otomatis | none | none | no mutation | `test_s09_amount_mismatch_quarantine` |
| 10 | PAID-shaped response with currency mismatch | currency compare | none | quarantined, reason currency_mismatch | Tidak otomatis | none | none | no mutation | `test_s10_currency_mismatch_quarantine` |
| 11 | PAID-shaped response with different provider txn id | stored txn id compare | none | quarantined, reason provider_transaction_id_mismatch | Tidak otomatis | none | none | no mutation | `test_s11_txn_id_mismatch_quarantine` |
| 12 | PAID-shaped response with different order_ref | order_ref vs method_reference | none | rejected, reason order_reference_mismatch | Tidak otomatis | none | none | no mutation | `test_s12_order_ref_mismatch_rejected` |
| 13 | PENDING while internal PAID | txn status paid, entitlement exists | none; no downgrade | accepted, before=after=paid, reason no_downgrade | Monitoring only | none state-changing | unchanged | no duplicate effect | `test_s13_paid_provider_pending_no_downgrade` |
| 14 | PAID valid while internal EXPIRED/CANCELLED/FAILED | closed status, entitlement absent | none; late note only | accepted, before=after=closed, reason late_payment_closed_policy | Tidak | no lifecycle dispatch; note only | **0 / unchanged** | all attempts audit-only | `test_s14_late_paid_closed_no_entitlement` |
| 15 | PENDING repeated, then PAID once, then duplicate PAID | re-read status and entitlement each attempt | only first valid PAID transitions | one audit per attempt, unique correlation_id | Ya, idempotent | once | exactly 1 | sequential repetition no double effect | `test_s15_repeated_reconciliation_idempotent` |
| 16 | Two simultaneous valid PAID observations | both re-read same pending, concurrency claim | one winner → paid; loser conflict | two audit rows, winner + conflict/race_resolved | Ya, no business effect after conflict | once | exactly 1 | simultaneous separate sessions; multi-process limitation documented | `test_s16_concurrent_reconciliation_single_effect` |

Catatan: skenario 6–12 dan 15–16 tidak menyebut initial state di dokumen asli;
baseline uji PENDING adalah keputusan matriks C0, bukan skenario baru. [S7]

---

## 6. Part D — Proposed implementation sequence

Ini adalah **proposed work packages**, bukan official authorization phases.

### WP-1 — Authorization model correction

- **Purpose:** memperbaiki temuan kritis flag; memisahkan facts, policy, dan
  effect; menambahkan validasi provider identity expected.
- **Files likely affected:** `src/payment_engine/provider_state.py`,
  new `src/payment_engine/reconciliation_policy.py`,
  `tests/test_d32_provider_state.py`, new
  `tests/test_d32_reconciliation_policy.py`.
- **Dependencies:** C1 approved; C0 decision lock; tidak memerlukan provider nyata.
- **Required tests:** PAID pending → allowed; PAID closed → no entitlement;
  error statuses → audit-only; provider identity mismatch → rejected;
  repeated/concurrent policy input; flag lama tidak dipakai effect layer.
- **Safety invariants:** ProviderState facts never authorize; PAID alone never
  grants entitlement; policy is pure; no DB write in policy.
- **Acceptance:** scenario 14 returns `LATE_EXCEPTION_AUDIT_ONLY`; 34 C1 tests
  tetap lulus setelah flag deprecation/removal; policy tests green.
- **Stop conditions:** Idun belum menyetujui penghapusan/rename flag; provider
  identity source belum diputuskan; ada test yang melemah/dihapus.

### WP-2 — Controlled retrieval and adapter compatibility

- **Purpose:** timeout aktif, klasifikasi network exception, menjaga
  `get_order()` compatibility dan sanitized input.
- **Files likely affected:** `src/payment_engine/provider_state.py`; hindari
  mengubah `providers.py` kecuali diperlukan; tests retrieval.
- **Dependencies:** WP-1.
- **Required tests:** sembilan outcome deterministik; built-in dan typed
  exception; `get_order` dipanggil sekali; tidak ada DB session; tidak ada
  secret/token/qr_code di `validation_input`.
- **Safety invariants:** timeout/unavailable/unknown/invalid tidak pernah
  menjadi PAID/FAILED; tidak ada integrasi provider baru; network retrieval
  terpisah dari mutation.
- **Acceptance:** semua test retrieval lulus; C1 34 tetap hijau; tidak ada
  perubahan D3.1 webhook order.
- **Stop conditions:** diperlukan kredensial atau provider nyata; timeout value
  belum disetujui; adapter existing berubah secara incompatible.

### WP-3 — Reconciliation service, short transaction, audit writer

- **Purpose:** menjalankan allowed policy decisions dengan revalidasi internal
  state, transaksi DB pendek, dan audit row C0.
- **Files likely affected:** new `src/api/payment_reconciliation.py` atau
  service module; `src/api/payment.py` hanya jika trigger memakai endpoint
  existing; new `tests/test_d32_reconciliation.py`.
- **Dependencies:** WP-1, WP-2; C0 audit sentinel; D1/D2 handler existing.
- **Required tests:** scenarios 1–14; DB before/after evidence; sentinel
  `reconciliation`; no `accepted` audit row untuk reconciliation; D3.1 dedup
  tidak berubah; no network call saat transaksi open.
- **Safety invariants:** PAID hanya lewat `_grant_entitlement`; closed payment
  tidak reopen; package snapshot immutable; audit append-only; commit hanya
  setelah revalidasi policy.
- **Acceptance:** semua transisi sesuai policy; late PAID ent=0; audit row
  lengkap dan tanpa secret; D1/D2 lifecycle unchanged.
- **Stop conditions:** ada usulan tabel baru/migrasi; audit ditulis sebagai
  `accepted`; invalid delivery mengubah state; entitlement diberikan di luar
  D1/D2 path.

### WP-4 — Idempotency, concurrency, DB failure

- **Purpose:** menyelesaikan skenario 15, 16, dan database exception requirements.
- **Files likely affected:** service WP-3, tests D3.2 concurrency/failure.
- **Dependencies:** WP-3.
- **Required tests:** repeated reconciliation; dua request simultan; DB failure
  before commit; DB failure during entitlement creation; winner/loser audit;
  single entitlement; rollback partial state.
- **Safety invariants:** satu business effect; satu entitlement; loser tidak
  dispatch; multi-process claim tidak dibuat tanpa bukti.
- **Acceptance:** skenario 15/16 green; rollback terbukti; full regression
  tetap hijau.
- **Stop conditions:** race hanya dibuktikan sequential; partial state
  terlihat; double entitlement terjadi.

### WP-5 — Final regression, residual risk, D3.2 deliverables

- **Purpose:** menuntaskan tiga deliverable asli D3.2 dan final gate.
- **Files likely affected:** `docs/d3-2-provider-reconciliation-report.md`,
  `docs/d3-2-test-evidence-report.md`,
  `docs/d3-2-residual-risk-report.md`.
- **Dependencies:** WP-1…WP-4.
- **Required tests:** C1 34, D3.1 36, payment API 14, lifecycle 19, concurrency
  7, full suite dua run proses baru identik; 0 failed/0 errors.
- **Safety invariants:** actual numbers only; tidak ada klaim multi-process;
  historical evidence preserved.
- **Acceptance:** semua AC-1…AC-14 terpenuhi; residual risk didokumentasikan;
  STOP untuk Idun.
- **Stop conditions:** angka tidak aktual; ada regression; deliverable belum
  lengkap.

---

## 7. Remaining risks

1. **Flag misuse (critical until WP-1):** `entitlement_permitted=True` C1 untuk
   PAID tanpa status guard masih berbahaya sebelum diperbaiki. [S9][S10]
2. **Provider identity expected source unresolved:** apakah dari
   `transactions.payment_method`, provider registry, atau field lain?
3. **Active timeout policy unresolved:** C1 hanya classify TIMEOUT, belum enforce.
4. **Real adapter `get_order()` belum diimplementasikan** untuk provider selain
   Simulation; D3.2 hanya boleh memakai test double/existing adapter.
5. **Audit sentinel consumer compatibility:** `validation_status='reconciliation'`
   disetujui C0, tetapi writer belum ada dan konsumen lama perlu diuji.
6. **Concurrency limitation:** single-process SQLite/ASGI tidak membuktikan
   multi-process/WAL/cross-host.
7. **D3.3–D3.5 tidak dimulai**, tetapi D3.2 menyentuh atomicity/audit boundary;
   jangan diam-diam mengerjakan phase tersebut.
8. **Trigger mechanism unresolved:** apakah memakai endpoint `/reconcile` yang
   sudah ada atau internal service baru — perlu keputusan Idun.

---

## 8. Explicit approval points required from Idun

| AP | Keputusan yang diminta |
|---|---|
| AP-1 | Setujui dokumen ini sebagai **planning addendum**, bukan otorisasi implementasi |
| AP-2 | Setujui penghapusan/rename `dispatch_permitted`/`entitlement_permitted` dan pengenalan `ReconciliationPolicyOutcome` |
| AP-3 | Tentukan sumber expected provider identity |
| AP-4 | Konfirmasi audit writer memakai `payment_events` + sentinel `reconciliation`, tanpa tabel/migrasi baru |
| AP-5 | Tentukan trigger: endpoint existing atau internal service |
| AP-6 | Setujui timeout/backoff policy untuk retrieval |
| AP-7 | Setujui WP-1…WP-5 sebagai proposed sequencing, dan nyatakan bukan C2 official phase |
| AP-8 | Setujui ruang lingkup WP-1 atau paket pertama saja jika Idun ingin checkpoint ketat |

---

## 9. Final recommendation

**READY FOR IMPLEMENTATION PLAN APPROVAL.**

Rencana di atas lengkap, berbasis otorisasi asli, dan tidak mengarang C2 sebagai
phase resmi. Namun **tidak ada implementasi yang boleh dimulai** sebelum Idun
menyetujui AP-1…AP-8, khususnya AP-2 karena menyangkut entitlement safety.

Dokumen ini tidak mengubah source, test, migration, database, config, endpoint,
provider integration, atau deploy. **STOP dan tunggu persetujuan Idun.**
