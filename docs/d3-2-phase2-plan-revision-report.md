# D3.2 PHASE 2 — IMPLEMENTATION PLAN REVISION REPORT

Dokumen ini merangkum temuan audit `REVISION REQUIRED` dan memberikan rencana perbaikan
untuk `docs/d3-2-phase2-provider-identity-plan.md`. Tujuan akhir adalah memberikan
rencana yang layak mendapatkan izin implementasi.

---

## 1. Temuan review dan penyelesaiannya

| No | Temuan kritis | Dampak pada rencana | Penyelesaian |
|----|----------------|---------------------|--------------|
| 1 | `PaymentEngine` sedang menulis ke database | Melanggar prinsip ORM‑free, mengganggu unit test | Pindahkan persistensi ke repository hook / API layer. Engine tetap ORM‑free. |
| 2 | `pay_start()` tidak membaca `active_qris_provider_id` | Order tidak mendapatkan provider yang benar | Perbarui `pay_start()` untuk membaca konfigurasi, memilih provider, memanggil engine, dan menyimpan identitas melalui repository hook. |
| 3 | Single provider aktif tidak terdefinisi dengan jelas | Tidak ada kontrol admin yang konsisten | Tambahkan `system_settings['active_qris_provider_id']`, validasi nilai, hanya admin yang dapat mengubah. |
| 4 | Webhook masih menggunakan `list_providers()[0]` | Identitas webhook tidak konsisten dengan transaksi | Ganti dengan gerbang identity: bandingkan `transactions.provider_id` dengan observasi dari payload. Tetapkan aturan audit‑only untuk NULL / mismatch. |
| 5 | `record_validated_event()` mengisi `provider_id` dari `event.provider` yang tidak selalu canonical | Event webhook bisa memiliki identitas yang salah | Perbarui fungsi menerima `provider_id` canonical, gunakan nilai itu untuk menyimpan `payment_events.provider_id`. |
| 6 | `client.start_order()` memilih provider berdasarkan urutan registry | Mungkin menggunakan provider yang salah | Ubah `client.start_order()` untuk menggunakan provider yang dipilih dari konfigurasi. `OrderResult.provider` selalu canonical. |
| 7 | Test plan tidak mencakup semua skenario penting | Kurang pada coverage keamanan | Tambahkan test untuk end‑to‑end, fail‑closed, immutability, webhook identity gate, concurrency, regression. |

Semua item di atas telah dijadikan bagian wajib (section **2. Wajib diperbaiki**) pada dokumen rencana revisi.

---

## 2. Arsitektur final

Arsitektur final terdiri dari beberapa lapisan:

1. **Konfigurasi admin** – `system_settings['active_qris_provider_id']` menyimpan nilai `''`, `'midtrans'`, atau `'xendit'`.
2. **Payment engine** – `PaymentEngine.create_order()` meneruskan request ke provider aktif, tetapi tidak mengakses database.
3. **Repository hook** – setelah order dibuat, `persist_provider_identity()` mengupdate baris transaksi dengan `provider_id` canonical menggunakan guarded UPDATE.
4. **API layer** – `pay_start()` membaca konfigurasi, memanggil engine, menyimpan identitas, dan mengembalikan response yang sesuai.
5. **Webhook handler** – menerapkan gerbang identity; hanya menerima event yang identitas yang diamati cocok dengan `transactions.provider_id`.
6. **Admin UI** – memungkinkan operator/ admin mengubah provider aktif.

Diagram alur:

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

---

## 3. Daftar file yang akan diubah

