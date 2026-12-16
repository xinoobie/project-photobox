# D3.2 — Provider Identity Persistence Design

Repository: `D:\PERCODINGAN AI\Xinoobie-Photobooth`
Mode: **READ-ONLY / DESIGN-ONLY. Tidak ada source, test, schema, migration, config, atau database yang diubah.**
Tujuan: menyelesaikan AR-1 dengan merancang sumber otoritatif expected provider identity untuk D3.2.

---

## 1. Executive summary

**Rekomendasi desain:** simpan **canonical provider ID** pada `transactions` ketika
order dibuat atau ketika transaksi direservasi. Field baru ini menjadi expected
provider identity untuk webhook dan reconciliation.

**Bukan sumber otoritatif:**

- `transactions.payment_method` — hanya metode pembayaran, bukan provider identity.
- `payment_events.provider_id` — observed provider dari event, ditulis setelah webhook.
- `StartPayOut.provider` — saat ini hardcoded `"qris"` di route API.
- `list_providers()[0]` — fallback sandbox di webhook route, bukan pilihan transaksi.

**Status desain:** **DESIGN GATE APPROVED**. **Implementasi TIDAK diizinkan** (PID-8).

**Keputusan Idun yang sudah dicatat — seluruh PID-1 sampai PID-8 APPROVED:**

- **PID-1 — APPROVED:** canonical provider ID adalah `simulation`, `midtrans`, `xendit`.
- **PID-2 — APPROVED, Opsi A (Single Active Provider):** Midtrans/Xendit untuk produksi; Simulation khusus testing; satu active provider QRIS dari konfigurasi admin.
- **PID-3 — APPROVED:** tidak ada automatic provider fallback.
- **PID-4 — APPROVED:** provider identity immutable setelah ditetapkan.
- **PID-5 — APPROVED:** provider identity dipersisten secara atomik saat order dibuat.
- **PID-6 — APPROVED:** berlaku untuk self-service dan staff-assisted.
- **PID-7 — APPROVED:** transaksi lama tanpa provider identity tetap `IDENTITY_UNRESOLVED`, tanpa backfill berdasarkan tebakan.
- **PID-8 — APPROVED:** design gate disetujui, tetapi **izin implementasi TIDAK diberikan**.

Keputusan AR-1 sampai AR-7 yang tercatat dalam
`docs/d3-2-architecture-decision-addendum.md` tetap berlaku dan tidak diubah.

---

## 2. Fakta aktual yang VERIFIED

| Fakta | Bukti | Status |
|---|---|---|
| `transactions` memiliki `payment_method`, `method_reference`, `provider_transaction_id`, tetapi tidak memiliki `provider_id` | `src/database/schema.sql:148-166`; `src/database/database.py:254-268`; `src/database/models.py:289-315` | VERIFIED |
| `payment_events.provider_id` ditambahkan migration D3.1 | `src/database/database.py:229-250` | VERIFIED |
| `payment_events.provider_id` ditulis dari `event.provider` atau payload `provider` saat validasi event | `src/api/payment_validation.py:271,284-298` | VERIFIED |
| `PaymentEvent` tidak memiliki field `provider` | `src/payment_engine/providers.py:52-60` | VERIFIED |
| Webhook route memakai `list_providers()[0]` sebagai provider | `src/api/payment.py:443` | VERIFIED |
| `pay_start()` API tidak memanggil `PaymentClient.start_order()` | `src/api/payment.py:271-309`; `engine` dibuat di `:63` tetapi tidak dipakai | VERIFIED |
| `StartPayOut.provider` saat ini hardcoded `"qris"` | `src/api/payment.py:302-309` | VERIFIED |
| `PaymentClient.start_order()` memilih provider dari method dan mengembalikan `OrderResult.provider` | `src/payment_engine/client.py:57-83` | VERIFIED |
| `_find_method()` mencocokkan `provider.name.split(" (")[0] == method_id` | `src/payment_engine/client.py:143-146` | VERIFIED |
| Registry canonical names: `Simulation`, `Midtrans`, `Xendit` | `src/payment_engine/providers.py:268-289` | VERIFIED |
| Midtrans/Xendit fallback ke `SimulationProvider` jika belum configured | `src/payment_engine/providers.py:191-200,227-237` | VERIFIED |
| UI kiosk membuat transaksi in-memory melalui `PaymentManager`, bukan DB `transactions` | `src/customer_interface/screens/payment_screen.py:112-132`; `src/payment_engine/manager.py:250-266` | VERIFIED |
| Seed test memakai `payment_method='cash'` | `tests/conftest.py:85-92` | VERIFIED |
| Tidak ditemukan mapping resmi payment method → provider adapter |	Pencarian source/config: VERIFIED | VERIFIED |

