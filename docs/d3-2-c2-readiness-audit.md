# D3.2 — C2 Scope Discovery & Readiness Audit

Repository: `D:\PERCODINGAN AI\Xinoobie-Photobooth`
Mode: **READ-ONLY audit. Tidak ada C2 implementation, source/test/migration/config change.**
Bahasa: Bahasa Indonesia.

## Rekomendasi: **NOT READY**

Alasan utama:

1. **Tidak ada definisi C2 di dokumen otorisasi asli.** Satu-satunya “C2”
   yang ditemukan di repository adalah label rencana internal kita sendiri di
   `docs/d3-2-readiness-audit.md` (“Phase C2 — Validasi respons provider”),
   bukan dokumen otoritatif Idun. C0/C1 authorization hanya memberi nama
   checkpoint C0 dan C1, lalu melarang C2–C5.
2. C1 sudah mengimplementasikan hampir seluruh “Phase C2” versi rencana itu
   (validasi respons, mapping status, exception, test double), sehingga makna
   C2 saat ini ambiguous.
3. Ada mismatch keamanan nyata: `dispatch_permitted` dan
   `entitlement_permitted` di C1 **hanya deskriptif**, tetapi nilainya
   `True` untuk `PAID` tanpa memeriksa status internal. Jika C2 mengonsumsi
   flag ini sebagai authorization control, late PAID pada transaksi closed
   dapat memberi entitlement — melanggar skenario 14 dan aturan D1/D2.

C2 baru boleh dimulai setelah Idun mendefinisikan secara eksplisit apa C2 itu
dan menyetujui perbaikan flag/authorization model di bawah.

---

## 1. Phase 1 — Sumber dan ruang lingkup C2

### 1.1 Sumber otoritatif yang diperiksa

| Sumber | Temuan |
|---|---|
| `C:/Users/Lenovo/AppData/Local/hermes/composer-pastes/pasted_content_2026-11-22_08-06-50-218_ce021e.txt` | Master plan D3. Mendefinisikan D3.1–D3.5, sequence checkpoint review, required tests, hard restrictions, acceptance criteria D3. **Tidak menyebut C0/C1/C2.** |
| `C:/Users/Lenovo/AppData/Local/hermes/composer-pastes/pasted_content_2026-11-22_20-02-31-380_01cb24.txt` | Otorisasi D3.2 PART A–D. Mendefinisikan 16 skenario wajib, business rules, technical requirements, database/test requirements. **Tidak menyebut C0/C1/C2.** |
| `C:/Users/Lenovo/AppData/Local/hermes/composer-pastes/pasted_content_2026-11-23_07-02-35-241_2dee71.txt` | Otorisasi C0. Meminta tiga decision lock. Menyatakan “Do not start C1–C5”. **Tidak mendefinisikan C2.** |
| `C:/Users/Lenovo/AppData/Local/hermes/composer-pastes/pasted_content_2026-11-23_07-24-35-774_2e846c.txt` | Otorisasi C1. Mengimplementasikan ProviderState contract. Menyatakan “Do not begin C2–C5”, “Stop and wait for Idun’s approval before C2”. **Tidak mendefinisikan C2.** |
| `docs/d3-2-readiness-audit.md` | Dokumen internal kita (bukan otorisasi Idun). Mengusulkan Phase C0–C5; Phase C2 = “Validasi respons provider”. |
| `docs/d3-2-c0-architecture-contract.md` dan `docs/d3-2-c0-scenario-matrix.md` | Decision lock C0: normalized ProviderState, ordering decision, audit storage decision, 16-scenario matrix. Tidak mendefinisikan C2. |
| `docs/d3-2-c1-provider-state-report.md` | C1 selesai; 34 test baru; flag `*_permitted` hanya deklarasi. |

Kesimpulan Phase 1: **C2 tidak memiliki definisi asli.** Yang ada hanyalah
D3.2 secara keseluruhan dan rencana checkpoint internal. Karena perintah audit
melarang mengarang C2 dari nama, C2 tidak dapat dinyatakan “exact scope known”.

### 1.2 Yang sudah pasti dari otorisasi D3.2 (bukan C2)

