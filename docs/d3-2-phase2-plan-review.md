# D3.2 PHASE 2 — REVIEW DARI RENCANA IMPLEMENTASI PROVIDER CREATION & IDENTITY PERSISTENCE

**Dokumen ini adalah hasil audit read‑only** terhadap `docs/d3-2-phase2-provider-identity-plan.md`.  
Tujuan: menilai kelayakan rencana sebelum diberikan izin implementasi.

Ketika memeriksa, kita tak mengubah satu baris kode, konfigurasi, database, test, atau migrasi.  
Hanya membaca file yang ada dan mencatat kesesuaian rencana dengan realita kode saat ini.

---

## 1. Ringkasan

Rencana yang diaudit (ditulis sebelumnya) memiliki kerangka yang cukup jelas:
- Posisi `provider_id` sebagai identitas canonical (`simulation`, `midtrans`, `xendit`)
- Penyimpanan identitas pada transaksi saat order dibuat
- Aktifasi single‑provider melalui `system_settings.active_qris_provider_id`
- Pemblokiran penulisan ulang (`provider_id` immutable)
- Gerbang webhook yang membandingkan identitas yang diamati dengan yang diperlukan

Namun, pada pemeriksaan kode nyata terdapat beberapa titik yang **kurang sesuai** atau **tidak sepenuhnya dijelaskan** dalam rencana. Beberapa dari poin‑poin ini berpotensi mengganggu implementasi yang akan direncanakan. Kami menandai poin‑poin **kritis** yang harus diperbaiki sebelum izin implementasi diberikan.

---

## 2. Temuan Kritis

### 2.1 Engine tidak boleh bertanggung jawab atas write ke database

**Temuan**  
Rencana menyebutkan (Step 5) bahwa `PaymentEngine.create_order()` akan “persist provider identity via a short DB transaction (using `updates_provider_id()` helper or repository hook)”. Namun, pada implementasi yang ada, `PaymentEngine` secara sengaja *ORM‑free* dan hanya berisi logika bisnis. Ia tidak memiliki akses database.

**Dampak**  
Jika langkah ini diterapkan, `PaymentEngine.create_order()` akan langsung mengakses database, yang bertentangan dengan desain `engine` yang memisahkan *business logic* dari *persistence*. Hal ini akan membuat pengujian unit *engine* sulit dan merusak prinsip pemisahan layanan.

**Rekomendasi**  
Pindahkan logika persistensi ke lapisan *API* (`src/api/payment.py`) atau tambahkan *repository hook* yang dipanggil setelah `engine.create_order()` berhasil. Engine tetap ORM‑free, sedangkan *API* yang memiliki akses database akan memanggil hook `persist_provider_identity(txn_id, provider_id, provider_transaction_id, updated_at)`.

---

### 2.2 `pay_start()` tidak membaca `active_qris_provider_id` saat ini

**Temuan**  
Pada kode yang ada (`src/api/payment.py`), `pay_start()` saat ini tidak mengakses `system_settings` dan mengembalikan `provider="qris"` secara hardcoded. Rencana menghendaki perubahan `pay_start()` untuk membaca `active_qris_provider_id`, memanggil `engine.create_order()`, lalu menyimpan `provider_id` ke dalam transaksi. Namun, alur yang ada tidak memiliki kode untuk membaca konfigurasi tersebut atau menghubungkannya ke *engine*.

**Dampak**  
Tanpa penyesuaian, perubahan yang direncanakan tidak akan berfungsi. Penyesuaian harus mencakup:
1. membaca `active_qris_provider_id` dari `system_settings` (melalui sesi database),
2. memilih provider yang sesuai (midtrans atau xendit) berdasarkan nilai tersebut,
3. memanggil `engine.create_order()` dengan metode yang sesuai,
4. menyimpan `provider_id` dan `provider_transaction_id` ke dalam transaksi hasil order.