Karena itu, AR-1 belum dapat diselesaikan dari data yang ada sekarang.

---

## 3. Kandidat sumber otoritatif yang dievaluasi

### 3.1 `transactions.payment_method`

- **Kelebihan:** sudah tersedia sebelum webhook; mengikutitransaksi.
- **Risiko:** nilai yang ada adalah metode (`cash`, `qris_manual`, `ewallet`,
  `gateway`, `qr`, `wallet`, `card`), bukan canonical provider ID.
- **Kesimpulan:** **NOT VERIFIED** sebagai expected provider identity.

### 3.2 `payment_events.provider_id`

- **Kelebihan:** tersimpan dan bisa dipakai untuk audit.
- **Risiko:** ditulis saat webhook diproses; observed, bukan selected; bisa kosong.
- **Kesimpulan:** **NOT VERIFIED** sebagai expected provider identity.

### 3.3 `PaymentClient.start_order()` / provider registry

- **Kelebihan:** benar-benar memilih adapter berdasarkan method.
- **Risiko:** hasilnya hanya dikembalikan dalam `OrderResult`; tidak dipersisten;
  route API saat ini tidak memanggilnya.
- **Kesimpulan:** **VERIFIED sebagai mekanisme pemilihan**, **NOT VERIFIED sebagai sumber tersimpan**.

### 3.4 Field baru `transactions.provider_id`

- **Kelebihan:** dekat dengan transaksi, tersedia sebelum webhook, dapat dibuat
  immutable, dan dapat dipakai webhook/reconciliation.
- **Risiko:** perlu migrasi dan wiring alur order creation.
- **Kesimpulan:** **PROPOSED** sebagai sumber otoritatif.

---

## 4. Desain minimal — canonical provider identity

### 4.1 Vocabulary canonical

**DISETUJUI — PID-1 APPROVED:**

```text
simulation
midtrans
xendit
```

Turunan dari registry:

```text
provider.name.split(" (")[0].lower()
```

Contoh:

- `Simulation (offline sandbox)` → `simulation`
- `Midtrans (sandbox)` → `midtrans`
- `Xendit (sandbox)` → `xendit`

Nilai canonical disimpan, bukan human label adapter.

### 4.2 Expected provider source — Single Active Provider (PID-2 APPROVED)

Expected provider identity tidak lagi diambil dari mapping payment method.
Berdasarkan PID-2, sumber expected provider adalah **satu provider QRIS aktif**
yang ditetapkan admin melalui konfigurasi.

Aturan yang disetujui:

```text
expected_provider_id = active_qris_provider_id dari konfigurasi admin
```

Ketentuan PID-2:

1. Hanya satu provider QRIS aktif pada satu waktu.
2. Provider produksi: Midtrans atau Xendit.
3. Simulation hanya untuk testing, bukan transaksi pelanggan.
4. Pemilihan melalui konfigurasi admin.
5. Provider aktif divalidasi tersedia sebelum order dibuat.
6. Canonical provider ID disimpan pada transaksi saat order dibuat.
7. Pergantian provider hanya memengaruhi transaksi baru.
8. Tidak ada fallback otomatis ke provider lain.

Implikasi desain:

- `payment_method` tidak dipakai sebagai expected provider identity.
- `payment_events.provider_id` tetap observed audit field.
- Konfigurasi admin harus menyimpan satu active provider ID.
- Jika active provider tidak tersedia atau tidak valid → order creation ditolak
  atau menghasilkan `IDENTITY_UNRESOLVED` audit-only; **PID-3 APPROVED** menetapkan
  tidak ada fallback otomatis.

