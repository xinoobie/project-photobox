# D3.2 — C0 Architecture Contract & Design Lock

Repository: `D:\PERCODINGAN AI\Xinoobie-Photobooth`
Mode: **C0 only — desain dan keputusan arsitektur. Tidak ada implementasi aplikasi.**
Bahasa: Bahasa Indonesia.

---

## 0. Ruang lingkup dan referensi otoritatif

Dokumen ini mengunci tiga keputusan C0 sesuai otorisasi Idun:

1. Normalisasi status provider untuk `get_order()`.
2. Urutan business validation → accepted-dedup → record → commit → dispatch.
3. Penyimpanan audit reconciliasi menggunakan infrastruktur yang sudah ada.

Sumber otoritatif:

- `C:/Users/Lenovo/AppData/Local/hermes/composer-pastes/pasted_content_2026-11-23_07-02-35-241_2dee71.txt` — otorisasi C0.
- `C:/Users/Lenovo/AppData/Local/hermes/composer-pastes/pasted_content_2026-11-22_20-02-31-380_01cb24.txt` — D3.2 authorization, PART A–D dan 16 skenario wajib.
- `C:/Users/Lenovo/AppData/Local/hermes/composer-pastes/pasted_content_2026-11-22_08-06-50-218_ce021e.txt` — master plan D3.
- `C:/Users/Lenovo/AppData/Local/hermes/composer-pastes/pasted_content_2026-11-22_21-28-46-069_2dcc1f.txt` — revisi urutan D3.1 yang disetujui.
- `docs/d3-2-readiness-audit.md`, `docs/d3-1-corrective-repair-report.md`.
- Kode aktual: `src/payment_engine/providers.py`, `client.py`, `engine.py`,
  `src/api/payment.py`, `src/api/payment_validation.py`, `src/database/database.py`.

Status baseline audit: 9 tracked modified, 121 untracked. Tidak ada git write,
deploy, provider integration, produksi, Ubuntu Server, source/test/migration/config
change dalam C0.

---

## 1. Decision 1 — Normalized provider-state contract

### 1.1 Masalah pada adapter saat ini

- `PaymentProvider.get_order(order_ref)` sudah ada, tetapi hanya deconstruction
  dasar: `Optional[QrisOrder]`.
- `SimulationProvider.get_order()` selalu mengembalikan `None`; tidak dapat
  dipakai sebagai sumber status PAID/FAILED.
- `MidtransSandboxProvider` dan `XenditSandboxProvider` tidak meng-override
  `get_order()`; keduanya hanya membuat order dan memverifikasi signature.
- `PaymentClient.poll_order()` menelan semua exception menjadi `None`, sehingga
  TIMEOUT, UNAVAILABLE, dan INVALID_RESPONSE tidak dapat dibedakan.
- `QrisOrder.status` adalah string bebas dengan nilai default `"pending"`, dan
  `is_expired()` memakai waktu lokal — bukan bukti status provider.

Kesimpulan: antarmuka `get_order()` adalah titik paling kompatibel, tetapi
kontrak nilai kembalian harus dinormalkan dan exception harus diklasifikasikan.

### 1.2 Contract terkecil yang kompatibel

Pertahankan tanda tangan:

```text
get_order(order_ref: str) -> Optional[QrisOrder]
```

Tambahkan lapisan normalisasi di D3.2 (C1) yang menghasilkan `ProviderState`:

```text
ProviderState {
  normalized_status: enum
  provider_id: str
  order_ref: str
  provider_transaction_id: str | None
  amount: float | None
  currency: str | None
  provider_status_raw: str
  observed_at: UTC ISO-8601 | None
  correlation_id: str
  retryable: bool
  error_class: str | None
  validation_input: dict[sanitized]
}
```

Status ternormalisasi wajib:

| Status | Sumber sinyal | Retry | Makna untuk state internal |
|---|---|---|---|
| `PAID` | `QrisOrder.status` mapping ke paid | Tidak perlu | Boleh menjalankan jalur PAID D1/D2 hanya jika validasi lolos dan state internal masih PENDING |
| `PENDING` | status pending | Ya, dengan backoff | Tidak ada mutasi; state internal tetap apa adanya |
| `EXPIRED` | status expired eksplisit provider | Tidak | Jalur EXPIRED D1/D2 jika internal PENDING; closed state tidak dibuka |
| `FAILED` | status failed eksplisit provider | Tidak | Jalur FAILED D1/D2 jika internal PENDING; closed state tidak dibuka |
| `CANCELLED` | status cancelled eksplisit provider | Tidak | Jalur CANCELLED D1/D2 jika internal PENDING; closed state tidak dibuka |
| `UNKNOWN` | status tidak dikenal, field lengkap | Ya, setelah jeda/manual | Tidak ada mutasi; bukan PAID dan bukan FAILED |
| `PROVIDER_UNAVAILABLE` | exception konektivitas/5xxAdapter | Ya, backoff | Tidak ada mutasi |
| `TIMEOUT` | timeout terkontrol | Ya, backoff | Tidak ada mutasi; tidak boleh menjadi FAILED/PAID |
| `INVALID_RESPONSE` | required field hilang/tipe salah/amount tidak valid | Hanya setelah adapter diperbaiki | Tidak ada mutasi; audit sebagai invalid response |

Aturan penting: `None` dari `get_order()` **tidak** boleh diartikan sebagai
PENDING/PAID/FAILED. Untuk C1, `None` dinormalkan menjadi `PROVIDER_UNAVAILABLE`
atau `INVALID_RESPONSE` sesuai kontrak adapter yang dipilih; `SimulationProvider`
tetap tidak dipakai sebagai sumber status.

### 1.3 Field wajib dan opsional

Wajib untuk status bisnis (`PAID`, `PENDING`, `EXPIRED`, `FAILED`, `CANCELLED`):

- `provider_id` — dari adapter, bentuk pendek sama seperti D3.1 validator.
- `order_ref` — harus sama dengan `transactions.method_reference`.
- `provider_transaction_id` — dari `QrisOrder.reference` atau field adapter yang
  dipetakan ke sana.
- `amount` dan `currency` — dibandingkan dengan transaksi internal.
- `provider_status_raw` — nilai status asli untuk audit.
- `normalized_status` — salah satu sembilan nilai di atas.
- `correlation_id` — ID unik per percobaan reconciliasi.

Opsional:

- `observed_at` — waktu observasi provider; jika tidak ada, pakai waktu retrieval
  UTC lokal dan tandai sourced_from_local=true.
- `expires_at` — hanya informasi; tidak boleh mengubah status hanya karena
  `is_expired()` lokal.
- `raw_status_detail` — substring status tambahan, sudah diredaksi.

Semua waktu disimpan UTC ISO-8601. Timestamp provider tidak pernah dipakai
sebagai satu-satunya alasan transisi internal.

### 1.4 Identitas, order reference, amount, currency

- Provider transaction identity = `provider_transaction_id` dari respons
  provider, bukan `order_id` internal. Jika transaksi internal punya
  `provider_transaction_id`, keduanya harus sama persis. Jika internal NULL,
  jangan mengarang ID; perlakukan sebagai unresolved identity → quarantine
  atau manual review, bukan PAID otomatis.
- Order reference = `order_ref` dari respons provider harus sama dengan
  `transactions.method_reference`. Mismatch → `rejected`, tanpa mutasi.
- Amount memakai toleransi D3.1 (`_amount_equal`, relative tolerance 1e-6).
- Currency memakai `transactions.currency` bila tersedia, jika tidak memakai `EXPECTED_CURRENCY` D3.1. Mismatch → `quarantined`, tanpa mutasi.
- HTTP 200 saja tidak cukup; payload harus lolos normalisasi dan validasi.

### 1.5 Penyimpanan raw-response yang aman

Gunakan kolom `payload` JSON pada `payment_events` dengan allowlist:

```text
source, correlation_id, attempt, provider_id, provider_status_raw,
normalized_status, order_ref, provider_transaction_id, amount, currency,
internal_status_before, internal_status_after, validation_outcome,
validation_reason, retryable, dispatch_permitted, observed_at, retrieved_at
```

Dilarang disimpan: header HTTP, cookie, authorization header, API key, token,
secret, credential, query string penuh, `qr_code`, atau body mentah provider
yang mengandung data sensitif. `validation_notes` memuat ringkasan alasan yang
sudah diredaksi.

### 1.6 Klasifikasi error dan retryability

