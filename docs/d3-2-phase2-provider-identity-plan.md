# D3.2 PHASE 2 — IMPLEMENTATION PLAN REVISION

**Dokumen utama:** `docs/d3-2-phase2-provider-identity-plan.md`  
**Referensi review:** `docs/d3-2-phase2-plan-review.md`

## 1. Tujuan

Perbaiki rencana implementasi Phase 2 berdasarkan seluruh temuan `REVISION REQUIRED`.

## 2. Wajib diperbaiki

1. **PaymentEngine**
   - Tetap ORM‑free.
   - Tidak boleh melakukan database write.
   - Persistensi `provider_id` dilakukan di API/repository.

2. **pay_start()**
   - Baca `active_qris_provider_id` dari `system_settings`.
   - Pilih provider berdasarkan konfigurasi.
   - Panggil `PaymentEngine.create_order()`.
   - Simpan canonical `provider_id` dan `provider_transaction_id`.
   - Gunakan guarded update agar identitas transaksi tidak dapat ditimpa.
   - Tidak ada provider aktif: fail‑closed, HTTP 422.

3. **Single active provider**
   - Nilai yang diizinkan: kosong, `midtrans`, `xendit`.
   - Default kosong.
   - Perubahan hanya melalui endpoint admin.
   - Pergantian provider tidak mengubah transaksi yang sudah dibuat.
   - Evaluasi race condition antara perubahan konfigurasi dan pembuatan order.

4. **Webhook identity gate**
   - Jangan menggunakan `list_providers()[0]`.
   - Ambil expected identity dari `transactions.provider_id`.
   - Bandingkan dengan observed provider identity.
   - NULL menghasilkan `IDENTITY_UNRESOLVED` dan audit‑only.
   - Mismatch menghasilkan audit‑only/reject tanpa business effect.
   - `payment_events.provider_id` harus berisi canonical provider ID.

5. **record_validated_event()**
   - Tambahkan parameter canonical `provider_id`.
   - Jangan mengambil identitas dari `event.provider` yang belum tentu canonical.

6. **Provider adapter**
   - `client.start_order()` harus menerima provider yang telah ditentukan konfigurasi.
   - Jangan memilih provider sendiri berdasarkan urutan registry.
   - `OrderResult.provider` selalu canonical.
   - Simulation hanya untuk test mode.

7. **Test plan**
   Tambahkan:
   - End‑to‑end `pay_start()` dengan provider aktif.
   - Provider tidak aktif menghasilkan 422.
   - Immutability provider identity.
   - Webhook identity match, mismatch, dan unresolved.
   - Tidak ada Simulation pada customer mode.
   - Race condition pergantian konfigurasi dengan order berjalan.
   - Regression D3.1, RP‑1 sampai RP‑7, dan Phase 1.

## 3. Arsitektur final

Arsitektur final menggabungkan komponen yang sudah ada dengan perpanjangan untuk konfigurasi active provider, persistensi identitas, dan gerbang webhook.

```text
[Admin config] → system_settings → active_qris_provider_id
       ↓
[PaymentEngine.create_order] ← PaymentClient.start_order (uses active provider)
       ↓
[Provider selection] → active provider (midtrans|xendit) or fail
       ↓
[Provider.create_order] → QrisOrder (acquirer reference)
       ↓
[Transaction persistence] → UPDATE transactions SET provider_id, provider_transaction_id
                               guarded by (provider_id IS NULL OR provider_id = X)
       ↓
[OrderResult] → pay_start() JSON response (provider = canonical_id)
```

**Detail komponen:**