Status: **PID-2 APPROVED**. Mekanisme konfigurasi admin dan field konkretnya
**NOT VERIFIED / PROPOSED**. **Implementasi TIDAK diizinkan** (PID-8).

---

## 5. Perubahan schema yang diperlukan

### 5.1 Migration minimum

Tambahkan satu kolom nullable pada `transactions`:

```sql
ALTER TABLE transactions ADD COLUMN provider_id TEXT;
```

Karakteristik:

- nullable untuk kompatibilitas transaksi lama;
- tanpa default yang mengarang provider;
- tidak ada DROP/RESET table;
- migration idempotent dengan `PRAGMA table_info(transactions)` guard;
- pola mengikuti migration `transactions.provider_transaction_id` existing.

Status desain: **APPROVED (PID-1/PID-5)**. **Implementasi TIDAK diizinkan** (PID-8).

### 5.2 Model ORM

`src/database/models.py::Transaction` perlu mencerminkan kolom baru:

```python
provider_id: Mapped[Optional[str]] = mapped_column(String(32), nullable=True)
```

Status: **PROPOSED**.

### 5.3 Tidak ada tabel baru

Tidak perlu tabel baru. `payment_methods` existing tidak dipakai sebagai authority
karena tidak terhubung ke `transactions` dan tidak menyimpan canonical provider.

Status: **PROPOSED**.

---

## 6. Alur pembuatan order dan pemilihan adapter

### 6.1 Fakta alur saat ini

1. `POST /api/payment/{session_id}/start` memanggil `pay_start()`.
2. `pay_start()` mengambil transaksi existing dengan `_get_payment_for_session()`.
3. `pay_start()` membuat `order_id`, `qr_code`, `expires_at` secara lokal.
4. `StartPayOut.provider` diisi `"qris"`.
5. Tidak ada pemanggilan `PaymentClient.start_order()`.
6. Webhook memilih `list_providers()[0]`.

Status: **VERIFIED**.

### 6.2 Alur usulan minimal

```text
1. POST /api/payment/{session_id}/start
2. Baca satu active_qris_provider_id dari konfigurasi admin (PID-2)
3. Validasi provider aktif: canonical dikenal, adapter tersedia, dan bukan Simulation untuk customer
4. Jika tidak valid/tersedia → tolak order / IDENTITY_UNRESOLVED audit-only; TANPA fallback
5. Buat order
6. Atomic DB write:
   UPDATE transactions
      SET provider_id = :provider_id,
          method_reference = COALESCE(method_reference, :order_ref),
          updated_at = :now
    WHERE id = :txn_id
      AND provider_id IS NULL
7. Jika rowcount = 0:
   - provider sudah ada → pastikan sama; jika beda → conflict/audit-only
   - transaksi tidak eligible → 409
8. Commit
9. Return order response dengan provider canonical
```

Status: **PROPOSED**.

### 6.3 Alternative lebih terintegrasi

Route `/start` boleh memanggil `PaymentClient.start_order()` dan memakai
`OrderResult.provider` sebagai canonical source. Namun ini mengubah order ID,
QR, dan reference behavior saat ini, sehingga lebih invasif.

Rekomendasi teknis: **jangan** lakukan integrasi penuh PaymentClient pada perubahan
minimal pertama. Gunakan resolver canonical + atomic UPDATE.

Status: **PROPOSED**. PID-5 menyetujui `/start` sebagai titik persist; integrasi penuh `PaymentClient` tidak dipilih.

---

## 7. Atomik dan immutability

### 7.1 Atomic persistence

Minimum:

- provider ID ditulis dalam **satu SQL UPDATE** bersama `method_reference`
  jika diperlukan;
- UPDATE dilakukan sebelum commit;
- response order dikembalikan hanya setelah commit berhasil;
- jika commit gagal, tidak ada provider identity yang tersimpan dan order tidak
  dianggap aktif.

Status: **PROPOSED**.