- Ambil status transaksi dari provider lewat adapter existing.
- Validasi provider identity, order reference, provider transaction ID,
  amount, currency, status.
- Timeout/unavailable/unknown/invalid response tidak boleh menjadi PAID/FAILED.
- PAID hanya boleh menghasilkan entitlement lewat jalur D1/D2 yang disetujui.
- Closed payment tidak boleh dihidupkan late PAID.
- Reconciliation berulang tidak boleh double entitlement.
- Jangan hapus payment event/histori.
- Jangan network call saat transaksi DB terbuka.
- Revalidate internal state sebelum commit; transaksi DB singkat; idempotency
  dan race protection; audit tanpa credential/secret.
- 16 skenario wajib dan PART C (fresh/existing DB, repeated migration, DB
  exception, duplicate, concurrency, D1/D2 gold, full regression).

---

## 2. Phase 2 — Review implementasi C1 aktual

### 2.1 Yang sesuai C0

- `src/payment_engine/provider_state.py` mendefinisikan `ProviderStatus` dengan
  sembilan nilai: PAID, PENDING, EXPIRED, FAILED, CANCELLED, UNKNOWN,
  PROVIDER_UNAVAILABLE, TIMEOUT, INVALID_RESPONSE.
- `ProviderState` memuat field kontrak C0: normalized_status, provider_id,
  order_ref, provider_transaction_id, amount, currency, provider_status_raw,
  observed_at UTC ISO, correlation_id, retryable, error_class,
  validation_input.
- Mapping status ketat: `paid`, `pending`, `expired`, `failed`,
  `cancelled`/`canceled`, `unknown`; selain itu → UNKNOWN. `None` →
  PROVIDER_UNAVAILABLE. `is_expired()` lokal tidak dipakai sebagai EXPIRED.
- Exception classification: `ProviderTimeoutError`/`TimeoutError` → TIMEOUT;
  `ProviderUnavailableError`/`ConnectionError`/`OSError` →
  PROVIDER_UNAVAILABLE; `InvalidProviderResponseError`/`ValueError`/
  `TypeError`/`KeyError` → INVALID_RESPONSE; fallback → INVALID_RESPONSE.
- `get_order()` compatibility: memanggil `provider.get_order(order_ref)` apa
  adanya; `SimulationProvider.get_order()` yang None tetap kompatibel.
- `validation_input` adalah allowlist; test membuktikan tidak ada `qr_code`,
  `token`, atau `SECRET`.
- Test double deterministik mencakup sembilan outcome dan error transport;
  34 test lulus menurut laporan C1.

### 2.2 Yang belum/TIDAK sesuai C0

1. **Provider identity tidak divalidasi terhadap expected provider.**
   C0 §1.3 mensyaratkan `provider_id`; C1 hanya mengambil nama adapter
   (`_provider_id`). Tidak ada perbandingan dengan provider internal yang
   diharapkan transaksi.
2. **`dispatch_permitted` dan `entitlement_permitted` bukan authorization
   control.** Grepping seluruh `src/` menunjukkan field hanya dibuat dan
   di-assert di test. Tidak ada consumer di route/service/manager.
3. **Flag `PAID` berbahaya untuk closed state.** Di
   `validate_provider_state`, untuk status PAID yang lolos validasi identity,
   kode menetapkan `entitlement_permitted=is_paid` → `True`, tanpa melihat
   `txn.status`. Skenario 14 (internal EXPIRED/CANCELLED/FAILED + provider PAID)
   seharusnya **no entitlement**. Jika C2 memakai flag ini sebagai izin,
   entitlement bisa diberikan secara salah.
4. **Repeated/concurrent reconciliation belum tersedia.** C1 murni fungsi;
   tidak ada audit writer, tidak ada locking, tidak ada revalidation di
   transaksi DB.
5. **Audit sentinel belum diimplementasikan.** C0 memilih
   `event_type='reconciliation.attempt'` dan
   `validation_status='reconciliation'`; C1 belum menulis baris tersebut.
6. **Controlled timeout belum diimplementasikan sebagai mekanisme retrieval.**
   C1 hanya mengklasifikasikan exception TIMEOUT; tidak ada wrapper timeout
   aktif di atas `get_order()`.