**Rekomendasi**  
Perbarui `pay_start()` sesuai alur berikut:
- Dapatkan sesi database.
- Baca `active_qris_provider_id`; jika kosong atau bukan `'midtrans'`/`'xendit'`, lempar **422** “No active provider configured” (fail‑closed).
- Dapatkan transaksi (payment) yang terkait dengan session.
- Tentukan penyedia (provider) berdasarkan konfigurasi (misalnya: `provider_name = 'midtrans' if active_qris_provider_id == 'midtrans' else 'xendit'`).
- Panggil `engine.create_order(...)` dengan `payment_method` yang sesuai (jika dibutuhkan, kembangkan pemetaan method yang masih digunakan untuk kompatibilitas).
- Simpan `provider_id` (canonical) dan `provider_transaction_id` (jika ada) menggunakan *guarded UPDATE* yang memodelkan `build_provider_id_update` (atau repository hook).
- Kembalikan `StartPayOut` dengan `provider` yang berisi canonical ID (`'midtrans'` atau `'xendit'`).

---

### 2.3 Gerbang webhook tidak terintegrasi ke handler webhook yang ada

**Temuan**  
Handler webhook (`src/api/payment.py`, endpoint `POST /webhook`) saat ini menggunakan `provider = list_providers()[0]` (simulasi) untuk verifikasi tanda tangan dan *parse* payload. Ia tidak memeriksa `transactions.provider_id` yang sudah disimpan sebelumnya. Rencana menghendaki gerbang berikut:

```
expected = transactions.provider_id (canonical)
observed = provider identity dari adapter / event payload
if expected == NULL → IDENTITY_UNRESOLVED → audit‑only
if observed == NULL → IDENTITY_UNRESOLVED → audit‑only
if observed != expected → PROVIDER_IDENTITY_MISMATCH → audit‑only / rejected
```

**Dampak**  
Tanpa penyesuaian, webhook untuk transaksi yang memiliki `provider_id` yang sudah disimpan akan tetap diolah berdasarkan *provider* simulasi, bukan provider yang benar. Hal ini akan menyebabkan ketidaksesuaian identitas dan kemungkinan penggunaan provider yang salah.

**Rekomendasi**  
Ubah alur webhook:
1. Lokasi transaksi berdasarkan `order_ref` (sudah ada `(1)` di kode).
2. Ambil `provider_id` yang disimpan dari transaksi (`transactions.provider_id`).
3. Tentukan `observed_provider_id` dari payload webhook. Jika payload tidak menyediakan field `provider`, gunakan `provider_id` yang disimpan, dan lakukan pemeriksaan apakah keduanya cocok.
4. Terapkan gerbang:
   - Jika `expected` (tercapai dari transaksi) `NULL` → tidak ada perubahan status, catatan audit‑only.
   - Jika `observed` `NULL` → serupa dengan di atas.
   - Jika `observed != expected` → terima sebagai audit‑only / *rejected*, tidak mengubah status transaksi atau *dispatch*.
5. Pastikan `payment_events.provider_id` diisi sesuai *provider* yang sebenarnya (canonical ID) saat menulis event, bukan nilai kosong atau nama adapter.

---

### 2.4 Rencana tidak menentukan mulusnya integrasi `engine.create_order()` dengan pemilihan provider

**Temuan**  
`PaymentEngine.create_order()` saat ini memanggil `client.start_order(...)` dengan parameter `method`. `method` digunakan untuk memetakkan ke provider tertentu berdasarkan nama (misalnya `"Simulation (offline sandbox)"`). Rencana menghendaki `client.start_order()` untuk memilih provider aktif (`midtrans` atau `xendit`) berdasarkan konfigurasi, serta mengembalikan `OrderResult.provider` sebagai canonical ID.

**Dampak**  
Perubahan besar pada logika pemetaaan *method* → *provider* dapat merusak alur yang ada. Selain itu, `client.start_order()` juga memanggil `_place_order()` yang menentukan provider berdasarkan `method.name`. Rencana harus memberikan kepastian bagaimana parameter `method` akan digunakan setelah integrasi aktif yang dipicu **aktif provider** (apakah masih digunakan, dikembalikan, atau diabaikan).