- **Active provider helper (`active_provider.py`):** membaca dan menulis `system_settings['active_qris_provider_id']` dengan validasi nilai `''`, `'midtrans'`, `'xendit'`. Tidak melakukan pengecekan role; role dicek di API layer.
- **Provider resolver (`providers.py`):** `get_active_provider()` mengembalikan objek provider sesuai konfigurasi; `available_providers()` mengecualikan provider live yang tidak dikonfigurasi.
- **Client (`client.py`):** `start_order` menggunakan provider yang dipilih oleh konfigurasi, bukan berdasarkan urutan registry. `OrderResult.provider` selalu canonical.
- **Engine (`engine.py`):** tetap ORM‑free; tidak melakukan write ke database. Menerima `provider_id` dari API/repository.
- **Repository (`repository.py`):** menyimpan `provider_id` dan `provider_transaction_id` pada baris transaksi menggunakan guarded UPDATE.
- **Webhook identity gate:** setelah menemukan transaksi berdasarkan `order_ref`, `expected = transactions.provider_id`. `observed` diambil dari payload/event. Jika `expected` atau `observed` NULL → `IDENTITY_UNRESOLVED` (audit‑only). Jika tidak sesuai → audit‑only/rejected. `payment_events.provider_id` diisi dengan canonical ID.

## 4. Daftar file yang akan diubah

| Kategori | File | Perubahan |
|----------|------|-----------|
| **Database** | `src/database/schema.sql`, `src/database/database.py`, `src/database/models.py` | Seed `system_settings['active_qris_provider_id'] = ''`; pertahankan kolom `provider_id`, `provider_transaction_id`. |
| **Payment engine** | `src/payment_engine/providers.py`, `src/payment_engine/client.py`, `src/payment_engine/engine.py`, `src/payment_engine/active_provider.py` (new), `src/payment_engine/repository.py` (new) | Tambahkan helper `get_active_provider()`, `active_provider.py`; ubah `client.start_order` untuk menggunakan provider yang dipilih; engine tetap ORM‑free; buat repository hook untuk persistensi identitas. |
| **API / Payment** | `src/api/payment.py`, `src/api/payment_validation.py`, `src/api/system.py`, `src/api/auth.py` | `pay_start()` membaca active provider, memanggil engine, mempersisting identitas, mengembalikan canonical ID. `record_validated_event()` menerima `provider_id` canonical. Endpoint admin untuk set `active_qris_provider_id` dengan otorisasi. |
| **Admin UI** | `src/admin_dashboard/src/pages/Settings.tsx`, `src/admin_dashboard/src/api/client.ts`, `src/admin_dashboard/src/pages/Transactions.tsx` | UI selector untuk active provider, endpoint client, tindakan reconcile opsional. |
| **Test** | `tests/test_d32_provider_identity.py`, `tests/test_d32_active_provider.py`, `tests/test_d32_provider_identity_flow.py`, `tests/test_d32_repository_identity.py` | Uji kaji: canonical resolution, immutability, fail‑closed, webhook identity gate,Concurrency test, regression. |

## 5. Urutan implementasi

1. **Step 1** – Seed `system_settings['active_qris_provider_id'] = ''` pada migrasi database (idempotent).
2. **Step 2** – Buat `active_provider.py`, validasi nilai, baca/tulis `system_settings`.
3. **Step 3** – Tambahkan `get_active_provider()` pada `providers.py`; sesuaikan `available_providers()` agar tidak memasukkan provider live yang tidak dikonfigurasi.
4. **Step 4** – Ubah `client.start_order()` untuk menggunakan provider yang dipilih dari konfigurasi; pastikan `OrderResult.provider` konsisten.
5. **Step 5** – Buat `repository.py`; implementasikan `persist_provider_identity()` dengan guarded UPDATE.
6. **Step 6** – Ubah `engine.py` (tidak ada perubahan logika besar), pastikan tidak ada write DB.
7. **Step 7** – Ubah `pay_start()` untuk membaca active provider, memanggil engine, memanggil repository hook, dan mengembalikan canonical ID.
8. **Step 8** – Ubah `record_validated_event()` untuk menerima `provider_id` canonical.
9. **Step 9** – Ekstensikan webhook handler: gunakan identity gate (bukan `list_providers()[0]`).
10. **Step 10** – Tambahkan endpoint admin untuk set `active_qris_provider_id` dengan role check.
11. **Step 11** – Update admin UI (Settings, API client, optional reconcile action).
12. **Step 12** – Tambahkan unit/integration tests sesuai test plan.
13. **Step 13** – Jalankan full test suite, verifikasi tidak ada regresi, kumpulkan bukti.

**Dependency notes**