### 7.2 Guarded update

Syarat UPDATE:

```sql
WHERE id = :txn_id
  AND provider_id IS NULL
```

Jika `provider_id` sudah ada:

- nilai sama → idempotent no-op;
- nilai berbeda → conflict, bukan overwrite.

Status: **PROPOSED**.

### 7.3 DB trigger option

Untuk immutability lebih kuat, opsi tambahan:

```sql
BEFORE UPDATE OF provider_id ON transactions
WHEN OLD.provider_id IS NOT NULL
 AND NEW.provider_id IS NOT OLD.provider_id
BEGIN
  SELECT RAISE(ABORT, 'provider_id immutable');
END;
```

Kelebihan:

- mencegah perubahan langsung oleh kode lain.
- lebih kuat daripada application guard.

Risiko:

- menambah migration trigger;
- perlu diuji pada fresh dan existing DB.

Status invariant: **APPROVED (PID-4)**. Opsi DB trigger tetap **PROPOSED**; implementasi TIDAK diizinkan.

Rekomendasi teknis: mulai dengan guarded UPDATE; tambahkan trigger jika Idun
menghendaki database-level enforcement.

---

## 8. Kompatibilitas transaksi lama

Transaksi lama memiliki `provider_id = NULL`.

Aturan:

- NULL berarti **expected provider identity tidak tersedia**.
- Jangan backfill otomatis dari `payment_method`.
- Jangan backfill dari `payment_events.provider_id`.
- Jangan menebak dari `method_reference`.
- Webhook pada transaksi NULL → `IDENTITY_UNRESOLVED`, audit-only.
- Reconciliation pada transaksi NULL → `IDENTITY_UNRESOLVED`, audit-only.
- Transisi state dan entitlement diblokir.

Backfill manual hanya boleh jika ada bukti otoritatif dan persetujuan Idun.

Status: **APPROVED (PID-7)**. Transaksi lama tetap `IDENTITY_UNRESOLVED`, tanpa backfill tebakan; implementasi TIDAK diizinkan.

---

## 9. Penanganan webhook dengan provider salah

### 9.1 Observed provider

Observed provider harus berasal dari adapter yang benar-benar memproses webhook,
bukan dari payload semata.

Saat ini webhook route memakai `list_providers()[0]`, sehingga observed provider
belum bisa dipercaya. Desain D3.2 harus menggantikan ini dengan adapter yang
terpilih berdasarkan konteks order/transaksi atau mekanisme yang disetujui Idun.

Status desain: **APPROVED dalam ruang PID-2/PID-3**. Mekanisme adapter observasi tetap **PROPOSED**; implementasi TIDAK diizinkan.

### 9.2 Perbandingan

```text
expected = transactions.provider_id
observed = canonical ID dari adapter webhook

if expected is NULL or unknown:
    IDENTITY_UNRESOLVED → audit-only
elif observed is NULL or unknown:
    IDENTITY_UNRESOLVED → audit-only
elif observed != expected:
    PROVIDER_IDENTITY_MISMATCH → audit-only/rejected
else:
    lanjut ke validasi amount/currency/txn-id/order-ref/status
```

Konsekuensi:

- tidak ada perubahan status;
- tidak ada entitlement;
- tidak ada dispatch;
- tetap audit;
- accepted-dedup D3.1 tidak berubah.

Status: **PROPOSED**.

---

## 10. Evaluasi Simulation, Midtrans, Xendit

| Provider | Canonical | Pemilihan menurut PID-2 | Risiko khusus | Desain handling |
|---|---|---|---|---|
| Simulation | `simulation` | Testing only; bukan transaksi pelanggan | Masih bisa dipakai fallback oleh kode lama | Jangan dijadikan active provider untuk customer; order customer dengan `simulation` ditolak |
| Midtrans | `midtrans` | Active provider produksi yang dipilih admin | Perlu env keys; kode lama fallback ke Simulation | Validasi configured/available sebelum order; TANPA fallback |
| Xendit | `xendit` | Active provider produksi yang dipilih admin | Perlu env key; kode lama fallback ke Simulation | Validasi configured/available sebelum order; TANPA fallback |