### 2.3 Status flag secara eksplisit

- `dispatch_permitted`: **descriptive only**.
- `entitlement_permitted`: **descriptive only**.
- Keduanya belum mengizinkan atau melarang apa pun secara teknis.
- Keduanya harus diubah menjadi **derived decision** yang menghormati
  `txn.status` sebelum dipakai C2/C3.

---

## 3. Phase 3 — C2 safety analysis

### 3.1 Internal states yang boleh dibaca/diubah

| State | Dibaca | Boleh diubah oleh C2/C3? | Catatan |
|---|---|---|---|
| pending | Ya | Ya, ke paid/expired/cancelled/failed hanya setelah validasi penuh | Revalidate di transaksi pendek |
| paid | Ya | Tidak boleh diturunkan; hanya no-op/late audit | Entitlement sudah ada |
| expired | Ya | Tidak boleh dihidupkan; hanya late note/audit | Late PAID dilarang |
| cancelled | Ya | Tidak boleh dihidupkan; hanya late note/audit | Late PAID dilarang |
| failed | Ya | Tidak boleh dihidupkan; hanya late note/audit | Late PAID dilarang |
| refunded/closed lain | Ya | Tidak ada perubahan otomatis | Ikut D1/D2 guards |

### 3.2 Outcome ProviderState yang boleh memicu transisi

- `PAID`: hanya jika internal `pending`, identity/amount/currency/txn id valid,
  entitlement belum ada, dan revalidation internal lolos sebelum commit.
- `EXPIRED`/`FAILED`/`CANCELLED`: hanya jika internal `pending`.
- `PENDING`: accepted secara validasi tetapi **audit-only**, tanpa transisi.

### 3.3 Outcome yang wajib audit-only

- `UNKNOWN`, `PROVIDER_UNAVAILABLE`, `TIMEOUT`, `INVALID_RESPONSE`.
- Semua `rejected` (order ref mismatch, error status).
- Semua `quarantined` (amount, currency, provider txn id, missing stored id).
- Late PAID pada closed state.

### 3.4 Verifikasi identity/amount/currency

C1 sudah memeriksa order ref, stored provider txn id, amount (toleransi 1e-6),
currency. C2 harus menambahkan provider identity check dan revalidation status.

### 3.5 Late PAID

Harus mengikuti skenario 14: status closed tetap, `late_payment_exception`
dicatat, entitlement 0. **Jangan** menggunakan `entitlement_permitted=True`
dari C1 secara langsung.

### 3.6 Repeated reconciliation

Setiap attempt boleh dicatat (`reconciliation.attempt`), tetapi hanya attempt
yang benar-benar mengubah `pending→paid` yang boleh dispatch/memberi
entitlement. Attempt berikutnya = no-op business effect.

### 3.7 Dua reconciliation bersamaan

Gunakan transaksi DB pendek + revalidate status di dalam transaksi + unique/
race guard. Pemenang melakukan satu transisi; loser hanya audit conflict.
Jangan klaim multi-process safety dari test single-process.

### 3.8 D3.1 accepted webhook idempotency

Reconciliation audit row memakai sentinel `reconciliation`, **bukan**
`accepted`, sehingga tidak mengunci `idx_payment_events_identity`. C2 dilarang
menulis reconciliation row dengan `validation_status='accepted'`.

### 3.9 Situasi yang bisa salah memberi PAID/dispatch/entitlement

1. C2 memakai `entitlement_permitted=True` C1 untuk PAID tanpa cek
   `txn.status` → late PAID memberi entitlement. **CRITICAL.**
2. C2 memakai `dispatch_permitted=True` untuk PAID dan memanggil
   `_apply_success_event` pada closed txn → note late memang aman di helper,
   tetapi entitled flag tetap salah; harus dicegah di decision layer.
3. C2 tidak menambahkan provider identity validation → provider berbeda bisa
   dianggap valid.
4. C2 menulis audit sebagai `accepted` → poisoning dedup D3.1.
5. C2 melakukan provider call di dalam transaksi DB → lock lama/timeout.
6. C2 mengabaikan concurrent loser → double entitlement.