| Kategori | File | Jenis perubahan |
|----------|------|-----------------|
| **Database** | `src/database/schema.sql` | Seed default `active_qris_provider_id` |
| | `src/database/database.py` | Perluas migrasi untuk menambahkan seed |
| | `src/database/models.py` | Tidak ada perubahan struktur |
| **Payment engine** | `src/payment_engine/providers.py` | Tambahkan `get_active_provider()`, sesuaikan `available_providers()` |
| | `src/payment_engine/client.py` | `start_order()` menggunakan provider dari konfigurasi |
| | `src/payment_engine/engine.py` | Tanpa perubahan signifikan, tetap ORM‑free |
| | `src/payment_engine/active_provider.py` **(new)** | Helper read/write `active_qris_provider_id` |
| | `src/payment_engine/repository.py` **(new)** | Hook `persist_provider_identity()` dengan guarded UPDATE |
| **API / Payment** | `src/api/payment.py` | `pay_start()` baru, extend webhook handler |
| | `src/api/payment_validation.py` | `record_validated_event()` menerima `provider_id` canonical |
| | `src/api/system.py` | Tambahkan endpoint admin untuk set active provider |
| | `src/api/auth.py` | Tidak ada perubahan struktural |
| **Admin UI** | `src/admin_dashboard/src/pages/Settings.tsx` | UI selector active provider |
| | `src/admin_dashboard/src/api/client.ts` | Tambahkan calls untuk config |
| | `src/admin_dashboard/src/pages/Transactions.tsx` | Opsional reconcile action |
| **Test** | `tests/test_d32_provider_identity.py`, `tests/test_d32_active_provider.py`, `tests/test_d32_provider_identity_flow.py`, `tests/test_d32_repository_identity.py` | Uji kasus baru |

---

## 4. Urutan implementasi

1. **Step 1** – Seed `system_settings['active_qris_provider_id'] = ''` (idempotent migration).
2. **Step 2** – Buat `active_provider.py` (read/write with validation).
3. **Step 3** – Tambahkan `get_active_provider()` di `providers.py`; sesuaikan `available_providers()`.
4. **Step 4** – Ubah `client.start_order()` untuk menggunakan provider dari konfigurasi.
5. **Step 5** – Buat `repository.py` dengan `persist_provider_identity()` (guarded UPDATE).
6. **Step 6** – Pastikan `engine.py` tetap ORM‑free (tidak ada perubahan DB).
7. **Step 7** – Ubah `pay_start()` untuk membaca active provider, memanggil engine, persistensi identitas, mengembalikan canonical ID.
8. **Step 8** – Perbarui `record_validated_event()` untuk menerima `provider_id` canonical.
9. **Step 9** – Ekstensikan webhook handler dengan gerbang identity (bukan `list_providers()[0]`).
10. **Step 10** – Tambahkan endpoint admin untuk set `active_qris_provider_id` (role check).
11. **Step 11** – Update admin UI (Settings, API calls, optional reconcile).
12. **Step 12** – Tambahkan unit/integration test sesuai test plan.
13. **Step 13** – Jalankan full suite, verifikasi tidak ada regresi, kumpulkan bukti.

**Dependency notes**

- Step 2 → Step 3 → Step 4 berurutan.
- Step 5 & 6 bersifat independen dari Step 1, tetapi dibutuhkan oleh Step 7.
- Step 7 bergantung pada Step 4–6 dan repository hook.
- Step 8 & 9 bersifat independen, tetapi keduanya memengaruhi webhook.
- Step 10 memerlukan Step 2.
- Step 11 bergantung pada Step 10.
- Step 12 & 13 melakukan pensiunan setelah implementasi.

---

## 5. Strategi transaksi dan concurrency

### 5.1 Membaca konfigurasi active provider

- `pay_start()` membaca `active_qris_provider_id` dari `system_settings` tepat pada saat order dibuat.
- Selektor DB dilakukan sebagai query satu‑baris; tidak ada transaksi panjang.

### 5.2 Persistensi identitas

- Setelah order berhasil, repository hook `persist_provider_identity()` menjalankan **guarded UPDATE**:
  ```sql
  UPDATE transactions
  SET provider_id = :provider_id,
      provider_transaction_id = :provider_transaction_id,
      updated_at = :updated_at
  WHERE id = :txn_id
    AND (provider_id IS NULL OR provider_id = :provider_id);
  ```
- `rowcount = 1` → write sukses.
- `rowcount = 0` → konflik, tidak di‑overwrite, response HTTP 409.