Status fakta adapter: **VERIFIED**. Status pemilihan: **PID-2 APPROVED**.
Canonical string: **PID-1 APPROVED** (`simulation`, `midtrans`, `xendit`).
Kebijakan terminal: **PID-3 APPROVED** — TANPA fallback otomatis; implementasi TIDAK diizinkan.

---

## 11. Hubungan dengan komponen yang ada

### 11.1 `PaymentClient`

- Tempat pemilihan adapter memang ada di `start_order()`.
- Saat ini hasilnya tidak dipersisten.
- Desain minimal tidak mengubah `PaymentClient`, hanya menambahkan canonical
  resolver yang memakai registry bersama.

Status: **PROPOSED**.

### 11.2 `PaymentEngine`

- `PaymentEngine.create_order()` membungkus `PaymentClient.start_order()`.
- Route API aktual tidak memanggil engine.
- Desain minimal tidak memaksa route memakai engine penuh.

Status: **PROPOSED**.

### 11.3 Route API `/start`

- `pay_start()` saat ini menghasilkan order lokal dan provider hardcoded.
- Titik paling minimal untuk menyimpan canonical provider adalah di sini:
  sebelum return, lakukan guarded UPDATE pada transaksi.

Status: **PROPOSED**.

### 11.4 Kiosk `PaymentManager`

- Membuat transaksi in-memory, bukan DB `transactions`.
- Tidak bisa dijadikan authority untuk DB webhook/reconciliation.
- Jika kiosk tetap dipakai, perlu sinkronisasi terpisah dengan API DB.

Status: **PID-6 APPROVED** — berlaku untuk self-service dan staff-assisted. Integrasi kiosk existing tetap **NOT VERIFIED**; implementasi TIDAK diizinkan.

---

## 12. Dampak terhadap D1, D2, D3.1, dan 16 skenario D3.2

### D1/D2

- Tidak ada perubahan aturan PAID only from pending.
- Tidak ada entitlement dari closed state.
- Late PAID tetap `LATE_EXCEPTION_AUDIT_ONLY`.
- Audit history tidak dihapus.

Status invariant: **PROPOSED dipertahankan**.

### D3.1

- Urutan `business validation → accepted-only dedup → record → commit → dispatch`
  tidak berubah.
- `payment_events.provider_id` tetap observed audit field.
- `transactions.provider_id` baru adalah expected identity.
- Partial unique index accepted-only tidak diubah.

Status invariant: **PROPOSED dipertahankan**.

### 16 skenario D3.2

| # | Dampak desain |
|---|---|
| 1 | Provider PENDING valid hanya jika observed == expected |
| 2 | PAID transisi hanya jika expected identity valid dan observed cocok |
| 3-5 | EXPIRED/CANCELLED/FAILED mengikuti policy existence + identity gate |
| 6 | TIMEOUT audit-only; provider_id tidak berubah |
| 7 | UNAVAILABLE audit-only; provider_id tidak berubah |
| 8 | UNKNOWN status audit-only |
| 9-11 | Mismatch tetap quarantine; identity mismatch juga audit-only |
| 12 | Order ref mismatch tetap rejected |
| 13 | PAID internal + provider PENDING → no downgrade |
| 14 | Closed + PAID → `LATE_EXCEPTION_AUDIT_ONLY` |
| 15 | Repeat tidak mengubah provider_id |
| 16 | Concurrent guarded UPDATE hanya satu winner; loser conflict audit |

Status: **PROPOSED**.

---

## 13. Test plan yang diperlukan saat implementasi diizinkan

