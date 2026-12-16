# D3.2 — Scope Discovery & Readiness Audit

Repository: `D:\PERCODINGAN AI\Xinoobie-Photobooth`
Mode: **READ-ONLY discovery and planning. Tidak ada implementasi D3.2.**
Tanggal: 2026-11-23 (SE Asia Standard Time).

---

## Rekomendasi: **READY WITH CONDITIONS**

D3.2 baru boleh dimulai setelah kondisi pada §6 dipenuhi dan Idun memberikan
persetujuan eksplisit. Definisi D3.2 sudah jelas dan D3.1 sudah hijau, tetapi
belum ada adapter yang benar-benar mengembalikan status provider yang
otentitatif, dan urutan precheck yang tertulis di dokumen otorisasi berbeda
dengan urutan yang sekarang diimplementasikan.

---

## 1. Phase A — Definisi asli D3.2 dan sumber dokumen

### 1.1 Dokumen otoritatif

| Sumber | Isi yang relevan |
|---|---|
| `C:/Users/Lenovo/AppData/Local/hermes/composer-pastes/pasted_content_2026-11-22_08-06-50-218_ce021e.txt` | Master plan “D3 PHASE 1 — CONTROLLED PAYMENT RECONCILIATION”. Mendefinisikan D3.1–D3.5, urutan checkpoint, required tests, hard restrictions, dan acceptance criteria D3. Bagian D3.2 (baris 68–80): *controlled mechanism to query authoritative provider status*; tidak mempercayai frontend; timeout/unknown status tidak mengubah state; validasi identity/amount/currency/provider txn id; late PAID mengikuti closed-payment policy; tanpa entitlement otomatis; **tanpa network call di dalam transaksi DB terbuka**. |
| `C:/Users/Lenovo/AppData/Local/hermes/composer-pastes/pasted_content_2026-11-22_20-02-31-380_01cb24.txt` | Dokumen otorisasi “D3.2 PROVIDER-STATE RECONCILIATION”, APPROVED D3.2 ONLY. PART A = safety precheck D3.1. PART B = 16 skenario wajib dan business/technical requirements. PART C = migration + pengujian. PART D = implementation control. Deliverable: `docs/d3-2-provider-reconciliation-report.md`, `docs/d3-2-test-evidence-report.md`, `docs/d3-2-residual-risk-report.md`. |
| `docs/d3-phase0-audit.md` | Audit 12 skenario S1–S12; akar kebutuhan D3.2 (S1, S5, S7, S9, S10: sync status provider; S2/S3/S11: perbaikan idempoten; S4: polling; S6: duplikat; S8: amount/currency; S12: atomicitas). |
| `docs/d3-checkpoint1-01-baseline.md` | “Awaiting review before Checkpoint 2 (D3.2 provider-state reconciliation)” — menegaskan D3.2 = checkpoint berikutnya setelah D3.1. |
| `docs/d3-1-safety-precheck-failure.md` | Hasil PART A: celah idempotency poisoning ditemukan; D3.2 ditahan; perbaikan D3.1 memerlukan persetujuan terpisah. |
| `docs/d3-1-corrective-repair-report.md` | Status D3.1 terkini setelah perbaikan: 29 focused, 19 lifecycle, 14 payment API, 7 konkurensi, dua full-suite 234 passed/0 failed. |
| `docs/d3-residual-risk-report.md` | Risiko penyedia sandbox, trigger reconciliation, key idempotency, audit, secret handling; D12 tetap di luar cakupan. |

`docs/ROADMAP.md` tidak mendefinisikan D3.2; roadmap itu mencakup Phase 1–7
produk, bukan checkpoint D3. Oleh karena itu definisi D3.2 diambil dari
dokumen otorisasi/master plan D3 di atas, bukan dari roadmap umum.

### 1.2 Apa yang dimaksud D3.2

D3.2 adalah **provider-state reconciliation**: mekanisme terkontrol untuk
mengambil status transaksi dari provider melalui adapter yang sudah ada,
memvalidasi respons provider, lalu — hanya jika aman — menyelaraskan state
internal dengan kebijakan D1/D2 yang sudah disetujui. Bukan integrasi provider
baru, bukan QRIS sandbox/Midtrans/Xendit, bukan D3.3–D3.5, D12, atau deploy.