**Rekomendasi**  
- Tetapkan bahwa `method` (misalnya `"qris"` atau `"gateway"`) akan tetap diterima untuk kompatibilitas, tetapi **tidak lagi** digunakan untuk memilih provider.
- **Provider yang dipakai** adalah yang dipilih dari konfigurasi `active_qris_provider_id` (lihat 2.1).
- `OrderResult.provider` harus selalu berisi canonical ID (`'midtrans'` atau `'xendit'`).
- Jika terjadi perubahan konfigurasi (`active_qris_provider_id`) **setelah** order dimulai, order yang sedang berlangsung **tidak** dipengaruhi; konfigurasi dibaca saat order dibuat.

---

### 2.5 Tampaknya tidak ada partisipasi klien/konfigurasi yang membaca `active_qris_provider_id`

**Temuan**  
Rencana menghendaki `get_active_provider()` yang membaca `active_qris_provider_id` dari konfigurasi. Namun, *config* yang dimaksud (`app_core.config.Config`) saat ini menggunakan `payment_settings` dari file `config.json`. Tidak ada kunci `active_qris_provider_id` di sana, dan kunci tersebut **tidak** disimpan dalam `system_settings` yang dibaca oleh `get_active_provider()`.

**Dampak**  
Rencana tidak konsisten mengenai sumber konfigurasi. Apakah `active_qris_provider_id` akan dibaca dari file `config/config.json` atau dari tabel `system_settings`? Skema yang sesuai adalah: **simpan** di `system_settings` (seperti yang direncanakan), **baca** dari tabel `system_settings` dalam level *API* atau *repository*, bukan dari file konfigurasi.

**Rekomendasi**  
- Pastikan pembacaan `active_qris_provider_id` dilakukan melalui akses database (satu baris `SELECT` dari `system_settings`).
- Tambahkan pemeriksaan **admin‑only** pada endpoint yang menulis nilai tersebut (seperti yang telah ada di endpoint `/api/settings`, `require_admin` sudah ada).
- Jangan membaca `active_qris_provider_id` dari `config.json` atau `app_core.config.Config`.

---

## 3. Temuan Mayor

### 3.1 Tidak jelas batasan `available_providers()` terhadap provider yang tidak dikonfigurasi

**Temuan**  
Mekanisme `available_providers()` saat ini menggunakan `p.is_configured` untuk **LiveProvider**. Untuk `SimulationProvider`, hanya dimasukkan jika `is_simulation_allowed()` bernilai True. Rencana menghendaki `available_providers()` untuk **mengecualikan provider live yang tidak terkonfigurasi**. Kode yang ada sudah melakukan hal ini secara default. Namun, rencana secara eksplisit menyebut hal ini, yang mengindikasikan kebutuhan untuk memastikan konsistensi.

**Rekomendasi**  
Selidiki kode `providers.py` agar memastikan `available_providers()` **tidak** akan menghapus `SimulationProvider` kecuali dalam *test mode*. Jika hal tersebut **sudah** dilakukan, tambahkan satu *unit test* untuk demonstrasi perilaku.

---

### 3.2 Daftar file yang harus dimodifikasi tidak mencakup `api/payment_validation.py`

**Temuan**  
`record_validated_event()` di `src/api/payment_validation.py` mengisi `provider_id` dari `event.provider` atau payload. Artinya, hingga saat ini `event.provider` **tidak pernah** diisi oleh provider saat ini (cloud atau simulation). Rencana baru akan memerlukan `payment_events.provider_id` yang benar. Kode ini harus dimodifikasi untuk mengambil `provider_id` dari konteks (misalnya: provider yang mengirim event) dan menyimpannya sebagai canonical ID.

**Rekomendasi**  
Perbarui `record_validated_event()`:
- Gunakan parameter tambahan `provider_id` (canonical) yang diberikan oleh *webhook handler* atau *engine*.
- Simpan nilai tersebut ke dalam kolom `provider_id` dari `payment_events`.
- Hapus atau jelaskan bagaimana `event.provider` diisi, karena saat ini dia kosong atau `None`.

---

### 3.3 Uji coba konkurensi (concurrency) tidak cukup detail