- Migration fresh DB: kolom `provider_id` ada dan NULL.
- Migration existing DB: kolom ditambahkan tanpa wipe; rows lama NULL.
- Repeated migration idempotent.
- Active provider Midtrans: `provider_id='midtrans'`.
- Active provider Xendit: `provider_id='xendit'`.
- Simulation active untuk customer: ditolak / tidak diizinkan menurut PID-2.
- Active provider tidak tersedia: TANPA fallback; terminal behavior sesuai PID-3.
- Guarded UPDATE: second write dengan provider berbeda → conflict.
- Immutability trigger jika disetujui.
- Webhook observed == expected → lanjut validasi.
- Webhook observed != expected → rejected audit-only.
- Webhook expected NULL → `IDENTITY_UNRESOLVED` audit-only.
- Late PAID closed → no dispatch, no entitlement.
- 16 scenario D3.2 + D1/D2 gold + D3.1 focused + full suite dua run.

Status: **PROPOSED**.

---

## 14. Risiko desain

| Risiko | Status | Catatan |
|---|---|---|
| Konfigurasi active provider belum diverifikasi | NOT VERIFIED | PID-2 disetujui, tetapi struktur/field config belum ada di source |
| Active provider berubah saat transaksi berjalan | Dicegah PID-2 + guarded UPDATE | Transaksi lama mempertahankan identity awal |
| Simulation dipakai untuk customer | Dilarang PID-2 | Perlu validasi sebelum order |
| Fallback Simulation mencatat provider salah | Dilarang PID-2/PID-3 | Tidak ada automatic fallback; validasi sebelum order |
| Transaksi lama NULL | VERIFIED | Harus audit-only |
| Webhook observed provider masih `list_providers()[0]` | VERIFIED | Perlu diubah saat implementasi |
| Trigger immutability menambah kompleksitas migration | PROPOSED | Invariant APPROVED (PID-4); mekanisme trigger masih opsi desain |
| Kiosk in-memory tetap terputus dari DB | VERIFIED | PID-6 APPROVED untuk self-service + staff-assisted; integrasi kiosk masih NOT VERIFIED |

---

## 15. Rekomendasi akhir desain

**Rekomendasi teknis:**

1. Tambahkan `transactions.provider_id TEXT` nullable.
2. PID-1 **APPROVED**: canonical `simulation`, `midtrans`, `xendit`.
3. PID-2 **APPROVED**: satu active QRIS provider dari konfigurasi admin; Midtrans/Xendit produksi; Simulation testing only.
4. PID-3 **APPROVED**: TANPA fallback otomatis.
5. PID-4 **APPROVED**: provider identity immutable setelah ditetapkan.
6. PID-5 **APPROVED**: persist atomik saat order dibuat.
7. PID-6 **APPROVED**: self-service dan staff-assisted.
8. PID-7 **APPROVED**: transaksi lama NULL tetap `IDENTITY_UNRESOLVED`, tanpa backfill tebakan.
9. PID-8 **APPROVED**: design gate disetujui; **implementasi TIDAK diizinkan**.

Status rekomendasi: **DESIGN GATE APPROVED — seluruh PID-1 sampai PID-8 APPROVED; implementasi TIDAK diizinkan.**

---

## 16. Status final PID-1 sampai PID-8

| ID | Keputusan | Status final | Catatan |
|---|---|---|---|
| PID-1 | Canonical provider ID | **APPROVED** | `simulation`, `midtrans`, `xendit` |
| PID-2 | Single Active Provider | **APPROVED** | Midtrans/Xendit produksi, Simulation testing only; konfigurasi admin |
| PID-3 | Automatic fallback | **APPROVED** | Tidak ada automatic provider fallback |
| PID-4 | Immutability | **APPROVED** | Provider identity immutable setelah ditetapkan |
| PID-5 | Atomic persistence | **APPROVED** | Dipersisten secara atomik saat order dibuat |
| PID-6 | Scope | **APPROVED** | Berlaku untuk self-service dan staff-assisted |
| PID-7 | Transaksi lama | **APPROVED** | `IDENTITY_UNRESOLVED`, tanpa backfill berdasarkan tebakan |
| PID-8 | Design gate | **APPROVED** | Keputusan menahan implementasi disetujui; izin implementasi TIDAK diberikan |

Seluruh PID-1 sampai PID-8 **APPROVED**.
Keputusan AR-1 sampai AR-7 sebelumnya tetap dipertahankan dan tidak diubah.
**Implementasi masih TIDAK diizinkan.**

**STOP.**