### 1.3 16 skenario wajib (verbatim dari dokumen otorisasi)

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

### 1.4 Aturan bisnis dan teknis yang mengikat

- Status provider adalah sumber kebenaran untuk verifikasi, **bukan frontend**.
- Internal state tidak berubah dari respons provider yang belum tervalidasi.
- Validasi provider identity, order reference, provider transaction ID, amount,
  currency, dan status.
- Timeout provider tidak otomatis FAILED/PAID; unknown status tidak mengubah state.
- PAID hanya boleh menghasilkan entitlement lewat jalur D1/D2 yang ada.
- Closed payment tidak dihidupkan oleh late PAID; re-run tidak boleh double entitlement.
- Jangan menghapus payment event/histori.
- Pisahkan status retrieval dari database mutation; timeout terkontrol; tangani
  network exception dan invalid response; revalidasi state internal sebelum commit;
  transaksi DB singkat; idempotency + race protection; audit tanpa credential/secret.
- HTTP 200 dari provider **tidak** berarti pembayaran valid.

### 1.5 Pekerjaan D3.2 yang sudah ada

Tidak ada implementasi D3.2 di source. Yang ada hanya:

- `tests/__pycache__/test_d32_precheck.cpython-311-pytest-8.3.3.pyc` — bytecode
  dari scratch test PART A yang sumbernya sudah tidak ada di tree.
- `src/api/payment.py::payment_reconcile` — endpoint recovery D1/D2 lama
  (baris 822–843). Hanya menangani “PAID tanpa entitlement”; **bukan** D3.2:
  tidak mengambil status provider, tidak memvalidasi respons provider, dan
  tidak menangani 16 skenario.
- `PaymentProvider.get_order()` dan `PaymentClient.poll_order()`/engine `poll()`
  tersedia sebagai kerangka, tetapi `SimulationProvider.get_order()` mengembalikan
  `None` dan tidak ada override `get_order` pada provider lain.

Tidak ditemukan file `docs/d3-2-provider-reconciliation-report.md`,
`docs/d3-2-test-evidence-report.md`, atau `docs/d3-2-residual-risk-report.md`.

---

## 2. Phase B — Readiness review

### 2.1 Status repository saat audit

- `git diff --name-only`: **9 tracked modified** (config, api/main, database,
  models, schema, payment_engine init, printer_manager, conftest, test_api).
- `git ls-files --others --exclude-standard`: **120 untracked** (bertambah dari
  118 karena `tests/test_d31_concurrency.py` dan
  `docs/d3-1-corrective-repair-report.md` dari perbaikan sebelumnya).
- D3.1 terakhir: 234 passed / 0 failed pada dua full-suite berturut-turut;
  bukan hasil yang dijalankan ulang dalam audit ini (audit read-only).

### 2.2 Ketergantungan pada D3.1

D3.2 bergantung langsung pada:

1. `validate_webhook_event` (`src/api/payment_validation.py`) untuk validasi
   order ref, provider txn id, amount, currency, identity, status, event type.
2. Dedup accepted-only `idx_payment_events_identity` dan replay
   `idempotent_replay` di `src/api/payment.py` — jangan diubah D3.2.
3. `record_validated_event` + kolom audit `payment_events.*` hasil migrasi D3.1.
4. `_note_late_payment` dan closed-state handlers D1/D2.
5. `_grant_entitlement` dengan `INSERT OR IGNORE` dan `package_snapshot` beku.
6. Per-test SQLite isolation di `tests/conftest.py`.

### 2.3 Risiko D3.1 yang masih relevan