| Error | Contoh sinyal | Retry | State effect |
|---|---|---|---|
| `TIMEOUT` | adapter melewati batas waktu | Ya, exponential backoff | Nol |
| `PROVIDER_UNAVAILABLE` | koneksi gagal / 5xx | Ya, backoff | Nol |
| `INVALID_RESPONSE` | JSON rusak, field wajib hilang, tipe salah | Tidak sampai adapter diperbaiki | Nol |
| `UNKNOWN` | status tidak dikenal | Ya, setelah delay/manual | Nol |
| `REJECTED_MISMATCH` | order/txn id mismatch | Tidak otomatis | Nol |
| `QUARANTINED_MISMATCH` | amount/currency mismatch | Tidak otomatis | Nol |

### 1.7 Desain test double deterministik (untuk C1, bukan dibuat sekarang)

Seed tetap: order `SIM-ORDER-882111`, amount `25000`, currency `IDR`,
provider txn `SIM-TXN-882111`, internal PENDING.

| Test double | Perilaku `get_order()` | Normalisasi yang diharapkan |
|---|---|---|
| `PaidProviderDouble` | `QrisOrder(status="paid", reference="SIM-TXN-882111", amount=25000, currency="IDR")` | `PAID` |
| `PendingProviderDouble` | status `"pending"` | `PENDING` |
| `ExpiredProviderDouble` | status `"expired"` | `EXPIRED` |
| `FailedProviderDouble` | status `"failed"` | `FAILED` |
| `CancelledProviderDouble` | status `"cancelled"` | `CANCELLED` |
| `UnknownProviderDouble` | status `"WEIRD_STATUS"`, field lain lengkap | `UNKNOWN` |
| `UnavailableProviderDouble` | raise typed `ProviderUnavailable` (tanpa jaringan nyata) | `PROVIDER_UNAVAILABLE` |
| `TimeoutProviderDouble` | raise typed `ProviderTimeout` | `TIMEOUT` |
| `InvalidResponseProviderDouble` | `amount=None` atau `reference=""` | `INVALID_RESPONSE` |

Test double harus deterministik, tanpa `sleep` nyata, tanpa Midtrans/Xendit, dan
tanpa kredensial. Typed exception dapat ditambahkan minimal di C1; C0 hanya
mengunci desainnya.

---

## 2. Decision 2 — Urutan validasi dan idempotency

### 2.1 Konflik dokumen

Dokumen otorisasi D3.2 PART A menuliskan:

> `signature → idempotency → business validation → record → dispatch`

Dokumen `docs/d3-1-safety-precheck-failure.md` membuktikan urutan itu
mengidap idempotency poisoning: event invalid dapat mengunci slot accepted dan
memblokir event valid berikutnya. Revisi yang disetujui pada dokumen D3.1 fix
menetapkan hanya `validation_status='accepted'` yang mengunci slot dedup;
quarantined/rejected tetap audit dan tidak menghalangi event valid.

Kode aktual `src/api/payment.py` sudah mengikuti revisi tersebut:

- `validate_webhook_event` dipanggil lebih dulu (baris ~481).
- Outcome bukan accepted langsung dicatat sebagai audit dan return (baris ~487–488).
- Accepted-only precheck baru setelah itu (baris ~503).
- Record + commit accepted sebelum dispatch (baris ~535–536).

### 2.2 Keputusan urutan

Urutan yang **berlaku untuk D3.2** adalah:

```text
signature verification
→ parse
→ locate internal transaction
→ business validation
→ accepted-only dedup (read-only)
→ record
→ commit
→ dispatch (hanya untuk accepted)
```

Koreksi spesifikasi yang diusulkan (ditambahkan sebagai addendum, bukan
menimpa dokumen lama):

> Pada PART A dokumen otorisasi D3.2, ganti urutan
> `signature → idempotency → business validation → record → dispatch` menjadi
> `signature → business validation → accepted-only dedup → record → commit → dispatch (accepted only)`.
> Alasan: persetujuan revisi D3.1 menetapkan dedup hanya untuk event accepted;
> urutan lama menyebabkan invalid event meracuni slot idempotency.

Dokumen historis tetap dipertahankan apa adanya; koreksi inidicatat sebagai
superseding note di laporan C0/C1. D3.2 dilarang membalik urutan ini.

### 2.3 Invariant D3.1 yang tidak boleh diubah

- Invalid delivery tidak mengubah payment state.
- Hanya accepted row yang mengunci dedup slot.
- Duplicate accepted tidak dispatch dua kali.
- Rejected/quarantined tetap audit dan tidak memblokir valid event.
- Entitlement tetap idempotent; package snapshot tidak diubah setelah dibuat.
- Late PAID pada closed payment tidak menghidupkan transaksi.
- Replay audit `payment.duplicate` bukan business event baru.