### 5.3 Concurrency

- Dua order pada transaksi berbeda: masing‑masing menulis baris sendiri, tidak ada benturan.
- Dua request mencoba mengubah `provider_id` yang sama: satu menang (rowcount = 1), yang lain mendapat konflik.
- Webhook tidak mengubah `provider_id` (hanya merekam event dan menerapkan logika bisnis).
- Admin mengubah `active_qris_provider_id` selama order berjalan: nilai dibaca saat order dibuat; transaksi lama tetap memegang `provider_id` asal.

---

## 6. Test plan

### 6.1 Unit tests
- `tests/test_d32_provider_identity.py`
- `tests/test_d32_active_provider.py`
- `tests/test_d32_repository_identity.py`

### 6.2 Integration / end‑to‑end tests
- `pay_start()` dengan `active_qris_provider_id = 'midtrans'`.
- Ganti config menjadi `xendit`, verifikasi bahwa transaksi pertama tetap `midtrans`.
- Konfigurasi kosong → 422.
- Kredensial kurang → 422.
- Webhook identity mismatch → audit‑only.
- Webhook dengan ID cocok → normal processing.

### 6.3 Concurrency tests
- Multi‑process order start.
- Overwrite conflict pada `provider_id`.
- Perubahan config concurrently.

### 6.4 Regression suite
- Jalankan seluruh test Phase 1, D3.1, D3.2 tanpa modifikasi.
- Full suite lulus dua kali.

### 6.5 Webhook reconciliation tests

Tambahkan test plan eksplisit untuk mengonfirmasi perilaku rekonsiliasi setelah gerbang webhook identity.

#### 6.5.1 Webhook dengan provider identity yang unresolved tidak mengubah payment state

- **Skenario:** Webhook diterima dengan `provider_id = NULL` (unresolved).
- **Kondisi awal:** Transaksi dengan `provider_id = NULL` atau `UNRESOLVED` sebelum webhook.
- **Aksi:** Kirim webhook yang mengandung `provider_id = NULL` ke handler webhook.
- **Hasil yang diharapkan:** Status pembayaran tidak berubah; event hanya dicatat sebagai audit‑only; `payment_events.provider_id` diisi dengan canonical ID dari transaksi yang ada (jika sudah ada), atau `NULL` jika tidak ada identitas canonical.
- **Bukti test:** Log webhook yang berisi flag `audit_only: true`; status transaksi tetap `UNRESOLVED`; tidak ada perubahan pada `provider_id` atau `payment_state`.

#### 6.5.2 Webhook dengan provider identity mismatch hanya menghasilkan audit, tanpa efek bisnis

- **Skenario:** Webhook diterima dengan `provider_id` yang berbeda dari `transactions.provider_id` yang disimpan.
- **Kondisi awal:** Transaksi dengan `provider_id` valid (misalnya `'midtrans'`).
- **Aksi:** Kirim webhook yang mengklaim `provider_id = 'xendit'` pada transaksi yang sama.
- **Hasil yang diharapkan:** Transaksi tidak berubah; status tetap sesuai; event dicatat sebagai audit‑only (mismatch); tidak ada dispatch ganda, tidak ada izin ganda.
- **Bukti test:** Log webhook mismatch; `audit_only: true`; tidak ada perubahan pada `provider_id`; log event mencatat `audit_only: true`.

#### 6.5.3 Transaksi dengan provider identity yang valid tetap dapat direkonsiliasi sesuai policy

- **Skenario:** Webhook diterima dengan `provider_id` yang sama dengan `transactions.provider_id` yang valid.
- **Kondisi awal:** Transaksi dengan `provider_id` valid, status belum ditutup (misalnya `PAID` pending).
- **Aksi:** Kirim webhook dengan signature valid dan `provider_id` yang sesuai.
- **Hasil yang diharapkan:** Transaksi dapat direkonsiliasi sesuai policy (misalnya status diselesaikan, entitas draft only). Tidak ada perubahan provider_id.
- **Bukti test:** Upsert event; query transaksi; verifikasi status akhir sesuai dokumen D3.1; `provider_id` tidak berubah.