| Risiko | Dampak pada D3.2 | Status |
|---|---|---|
| Konkurensi multi-process/WAL/cross-host belum terbukti; yang ada hanya ASGI simultan single-process | Skenario 16 (dual reconciliation) tidak boleh dinyatakan aman hanya dari test ASGI | CONDITION |
| Replay row memakai `event_type='payment.duplicate'` dengan `validation_status='accepted'` | D3.2 harus membedakan replay audit dari business event baru | CONDITION |
| Provider txn id saat stored NULL memakai heuristik `SIM-TXN-<digits>` | D3.2 harus memakai identitas provider yang divalidasi, bukan menebak | CONDITION |
| Dokumen PART A menuliskan urutan signature → idempotency → business validation → record → dispatch; kode saat ini menjalankan validation sebelum accepted-dedup | Lebih aman secara logika, tetapi menyimpang dari teks otorisasi; perlu dicatat/disetujui | CONDITION |
| D3.4 atomicity dan D3.5 audit table belum ada | D3.2 dilarang mengimplementasikannya; harus puas dengan audit minimal yang tidak menimpa histori | CONDITION |

### 2.4 Invariant yang harus tetap utuh

- Invalid webhook tidak mengubah payment state; hanya audit/quarantine.
- Idempotency accepted tetap ditegakkan; duplikat tidak dispatch dua kali.
- Entitlement tetap idempotent; satu session = satu entitlement.
- `package_snapshot` tidak berubah setelah entitlement dibuat.
- Lifecycle D1/D2 (pending → paid/expired/cancelled/failed, closed-state 409,
  late-payment exception) tidak berubah.
- Audit history tidak dihapus/ditimpa; `payment_events` append-only.
- Tidak ada network call saat transaksi DB terbuka.
- Tidak ada secret/API key/authorization header di log atau DB audit.

### 2.5 Kesiapan komponen

| Komponen | Kesiapan | Catatan |
|---|---|---|
| D3.1 validator + dedup | SIAP | Focused dan regression hijau |
| `payment_reconcile` lama | TERBATAS | Hanya recovery entitlement, bukan state sync |
| Provider adapter `get_order` | **BELUM SIAP** | Simulation selalu `None`; live provider tidak meng-override; belum ada sumber status otentik |
| Audit reconciliation run | **BELUM SIAP** | Tidak ada tabel `reconciliation_events`; D3.5 belum dimulai |
| Concurrency harness | SEBAGIAN | 7 test ASGI simultan D3.1; multi-process belum |
| Migrasi | SIAP | D3.1 migration test 12/12; D3.2 belum tentu butuh migrasi |

---

## 3. Phase C — Rencana implementasi bertahap (tidak dieksekusi)

### Phase C0 — Gate precondition (sebelum kode)

- Idun menyetujui D3.2 dan kontrak sumber status provider.
- Putuskan bagaimana “authoritative provider status” diperoleh tanpa integrasi
  baru: adapter/test double dengan kontrak `get_order` yang mengembalikan
  `QrisOrder(status, amount, currency, reference, ...)`; jangan mengubah
  SimulationProvider menjadi source-of-truth palsu.
- Rekam baseline git + full-suite lagi pada hari implementasi.

### Phase C1 — Provider status retrieval (murni read-only)

- File: `src/payment_engine/providers.py`, `client.py`, `engine.py`.
- Buat fungsi retrieval yang terpisah dari DB mutation, dengan timeout
  terkontrol, penanganan network exception, invalid/unknown response.
- Risk: HIGH — jangan menyamakan HTTP 200 dengan valid payment; jangan simpan
  secret; jangan menambah provider baru.

### Phase C2 — Validasi respons provider

- File: `src/api/payment_validation.py` atau modul D3.2 baru (minimal).
- Validasi provider identity, order_ref, provider txn id, amount, currency,
  status. Status unknown → audit, tanpa mutasi state.
- Risk: HIGH — jangan mem-bypass D3.1 validator.

### Phase C3 — Rekonsiliasi state + closed-payment policy

- File: `src/api/payment.py` (endpoint atau service D3.2 terpisah).
- Revalidasi txn internal di dalam transaksi DB pendek; tidak ada network call
  saat transaksi terbuka; late PAID → `_note_late_payment`, tanpa entitlement;
  PAID hanya lewat `_grant_entitlement`.
- Risk: HIGH — D1/D2 lifecycle dan snapshot entitlement tidak boleh berubah.

### Phase C4 — Idempotency, race, audit minimal

- Uji 15 (repeated) dan 16 (concurrent). Gunakan accepted-only dedup yang sudah
  ada; catat run reconciliation tanpa secret; jangan hapus/replace event lama.