### 3.10 Audit sufficiency

Skema `payment_events` mencukupi untuk source, before/after, provider status,
txn identity, validation outcome, reason, timestamp, correlation ID. Tidak
perlu tabel baru. Yang belum ada hanyalah writer audit dengan konvensi C0.

---

## 4. Phase 4 — Mapping 16 skenario

Catatan: kolom “C1 outcome” adalah hasil statis dari
`normalize_provider_state` + `validate_provider_state` pada seed sah. Kolom
“C2 requirement” adalah yang harus dibangun, bukan bukti sudah ada.

| # | C1 ProviderState / validation | Expected internal transition | Audit behavior | Retry | Dispatch | Entitlement | Required C2 test coverage |
|---|---|---|---|---|---|---|---|
| 1 | PENDING / accepted | pending → pending | reconciliation.attempt outcome accepted | Ya | Tidak | Tidak | Assert status/ent/events unchanged |
| 2 | PAID / accepted | pending → paid, session ready | attempt before=pending after=paid | Tidak perlu | Success handler | 1 entitlement via D1/D2 | Assert paid_at, snapshot, ent=1 |
| 3 | EXPIRED / accepted | pending → expired | attempt outcome accepted | Tidak | Expired handler | Tidak | Assert terminal expired, no ent |
| 4 | CANCELLED / accepted | pending → cancelled | attempt outcome accepted | Tidak | Cancel handler | Tidak | Assert terminal cancelled, no ent |
| 5 | FAILED / accepted | pending → failed | attempt outcome accepted | Tidak | Failed handler | Tidak | Assert terminal failed, no ent |
| 6 | TIMEOUT / rejected | pending unchanged | attempt timeout, retryable=true | Ya, backoff | Tidak | Tidak | Assert no PAID/FAILED |
| 7 | PROVIDER_UNAVAILABLE / rejected | pending unchanged | attempt unavailable | Ya | Tidak | Tidak | Assert no mutation |
| 8 | UNKNOWN / rejected | pending unchanged | attempt unknown | Ya/manual | Tidak | Tidak | Assert no mutation |
| 9 | INVALID_RESPONSE via amount mismatch / quarantined | pending unchanged | outcome quarantined | Tidak otomatis | Tidak | Tidak | Assert reason amount_mismatch |
| 10 | INVALID_RESPONSE via currency mismatch / quarantined | pending unchanged | outcome quarantined | Tidak otomatis | Tidak | Tidak | Assert reason currency_mismatch |
| 11 | Provider txn mismatch / quarantined | pending unchanged | outcome quarantined | Tidak otomatis | Tidak | Tidak | Assert identity guard |
| 12 | Order ref mismatch / rejected | pending unchanged | outcome rejected | Tidak otomatis | Tidak | Tidak | Assert no dispatch |
| 13 | PENDING / accepted | paid tetap paid | attempt no_downgrade | Monitoring only | Tidak | Tidak | Assert ent tetap 1, status paid |
| 14 | **PAID / accepted but C1 flag entitlement=True (unsafe)** | closed tetap closed | attempt late_payment_closed_policy | Tidak | Hanya late note | **Tidak boleh** | Assert late note, no reopen, ent=0 |
| 15 | Valid repeated attempts / accepted | satu transisi, sisanya no-op | satu audit per attempt, correlation unik | Ya, idempoten | Hanya transisi pertama | Tepat 1 | Assert repeated calls single effect |
| 16 | Dua PAID simultan / accepted | satu winner paid | dua attempt, loser conflict | Ya, no-op | Satu dispatch | Tepat 1 | Assert single entitlement, race guard |

**Status mapping saat ini:** C1 sudah mencakup normalization/validation untuk
sembilan outcome dan sebagian besar scenario 1–13 pada level fungsi murni.
C2 belum ada untuk audit writer, transisi, late policy enforcement, repeated,
dan concurrency.

---

## 5. File source yang kemungkinan berubah saat C2