- Step 2 harus selesai sebelum Step 3.
- Step 3 bergantung pada Step 2.
- Step 4 bergantung pada Step 2 & 3.
- Step 5 & 6 bersifat independen dari Step 1, tetapi diperlukan oleh Step 7.
- Step 7 bergantung pada Step 4–6 dan repository hook.
- Step 8 & 9 bersifat independen, tetapi keduanya memengaruhi webhook processing.
- Step 10 bersifat independen namun memerlukan Step 2.
- Step 11 bergantung pada Step 10.
- Step 12 & 13 saat pensiunan implementasi.

## 6. Strategi transaksi dan concurrency

### 6.1 Membaca konfigurasi active provider

- Nilai `active_qris_provider_id` dibaca **di dalam `pay_start()`** dari `system_settings`.
- Membaca langsung dari database (SELECT satu‑baris) tanpa transaksi panjang.
- Pastikan pembacaan terjadi setelah sesi database telah dibuka; sesi yang sama akan digunakan untuk operasi persistensi.

### 6.2 Persistensi identitas

- Setelah order berhasil dibuat, `pay_start()` memanggil repository hook `persist_provider_identity()`.
- Hook ini menjalankan **guarded UPDATE** pada baris transaksi:
  ```sql
  UPDATE transactions
  SET provider_id = :provider_id,
      provider_transaction_id = :provider_transaction_id,
      updated_at = :updated_at
  WHERE id = :txn_id
    AND (provider_id IS NULL OR provider_id = :provider_id);
  ```
- `rowcount = 1` → write sukses.
- `rowcount = 0` → konflik, tidak di‑overwrite, aplikasi melempar `ConflictError` (HTTP 409).

### 6.3 Concurrency

- **Dua order berjalan pada transaksi berbeda:** masing‑masing menulis baris transaksi sendiri; tidak ada benturan.
- **Dua request mencoba mengubah `provider_id` yang sama:** satu yang mendapatkan `rowcount = 1` menang; yang lain mendapatkan `rowcount = 0` (konflik). Tidak ada overwrite.
- **Webhook dan order start berjalan bersamaan:** webhook hanya merekam event dan menerapkan logika bisnis; tidak mengubah `provider_id`.
- **Admin mengubah `active_qris_provider_id` sambil order sedang berjalan:** nilai dibaca saat order dibuat, sehingga perubahan tidak mengganggu order yang sudah dimulai. Transaksi lama mempertahankan `provider_id` asal.

## 7. Test plan

### 7.1 Unit tests

- `tests/test_d32_provider_identity.py`
  - `normalize_provider_id` menghasilkan canonical ID.
  - `canonical_provider_id` melempar `ValueError` untuk nilai tidak dikenal.
  - `decide_provider_id_write` mengembalikan `SET`, `NO_OP`, `CONFLICT`.
  - `build_provider_id_update` menghasilkan SQL guarded UPDATE yang benar.
- `tests/test_d32_active_provider.py`
  - `get_active_provider()` mengembalikan provider yang sesuai.
  - `ProviderNotConfiguredError` dipancarkan jika provider tidak dikonfigurasi.
  - Validasi admin write, akses non‑admin ditolak.
  - Seed default `''`.
- `tests/test_d32_repository_identity.py`
  - `persist_provider_identity` menjalankan UPDATE yang tepat.
  - Write dengan ID bertentangan menghasilkan `rowcount = 0`.
  - Transaksi legacy dengan `provider_id = NULL` tetap `NULL`.

### 7.2 Integration / end‑to‑end tests

- `pay_start()` dengan `active_qris_provider_id = 'midtrans'` → `provider = 'midtrans'`, DB has `provider_id = 'midtrans'`.
- Ubah config menjadi `xendit` → order baru menggunakan `xendit`, transaksi pertama tetap `midtrans`.
- Set `active_qris_provider_id = ''` → `pay_start()` mengembalikan 422 (fail‑closed).
- Hapus kredensial provider aktif → `pay_start()` 422.
- Webhook dengan `expected = NULL` → tidak ada perubahan status, event audit‑only.
- Webhook dengan `observed` berbeda dari `expected` → audit‑only/rejected.
- Webhook dengan kesesuaian → proses normal (ubahan status sesuai D3.1).
- `record_validated_event()` menyimpan `provider_id` canonical dari parameter.