- Jika tabel audit baru diperlukan, itu masuk D3.5 — **STOP dan minta keputusan**,
  jangan diam-diam menambah migrasi.
- Risk: MEDIUM-HIGH — race protection dan audit trail.

### Phase C5 — Verifikasi dan gate

- Jalankan berurutan, proses baru: focused D3.2, 16 scenario test, D3.1 focused,
  lifecycle gold, payment API, concurrency, full suite dua kali identik.
- Bandingkan DB before/after: status, entitlement count, snapshot, event rows.
- Risk: MEDIUM — regresi dan flakiness.

### Rollback considerations

- Sebelum edit: backup file yang akan diubah ke scratch; catat git status/diff.
- Kembalikan perubahan dengan patch terbalik dari backup; jangan git reset/clean/
  checkout/stash. Jangan hapus artifact lama.
- Jika migrasi diusulkan: uji fresh + existing + repeated; tanpa drop table.

### Stop conditions eksplisit

STOP dan laporkan jika:ada precheck D3.1 gagal; invalid delivery mengubah state;
idempotency accepted hilang; duplikat dispatch dua kali; double entitlement;
package snapshot berubah; closed payment dihidupkan; network call di dalam
transaction; provider timeout/unknown menjadi PAID/FAILED; secret tercatat;
audit history hilang; full suite tidak 0 failed/0 errors; atau Idun belum
memberi izin untuk fase berikutnya.

---

## 4. Acceptance criteria yang disyaratkan

- 16 skenario D3.2 di atas teruji dengan assertion pada DB state dan business
  effect, bukan hanya HTTP.
- Provider status reconciliation authoritative dan aman; tidak ada frontend trust.
- Timeout/unknown/mismatch tidak memutasi internal state.
- Late PAID tidak menghidupkan closed payment dan tidak memberi entitlement.
- Rekonsiliasi berulang/bersamaan: tanpa double entitlement/dispatch.
- D3.1 focused (29), lifecycle gold (19), payment API (14), konkurensi (7) tetap hijau.
- Full suite dua run berturut-turut identik, 0 failed/0 errors.
- Migration fresh/existing/repeated jika ada; tidak ada data audit yang hilang.
- Tiga deliverable D3.2 sesuai dokumen otorisasi.
- Tidak ada D3.3/D3.4/D3.5/D12, integration, deploy, Ubuntu, produksi.

---

## 5. Risiko teknis tersisa

1. **Provider status source**: tidak ada adapter aktif yang mengembalikan status;
   ini blocker teknis sebelum implementasi.
2. **Multi-process concurrency**: tidak dibuktikan oleh test ASGI single-process.
3. **Audit minimal vs D3.5**: keputusan baru diperlukan jika D3.2 butuh tabel audit.
4. **Divergensi urutan precheck**: dokumen menyebut dedup sebelum validation;
   kode memilih validation sebelum dedup (perbaikan poisoning). Perlu dicatat
   sebagai keputusan yang disetujui, bukan diubah diam-diam.
5. **Dokumen laporan lama**: `docs/d3-1-idempotency-*.md` sudah ditandai
   SUPERSEDED oleh `docs/d3-1-corrective-repair-report.md`.

---

## 6. Kondisi sebelum READY

1. Idun memberikan approval eksplisit untuk memulai D3.2 saja.
2. Kontrak sumber status provider disepakati (adapter/test double yang sah),
   tanpa Midtrans/Xendit/QRIS integration.
3. Urutan precheck yang sekarang (validation → accepted dedup) diterima sebagai
   pengganti teks lama di PART A, atau diberi keputusan tertulis lain.
4. Keputusan audit: apakah D3.2 boleh mencatat audit run tanpa tabel baru, atau
   harus STOP menunggu D3.5.
5. Baseline git + full-suite di-rerecord pada hari implementasi.

## 7. Final stop

Rencana ini tidak dijalankan. Tidak ada source, test, migrasi, atau konfigurasi
yang diubah oleh audit ini. Satu-satunya file baru adalah laporan ini.
D3.2 belum dimulai; QRIS sandbox tidak disentuh.

**Menunggu persetujuan Idun.**