**Temuan**  
Rencana menyebutkan test konkurensi untuk dua order yang dimulai bersamaan. Namun, tidak menjelaskan bagaimana **gabungan dengan perubahan konfigurasi** (`active_qris_provider_id`) berjalan di antara waktu yang bersamaan. Misalnya, jika admin mengubah setting selama dua request order berjalan secara bersamaan, hasil apa yang diharapkan?

**Rekomendasi**  
Tambahkan test:
- Dua request order dimulai bersamaan dengan konfigurasi yang sama.
- Admin mengubah `active_qris_provider_id` secara bersamaan dengan order yang sedang berjalan; pastikan bahwa perubahan tersebut tidak mempengaruhi transaksi yang sudah dimulai.
- Verifikasi bahwa *guard update* pada `provider_id` benar-benar melindungi terhadap overwrite dari transaksi lain (uji dengan sekumpulan transaksi).

---

## 4. Temuan Minor

### 4.1 Penamaan `active_qris_provider_id`

**Temuan**  
Nama kunci (`key`) `active_qris_provider_id` tidak sesuai dengan konvensi yang digunakan di `system_settings` saat ini, yang menggunakan `default_language`, `kiosk_mode`, dll. Namun, ini adalah item **minor** dan dapat diterima dengan dokumentasi yang jelas.

### 4.2 Validasi izin admin pada helper `active_provider.py`

**Temuan**  
Rencana menyebutkan bahwa helper `active_provider.py` harus “validate admin write”. Sebaiknya validasi *role* dilakukan di **endpoint** (melalui `require_admin`), bukan di helper. Helper sebaiknya hanya melakukan **baca/tulis** nilai ke database.

### 4.3 Uji coba rekonsiliasi (reconciliation) tidak disebutkan

**Temuan**  
Rencana ini fokus pada *provider creation* dan *identity persistence*, tetapi tidak secara eksplisit menguji bagaimana webhook yang **identitasnya sesuai** atau **identitas yang salah** memengaruhi proses *reconciliation* yang ada. Walaupun ini bukan kebutuhan utama untuk fase ini, dokumentasi test yang lebih lengkap akan memperkuat keamanan.

### 4.4 Dokumentasi mengenai perilaku *simulation* yang tidak dipakai

**Temuan**  
Rencana menyebutkan bahwa `SimulationProvider` hanya dapat digunakan dalam mode `PAYMENT_TEST_MODE=1` atau `payment.mode="test"`. Kode yang ada sudah memiliki pengecekan tersebut. Namun, rencana belum memastikan bahwa **penggunaan provider aktif** (`midtrans`/`xendit`) dilewati saat mode **customer**. Penambahan satu *test* yang memverifikasi **tidak ada** pemanggilan penyedia simulasi di mode normal sangat disarankan.

---

## 5. Ketidaksesuaian Arsitektur

| Poin | Rencana | Kode / Desain Saat Ini | Keterangan |
|------|---------|------------------------|------------|
| **2.1** | `PaymentEngine.create_order()` untuk persistensi DB | `engine` ORM‑free, tidak mengakses DB | Perlu pemisahan tugas; *persistence* diletakkan di *API* atau *repository* |
| **2.2** | `pay_start()` membaca konfigurasi & memanggil engine | Saat ini `pay_start()` tidak membaca DB untuk konfigurasi, menggunakan placeholder | Perlu kode baru untuk membaca `active_qris_provider_id`, memanggil engine, dan menyimpan `provider_id` |
| **2.3** | Gerbang webhook | Handler saat ini menggunakan `list_providers()[0]` (simulation) | Perlu logika untuk membandingkan `transactions.provider_id` dengan *observed* yang berasal dari payload/webhook |
| **2.4** | `client.start_order()` memilih provider aktif | Saat ini `client.start_order()` memetakkan `method` ke provider berdasarkan nama | Rencana harus menentukan bahwa `method` tidak lagi dipakai untuk pemilihan provider |
| **2.5** | `get_active_provider()` membaca dari `config` | *Config* (`app_core.config`) tidak memiliki key ini; `system_settings` memiliki key `active_qris_provider_id` | Sumber konfigurasi harus jelas: baca dari tabel `system_settings` |
| **3.2** | `record_validated_event()` akan mengisi `provider_id` | Kode saat ini isi `provider_id` dari `event.provider` (tidak diisi) | Perlu perbaikan kode untuk mengambil `provider_id` dari konteks |
| **3.3** | Uji coba konkurensi | Belum ada pengujian gabungan perubahan konfigurasi dan order bersamaan | Test tambahan diperlukan |