| File | Kemungkinan perubahan |
|---|---|
| `src/payment_engine/provider_state.py` | Perbaiki flag menjadi derived decision berbasis `txn.status`; tambah validasi provider identity; mungkin tambah timeout wrapper |
| `src/api/payment.py` atau service D3.2 baru | Revalidation internal state, transaksi pendek, pemanggilan lifecycle handler, audit writer |
| `src/api/payment_validation.py` | Hanya jika diputuskan memakai validator existing; hindari duplikasi aturan |
| `src/database/database.py` | Idealnya **tidak berubah**; audit memakai `payment_events` existing |
| `tests/test_d32_reconciliation.py` (baru) | 16 scenario tests + DB evidence |
| `docs/d3-2-*.md` | Report/test evidence/residual risk |

Tidak ada perubahan pada file di atas dalam audit ini.

---

## 6. Test plan yang disyaratkan sebelum C2 diterima

- 16 scenario tests dari matriks di atas, assertion pada DB state/entitlement/
  audit rows, bukan hanya HTTP.
- Test provider identity validation.
- Test explicit late PAID: no reopen, no entitlement, `late_payment_exception`.
- Test repeated reconciliation: audit banyak, business effect satu.
- Test dua reconciliation simultan: satu winner, satu conflict, ent=1.
- Test audit sentinel: `event_type='reconciliation.attempt'`,
  `validation_status='reconciliation'`, payload correlation ID, tanpa secret.
- Test no network call saat transaksi DB terbuka.
- Regresi: C1 34, D3.1 36, payment API 14, full suite dua kali identik.
- Migration: fresh/existing/repeated jika ada perubahan schema (sebaiknya tidak).

---

## 7. Security & concurrency risks

- CRITICAL: `entitlement_permitted=True` untuk PAID tanpa internal status guard.
- HIGH: provider identity belum divalidasi.
- HIGH: audit writer belum ada; sentinel C0 bisa dilanggar jika C2 menulis `accepted`.
- HIGH: race protection belum ada di level transisi.
- MEDIUM: multi-process/WAL/cross-host belum dibuktikan.
- MEDIUM: timeout hanya klasifikasi, belum enforcement.
- MEDIUM: adapter nyata belum mengimplementasikan `get_order()`.

---

## 8. Acceptance criteria yang diusulkan untuk C2

1. Idun mendefinisikan C2 secara eksplisit dan memisahkannya dari C3/C4.
2. Flag `dispatch_permitted`/`entitlement_permitted` tidak lagi deskriptif
   saja, atau diganti menjadi decision object yang tidak bisa dipakai tanpa
   `txn.status` guard.
3. Semua 16 skenario lulus dengan DB evidence.
4. PAID pada closed state tidak pernah grant entitlement.
5. D3.1 accepted dedup tetap utuh; reconciliation tidak memakai status accepted.
6. Audit append-only, tanpa secret.
7. D1/D2 gold dan full suite tetap hijau dua run identik.
8. Tidak ada C3–C5 yang dimulai.

## 9. Unresolved questions

1. Apakah C2 = “validation” (sesuai rencana internal lama) sedangkan C1 sudah
   mengambil alih sebagian besar? Jika ya, C2 sebagian besar sudah selesai.
2. Atau apakah C2 = “state transition + audit writer”, yang saat ini paling
   logis tetapi **belum** ada di otorisasi asli?
3. Apakah flag C1 akan diubah nama/tipe di C2, atau C2 membuat decision layer
   baru dan membiarkan flag sebagai metadata?
4. Apakah provider identity expected diambil dari `transactions.payment_method`,
   provider registry, atau field baru?
5. Apakah timeout enforcement masuk C2 atau tetap tanggung jawab adapter?
6. Apakah audit writer masuk C2 atau C4 sesuai rencana internal lama?

## 10. Final stop

Audit ini tidak mengubah source, test, migration, atau konfigurasi. Baseline
git: 9 tracked modified, 126 untracked. Tidak ada endpoint, provider nyata,
deploy, Ubuntu Server, C3–C5.

**Rekomendasi: NOT READY untuk implementasi C2 sampai Idun mendefinisikan C2
dan menyetujui perbaikan flag/authorization model.

**STOP dan tunggu persetujuan Idun.**