#### 6.5.4 Rekonsiliasi tidak dapat mengubah immutable `transactions.provider_id`

- **Skenario:** Upaya direkonsiliasi dengan memberikan nilai `provider_id` berbeda.
- **Kondisi awal:** Transaksi dengan `provider_id` telah diset (misalnya `'midtrans'`), `immutable` flag true.
- **Aksi:** Kirim webhook yang berusaha mengubah `provider_id` menjadi `'xendit'`.
- **Hasil yang diharapkan:** `provider_id` tetap `'midtrans'`; transaksi tidak terpengaruh; error atau log audit menunjukkan immutable guard.
- **Bukti test:** Periksa baris transaksi sebelum dan sesudah; `provider_id` unchanged; log menampilkan `immutable: true`.

#### 6.5.5 Tidak ada entitlement ganda, dispatch ganda, atau perubahan status menjadi PAID tanpa validasi yang sah

- **Skenario:** Webhook dengan validasi signature dan provider identity sesuai, tetapi idempotency key tidak unik.
- **Kondisi awal:** Event yang sama dengan idempotency key yang sama telah diproses sebelumnya.
- **Aksi:** Kirim ulang webhook yang sama.
- **Hasil yang diharapkan:** Event diterima, tetapi tidak ada pengulangan entitas, tidak ada dispatch ganda, status tetap sama. Hanya log yang mencatat idempotency.
- **Bukti test:** Log event dengan `duplicate: true`; tidak ada perubahan status transaksi; tidak ada duplikat entitas yang tersimpan.

#### 6.5.6 Regression test RP‑4, RP‑5, RP‑6, dan D3.1 tetap berjalan

- **Skenario:** Jalankan test suite yang mencakup regression test RP‑4, RP‑5, RP‑6, dan D3.1.
- **Kondisi awal:** Seluruh test sebelumnya lulus.
- **Aksi:** Jalankan test-suite baru dan pastikan test tersebut tetap berjalan tanpa modifikasi.
- **Hasil yang diharapkan:** Semua test lulus; tidak ada perubahan pada output.
- **Bukti test:** Log test-suite yang menunjukkan lulus semua test; output identik dengan run sebelumnya.

---

## 7. Acceptance criteria final

1. **Single active provider**
   - `system_settings['active_qris_provider_id']` ∈ {`''`, `'midtrans'`, `'xendit'`}.
   - Admin endpoint memvalidasi dan hanya dapat diakses oleh admin.

2. **Canonical provider ID stored**
   - Setelah `pay_start()` sukses, `transactions.provider_id` berisi canonical ID.
   - `provider_transaction_id` diisi jika ada.
   - Response `pay_start` memuat `provider` sesuai canonical ID.

3. **Immutability**
   - Upaya overwrite memiliki `rowcount = 0` dan tidak di‑commit.
   - `provider_id` pertama kali tetap.

4. **Legacy NULL preserved**
   - Transaksi lama tetap `NULL`.

5. **Fail‑closed**
   - `pay_start()` 422 ketika tidak ada active provider atau provider tidak dikonfigurasi.
   - Simulation hanya di mode test.

6. **Webhook identity gate**
   - NULL / mismatch → audit‑only/rejected.
   - `payment_events.provider_id` diisi canonical ID.

7. **Regression**
   - Test Phase 1, D3.1, D3.2 lulus.
   - Full suite lulus dua kali.

8. **No live/network**
   - Tidak ada koneksi ke Midtrans/Xendit.

9. **Admin UI**
   - Admin dapat mengubah provider; non‑admin tidak.

10. **No implementation license granted**
   - Dokumen ini masih rencana; izin implementasi belum diberikan.

---

## 8. Verdict

```text
READY FOR IMPLEMENTATION APPROVAL
```

---

*Dokumen ini diselesaikan dan menunggu persetujuan Idun.*