---

## 6. Perubahan Wajib yang Harus Dilakukan pada Rencana

Berikut serangkaian perbaikan yang **tidak disepelekan** agar rencana dapat dianggap layak untuk implementasi:

1. **Pindahkan logika persistensi ke lapisan API atau repository**  
   - Jangan biarkan `PaymentEngine` mengakses database.  
   - Tambahkan hook `persist_provider_identity(txn_id, provider_id, provider_transaction_id, updated_at)` yang dipanggil dari `src/api/payment.py` (setelah `engine.create_order()`).

2. **Perbarui `pay_start()`**  
   - Baca `active_qris_provider_id` dari `system_settings` (menggunakan sesi yang sudah ada).  
   - Jika `''` atau bukan `'midtrans'`/`'xendit'`, kembalikan **422** (fail‑closed).  
   - Tentukan provider sesuai konfigurasi (misalnya: `provider_name = 'midtrans'` jika `active_qris_provider_id == 'midtrans'`).  
   - Panggil `engine.create_order(...)` dengan parameter yang tepat.  
   - Simpan `provider_id` (canonical) dan `provider_transaction_id` (jika ada) ke transaksi menggunakan *guarded UPDATE*.  
   - Kembalikan `StartPayOut` dengan `provider` = canonical ID.

3. **Perbarui webhook**  
   - Setelah lokasi transaksi, ambil `transactions.provider_id`.  
   - Dapatkan `provider_id` yang diamati dari payload; jika tidak tersedia, gunakan `provider_id` yang disimpan.  
   - Terapkan gerbang: `NULL` → audit‑only, `mismatch` → audit‑only / reject, `equal` → lanjutkan seperti biasa.  
   - Pastikan `payment_events.provider_id` diisi dengan canonical ID pada saat `record_validated_event()` dipanggil.

4. **Perjelas alur pemilihan provider di `client.py`**  
   - Tetapkan bahwa `method` tidak lagi dipakai untuk memilih provider.  
   - `PaymentClient.start_order()` akan membaca `active_qris_provider_id` (dari *dependency injection* atau *repository*), menentukan provider yang sesuai, dan mengosongkan provider alfa dari *method* mapping.  
   - `OrderResult.provider` akan selalu berisi `'midtrans'` atau `'xendit'`.

5. **Tambahkan modul `active_provider.py`**  
   - Fungsi `get_active_qris_provider_id(session) -> str` (dari DB).  
   - Fungsi `set_active_qris_provider_id(session, value)` dengan validasi `"", "midtrans", "xendit"`.  
   - Validasi **admin‑only** dilakukan di endpoint, bukan di helper.

6. **Perbarui `record_validated_event()`**  
   - Tambahkan parameter `provider_id` (canonical) ke dalam `record_validated_event()`.  
   - Gunakan nilai tersebut untuk mengisi `provider_id` di table `payment_events`.

7. **Tambahkan test yang sesuai**  
   - Unit test: `get_active_provider()` karena konfigurasi, penyimpanan, dan perubahan konfigurasi.  
   - Integration test: alur *end‑to‑end* `pay_start()` dengan `active_qris_provider_id` terkonfigurasi.  
   - Test: gerbang webhook identity (mismatch, nil, sesuai).  
   - Test: immutability (second write conflict, legacy `NULL` unchanged).  
   - Test: tidak ada penggunaan `simulation` dalam mode customer.  
   - Test: *race condition* pengubahan konfigurasi bersamaan dengan order.

8. **Perbaiki dokumen test plan**  
   - Tambahkan *concurrency* test untuk kombinasi perubahan konfigurasi dan *order* berjalan.  
   - Tambahkan *test* untuk memastikan `provider_id` translasi dari `client` ke *transaction*.

---

## 7. Kriteria Penerimaan Akhir (Final Acceptance Criteria)