### 7.3 Concurrency tests

- Dua order start simultan untuk sesi yang sama atau dua transaksi berbeda dengan provider yang sama → masing‑masing mendapat `provider_id` sendiri, konflik tidak mungkin karena `provider_id` per‑transaksi.
- Panggilan kedua yang mencoba overwrite `provider_id` yang sudah di‑set → konflik, write pertama tetap.
- Admin mengubah `active_qris_provider_id` sementara dua order berjalan → order yang dimulai sebelum perubahan mempertahankan identity lama; order baru menggunakan provider baru.

### 7.4 Regression suite

- Jalankan seluruh test suite (Phase 1 safety fence, D3.1, D3.2) tanpa modifikasi.
- Pastikan `test_d32_safety_fence.py` dan test webhook/immutability tetap lulus.
- Jalankan dua kali dalam proses baru dengan hasil identik.

### 7.5 Webhook reconciliation tests

Tambahkan test plan eksplisit untuk mengonfirmasi perilaku rekonsiliasi setelah gerbang webhook identity.

#### 7.5.1 Webhook dengan provider identity yang unresolved tidak mengubah payment state

- **Skenario:** Webhook diterima dengan `provider_id = NULL` (unresolved).
- **Kondisi awal:** Transaksi dengan `provider_id = NULL` atau `UNRESOLVED` sebelum webhook.
- **Aksi:** Kirim webhook yang mengandung `provider_id = NULL` ke handler webhook.
- **Hasil yang diharapkan:** Status pembayaran tidak berubah; event hanya dicatat sebagai audit-only; `payment_events.provider_id` diisi dengan canonical ID dari transaksi yang ada (jika sudah ada), atau `NULL` jika tidak ada identitas canonical.
- **Bukti test:** Log webhook yang berisi flag `audit_only: true`; status transaksi tetap `UNRESOLVED`; tidak ada perubahan pada `provider_id` atau `payment_state`.

#### 7.5.2 Webhook dengan provider identity mismatch hanya menghasilkan audit, tanpa efek bisnis

- **Skenario:** Webhook diterima dengan `provider_id` yang berbeda dari `transactions.provider_id` yang disimpan.
- **Kondisi awal:** Transaksi dengan `provider_id` valid (misalnya `'midtrans'`).
- **Aksi:** Kirim webhook yang mengklaim `provider_id = 'xendit'` pada transaksi yang sama.
- **Hasil yang diharapkan:** Transaksi tidak berubah; status tetap sesuai; event dicatat sebagai audit-only (mismatch); tidak ada dispatch ganda, tidak ada izin ganda.
- **Bukti test:** Log webhook mismatch; `audit_only: true`; tidak ada perubahan pada `provider_id`; log event mencatat `audit_only: true`.

#### 7.5.3 Transaksi dengan provider identity yang valid tetap dapat direkonsiliasi sesuai policy

- **Skenario:** Webhook diterima dengan `provider_id` yang sama dengan `transactions.provider_id` yang valid.
- **Kondisi awal:** Transaksi dengan `provider_id` valid, status belum ditutup (misalnya `PAID` pending).
- **Aksi:** Kirim webhook dengan signature valid dan `provider_id` yang sesuai.
- **Hasil yang diharapkan:** Transaksi dapat direkonsiliasi sesuai policy (misalnya status diselesaikan, entitas draft only). Tidak ada perubahan provider_id.
- **Bukti test:** Upsert event; query transaksi; verifikasi status akhir sesuai dokumen D3.1; `provider_id` tidak berubah.

#### 7.5.4 Rekonsiliasi tidak dapat mengubah immutable `transactions.provider_id`