---

## 3. Decision 3 — Audit storage

### 3.1 Infrastruktur yang ada

`payment_events` (dibuat di `_run_migrations`, `src/database/database.py`)
memiliki kolom:

```text
id, order_ref, event_type, payload, signature_valid, received_at,
provider_id, provider_transaction_id, provider_amount, provider_currency,
provider_status, payment_status, validation_status, validation_notes, validation_at
```

Indeks unik parsial:

```text
idx_payment_events_identity
ON payment_events(order_ref, event_type)
WHERE validation_status = 'accepted'
```

### 3.2 Keputusan

**Tidak menambah tabel.** Gunakan `payment_events` dengan konvensi:

- `event_type = 'reconciliation.attempt'`.
- `validation_status = 'reconciliation'` — sentinel audit, **bukan** `accepted`,
  sehingga tidak mengunci slot dedup dan tidak dianggap business event.
- `validation_outcome` (`accepted`/`quarantined`/`rejected`) disimpan di `payload`.
- `validation_notes` = alasan ringkas yang sudah diredaksi.
- `provider_status`, `provider_transaction_id`, `provider_amount`,
  `provider_currency`, `provider_id`, `payment_status` memakai kolom existing.
- `payload` JSON memuat source, before/after status, correlation ID, attempt,
  validation outcome, reason, retryable, dispatch flag, dan timestamp.
- Baris audit bersifat append-only; tidak ada update/delete.

Dengan demikian semua field yang diminta tersedia:

| Kebutuhan | Lokasi |
|---|---|
| Reconciliation source | `payload.source` |
| Internal status before/after | `payload.internal_status_before/after`, `payment_status` |
| Provider status observed | `provider_status`, `payload.normalized_status` |
| Provider transaction identity | `provider_transaction_id` |
| Validation outcome | `payload.validation_outcome`, `validation_status` |
| Reason reject/quarantine | `validation_notes`, `payload.validation_reason` |
| Timestamp | `received_at`, `validation_at`, `payload.retrieved_at` |
| Correlation/reference ID | `payload.correlation_id`, `event_type` namespace |

Risiko kecil: konsumen lama mungkin mengharapkan hanya
accepted/quarantined/rejected. Ini harus dicatat dan diuji di C1; tidak ada
migrasi atau CHECK constraint saat ini, jadi sentinel `reconciliation` aman
secara skema.

### 3.3 Jika later ternyata tidak cukup

Jika C1 membuktikan sentinel tidak kompatibel, jangan menambah tabel diam-diam.
STOP, dokumentasikan schema proposal dan risiko migrasi terpisah, minta
persetujuan Idun. C0 tidak mengimplementasikan migrasi.

---

## 4. Unresolved questions

1. Apakah typed exception `ProviderTimeout`, `ProviderUnavailable`,
   `InvalidProviderResponse` boleh ditambahkan ke `payment_engine` di C1?
2. Apakah sentinel `validation_status='reconciliation'` diterima, atau harus
   memakai `quarantined` + payload outcome?
3. Apakah `None` dari `get_order()` harus dipetakan ke `PROVIDER_UNAVAILABLE`
   atau `INVALID_RESPONSE` untuk adapter nyata?
4. Apakah retry D3.2 memakai endpoint operator yang sama dengan
   `POST /api/payment/{id}/reconcile`, atau service internal tanpa endpoint baru?
5. Multi-process/WAL concurrency masih belum terbukti; C1 harus membatasi klaim
   pada single-process test + revalidasi state sebelum commit.

---

## 5. C1 implementation readiness assessment

**READY WITH CONDITIONS.**

C1 boleh mulai hanya setelah Idun menyetujui:

- kontrak `ProviderState` dan sembilan status di §1;
- test-double deterministik tanpa provider nyata;
- koreksi urutan di §2 sebagai addendum resmi;
- konvensi audit `reconciliation.attempt` + sentinel `reconciliation` di §3;
- penjelasan bahwa `SimulationProvider.get_order()` bukan sumber status dan
  live provider belum mengimplementasikan status retrieval.

Tidak ada kode aplikasi, test, migrasi, atau konfigurasi yang diubah pada C0.
STOP dan tunggu persetujuan Idun sebelum C1.