Setelah perbaikan yang dicantumkan di atas, berikut kriteria yang harus dipenuhi sebelum fase ini dianggap selesai:

1. **Single active provider**  
   - `system_settings.active_qris_provider_id ∈ {'', 'midtrans', 'xendit'}`.  
   - Admin dapat mengubah nilai melalui endpoint baru (berwenang `require_admin`), operator/pemula di-blocked.  
   - Nilai default `''` dan *idempotent seeding*.

2. **Canonical provider ID persisted at order creation**  
   - Setelah `pay_start()` sukses, `transactions.provider_id` = `'midtrans'` atau `'xendit'`.  
   - `provider_transaction_id` (jika ada) disimpan ke dalam transaksi.  
   - Respons `pay_start` berisi `provider` yang sama dengan `transactions.provider_id`.

3. **Immutability & no‑guess**  
   - Setiap transaksi yang telah `provider_id` diisi tidak dapat diubah lagi (guard UPDATE → rowcount 0).  
   - Transaksi yang memiliki `provider_id = NULL` (sebelum fase ini) tetap `NULL` setelah order dimulai; tidak ada *backfill* otomatis.

4. **Fail‑closed**  
   - Jika `active_qris_provider_id = ''`, `pay_start()` mengembalikan **422** (tidak ada fallback ke simulasi).  
   - Jika penyedia yang aktif tidak dikonfigurasi (misalnya env vars tidak diset), order gagal dengan pesan yang jelas.  
   - `SimulationProvider` hanya dapat digunakan dalam `PAYMENT_TEST_MODE=1` atau `payment.mode="test"`.

5. **Webhook identity gate**  
   - Webhook yang menunjuk ke transaksi dengan `provider_id = NULL` → audit‑only, tanpa perubahan status.  
   - Webhook dengan `observed` provider berbeda dari `expected` → audit‑only / reject, tanpa mutasi status atau *dispatch*.  
   - `payment_events.provider_id` selalu diisi canonical ID yang sesuai dengan *provider* yang mengirim event.

6. **Regression**  
   - Test Phase 1, D3.1, D3.2 yang ada tetap lulus tanpa modifikasi.  
   - Uji coba *concurrency* (multi‑process) menunjukkan data konsisten dan tidak ada overwrite tanpa izin.  
   - Suite **full** lulus di dua *fresh process* dengan hasil yang sama (0 failed, 0 error).

7. **Manual**  
   - *Admin UI* (Settings) dapat mengubah `active_qris_provider_id`; non‑admin dapat mengakses UI yang terkunci.

8. **Not‑live**  
   - Tidak ada koneksi jaringan ke Midtrans/Xendit. Seluruh *provider* adalah simulasi / *sandbox placeholder*.

---

## 8. Verdict

```text
REVISION REQUIRED
```

**Alasan**  
Rencana untuk implementasi fase kedua masih memiliki poin‑poin kritis yang **tidak siap** diterapkan, terutama:
- Integrasi *persistence* ke database harus dipindahkan ke luar `PaymentEngine`.
- `pay_start()` belum diimplementasikan untuk membaca konfigurasi aktif, menggunakan engine, dan menyimpan `provider_id`.
- Gerbang webhook identity belum terintegrasi ke handler yang ada.
- Umpan balik mengenai responssi `client.start_order()` dan pemetaan *method* belum jelas.
- Sumber konfigurasi `active_qris_provider_id` tidak konsisten antara dokumen dan kode.

Semua masalah tersebut **bisa diperbaiki** dengan perubahan yang terukur pada rencana (lihat **section 6**). Setelah perbaikan dilakukan, mohon lakukan audit ulang sebelum memberikan izin implementasi.

---

**Status audit:** READ‑ONLY – tidak ada perubahan pada kode, database, konfigurasi, test, migrasi, atau commit.  
**Selanjutnya:** tunggu persetujuan / instruksi perbaikan.  
**Penyelesaian:** Setelah perbaikan dokumentasi dan kode yang sesuai diterapkan, lakukan *review* ulang untuk menentukan apakah akan diberikan *approval* untuk implementasi.