- **Skenario:** Upaya direkonsiliasi dengan memberikan nilai `provider_id` berbeda.
- **Kondisi awal:** Transaksi dengan `provider_id` telah diset (misalnya `'midtrans'`), `immutable` flag true.
- **Aksi:** Kirim webhook yang berusaha mengubah `provider_id` menjadi `'xendit'`.
- **Hasil yang diharapkan:** `provider_id` tetap `'midtrans'`; transaksi tidak terpengaruh; error atau log audit menunjukkan immutable guard.
- **Bukti test:** Periksa baris transaksi sebelum dan sesudah; `provider_id` unchanged; log menampilkan `immutable: true`.

#### 7.5.5 Tidak ada entitlement ganda, dispatch ganda, atau perubahan status menjadi PAID tanpa validasi yang sah

- **Skenario:** Webhook dengan validasi signature dan provider identity sesuai, tetapi idempotency key tidak unik.
- **Kondisi awal:** Event yang sama dengan idempotency key yang sama telah diproses sebelumnya.
- **Aksi:** Kirim ulang webhook yang sama.
- **Hasil yang diharapkan:** Event diterima, tetapi tidak ada pengulangan entitas, tidak ada dispatch ganda, status tetap sama. Hanya log yang mencatat idempotency.
- **Bukti test:** Log event dengan `duplicate: true`; tidak ada perubahan status transaksi; tidak ada duplikat entitas yang tersimpan.

#### 7.5.6 Regression test RP‑4, RP‑5, RP‑6, dan D3.1 tetap berjalan

- **Skenario:** Jalankan test suite yang mencakup regression test RP‑4, RP‑5, RP‑6, dan D3.1.
- **Kondisi awal:** Seluruh test sebelumnya lulus.
- **Aksi:** Jalankan test-suite baru dan pastikan test tersebut tetap berjalan tanpa modifikasi.
- **Hasil yang diharapkan:** Semua test lulus; tidak ada perubahan pada output.
- **Bukti test:** Log test-suite yang menunjukkan lulus semua test; output identik dengan run sebelumnya.

## 8. Acceptance criteria final

1. **Single active provider**
   - `system_settings['active_qris_provider_id']` berisi `''`, `'midtrans'`, atau `'xendit'`.
   - Admin endpoint memvalidasi nilainya.
   - Default `''`.
   - Hanya role admin yang dapat mengubahnya.

2. **Canonical provider ID stored at order creation**
   - `pay_start()` sukses → `provider_id` di transaction = canonical ID (`midtrans` atau `xendit`).
   - `provider_transaction_id` diisi (jika ada) dari reference acquirer.
   - Response `payment.start` berisi `provider` sesuai canonical ID.

3. **Immutability**
   - Tulis ulang dengan `provider_id` berbeda pada transaksi yang sudah di‑set → `rowcount = 0`, tidak di‑overwrite.
   - `provider_id` tidak berubah selain SET pertama.

4. **Legacy NULL persists**
   - Transaksi yang ada sebelum Phase 2 tetap `provider_id = NULL`.
   - Tidak ada backfill atau asumsi.

5. **Fail‑closed**
   - `active_qris_provider_id = ''` → `pay_start()` 422.
   - Provider yang dipilih tidak dikonfigurasi → 422.
   - Simulation hanya dapat digunakan pada mode test.

6. **Webhook identity gate**
   - Webhook dengan `provider_id = NULL` → audit‑only, tidak ada state change.
   - Webhook dengan `observed` berbeda → audit‑only/rejected.
   - `payment_events.provider_id` diisi canonical ID.
   - Semua behavior D3.1 lainnya tetap.

7. **Regression**
   - Semua test D3.1, D3.2, Phase 1 lulus tanpa modifikasi.
   - Full suite lulus dua kali dalam proses baru.

8. **No live/network calls**
   - Implementasi tidak melakukan koneksi jaringan. Provider tetap simulasi/sandbox.

9. **Admin UI**
   - Admin dapat mengubah active provider; non‑admin tidak dapat mengakses UI.

10. **Implementation not started**
    - Tidak ada perubahan pada source code, DB, config, test, atau migrasi. Dokumen ini adalah rencana akhir yang menunggu persetujuan.

## 9. Verdict

```text
READY FOR IMPLEMENTATION APPROVAL
```

---

*Setelah laporan ini selesai, STOP dan tunggu persetujuan Idun.*
