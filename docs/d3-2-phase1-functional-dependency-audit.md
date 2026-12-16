# D3.2 PHASE 1 — Functional Dependency & Minimal Commit Audit

**Commit:** `eee9705377ed3368d53e01c563cc9226398443a3`  
**Branch:** `feature/d3-2-phase1-safety-fence`  
**Audit Tujuan:** Tentukan perubahan minimum yang diperlukan agar *Simulation Safety Fence* tetap berfungsi, tanpa membawa implementasi fase lain ke dalam commit Phase 1.

---

## Audit A — Tracing Ketergantungan

Tabel berikut menggambarkan setiap fungsi/pengaturan kunci yang terkait dengan *Safety Fence*, lokasi kode, pemanggil, dependensinya, apakah diperlukan pada Phase 1, serta dampak jika dipisahkan.

| Fungsi / Pengaturan | Lokasi (File:Baris) | Pemanggil | Dependensi | Diperlukan Phase 1? | Apa yang Rusak Jika Dipisahkan |
|---------------------|---------------------|-----------|------------|----------------------|---------------------------------|
| `payment.mode` pada `config.json` | `config/config.json` (line 103) | `PaymentGateway.__init__`, `is_simulation_allowed()` | `Config.instance().payment_settings` | **Ya** | *Safety Fence* gagal fail-closed; *simulation* dapat diaktifkan tanpa izin eksplisit. |
| `PAYMENT_TEST_MODE` (env var) | `tests/conftest.py` (line 40) | `is_simulation_allowed()`, `test_d32_safety_fence.py` (line 48, 90) | environment variable | **Ya** (untuk pengujian) | *Simulation* tidak dapat diakses dalam uji coba; *Safety Fence* tidak dapat diverifikasi. |
| `is_simulation_allowed()` | `src/payment_engine/providers.py` (line 321‑333) | `list_providers()`, `available_providers()`, `PaymentClient._find_simulation()`, `PaymentClient._active_providers()` | `Config.payment_settings.mode`, env var `PAYMENT_TEST_MODE` | **Ya** | Tidak ada gerbang allowed‑test‑mode; simulasi dapat dieksploitasi. |
| `list_providers()` | `src/payment_engine/providers.py` (line 284‑301) | `api/payment.py` (line 444), `test_d32_safety_fence.py` (line 55‑60) | `is_simulation_allowed()` | **Ya** | *SimulationProvider* dapat muncul di *customer* mode; *Safety Fence* rusak. |
| `available_providers()` | `src/payment_engine/providers.py` (line 308‑318) | `PaymentClient.__init__` (`client.py:53`), `test_d32_safety_fence.py` (line 62‑66) | `is_simulation_allowed()` | **Ya** | Daftar provider tidak konsisten dengan mode; risiko penggunaan simulasi yang tidak diinginkan. |
| `PaymentGateway._sim` | `src/payment_engine/manager.py` (line 152) | `PaymentGateway.initiate_payment()`, `verify_payment()`, `refund_payment()` | `payment.mode` dari config | **Ya** | *PaymentGateway* akan beralih ke simulasi tanpa izin; mode default tidak aman. |
| `PaymentClient._find_simulation()` | `src/payment_engine/client.py` (line 147‑151) | `PaymentClient.__init__` (`client.py:54`) | `is_simulation_allowed()` | **Ya** | *Client* dapat membawa simulasi tanpa izin. |
| `PaymentClient._active_providers()` | `src/payment_engine/client.py` (line 153‑160) | `poll_order()`, `refund()`, uji coba | `is_simulation_allowed()` | **Ya** | *Active providers* dapat mencakup simulasi tanpa izin. |
| `PaymentClient._place_order()` | `src/payment_engine/client.py` (line 162‑175) | `start_order()` (`client.py:75`) | `self.providers`, config provider | **Ya** (bagian *checkout*) | *Checkout* tidak dapat diproses; *Payment API* kehilangan fungsi utama. |
| `PAYMENT_TEST_MODE` (conftest) | `tests/conftest.py` (line 40) | Di-set untuk semua uji coba | environment variable | **Ya** (infrastruktur uji) | Uji coba yang memerlukan simulasi gagal. |

> **Catatan:** `mode = "customer"` pada `config.json` adalah *fail-closed* default. `PAYMENT_TEST_MODE=1` atau `payment.mode="test"` mengaktifkan simulasi secara eksplisit. *Safety Fence* mengandalkan kedua mekanisme ini.

---

## Audit B — Klasifikasi per Hunk

### 1. `config/config.json`
| Hunk | Fungsi | Kategori | Wajib Phase 1? | Risiko | Rekomendasi |
|------|--------|----------|----------------|--------|-------------|
| `payment.mode = "customer"` | Gerbang fail‑closed default. | **A** | **Ya** | Safety fence tidak berfungsi jika mode berubah. | **KEEP** |
| `acquirer_merchant_id`, `acquirer_client_key`, `sandbox`, `webhook_verify_signature` | Konfigurasi integrator pembayaran. | **D** | **Tidak** | Digunakan untuk integrator nyata, bukan safety fence. | Pisahkan ke commit berikutnya (Phase 2+). |

### 2. `config/config.example.json`
| Hunk | Fungsi | Kategori | Wajib Phase 1? | Risiko | Rekomendasi |
|------|--------|----------|----------------|--------|-------------|
| Seluruh file (`payment.mode = "test"`) | Contoh konfigurasi untuk pengembang. | **F** | **Tidak** | Bukan bagian dari runtime; hanya contoh. | Hapus / pisahkan ke commit selanjutnya. |

### 3. `src/api/main.py`
| Hunk | Fungsi | Kategori | Wajib Phase 1? | Risiko | Rekomendasi |
|------|--------|----------|----------------|--------|-------------|
| Menambahkan `include_router(payment_router)` | Memaparkan API pembayaran. | **C** | **Tidak** | Tidak terkait langsung dengan *safety fence*; API akan hilang. | Pisahkan ke commit berikutnya. |

### 4. `src/payment_engine/__init__.py`
| Hunk | Fungsi | Kategori | Wajib Phase 1? | Risiko | Rekomendasi |
|------|--------|----------|----------------|--------|-------------|
| Export `PaymentClient`, `OrderResult`, `PaymentError`, `Receipt`, `Entitlement`, `PaymentEngine`, `WebhookReceipt`, dst. | Memaparkan API publik baru. | **C** | **Tidak** | API payment tidak dapat digunakan tanpa ekspor ini. | Pisahkan ke commit berikutnya. |

### 5. `src/payment_engine/client.py`
| Hunk / Fungsi | Lokasi | Kategori | Wajib Phase 1? | Risiko | Rekomendasi |
|---------------|--------|----------|----------------|--------|-------------|
| `_find_simulation()` | line 147‑151 | **A** | **Ya** | *Client* dapat menyertakan simulasi tanpa izin. | **KEEP** |
| `_active_providers()` | line 153‑160 | **A** | **Ya** | *Active providers* dapat mencakup simulasi tanpa izin. | **KEEP** |
| `_place_order()`, `start_order()`, `poll_order()`, `receive_webhook()`, `refund()`, `_resolve_voucher_discount()`, `_pick_provider()` | line 57‑198 (selain _find_simulation/_active_providers) | **C** | **Tidak** | Fungsi‑fungsi ini bukan bagian dari *safety fence*; hanya *checkout API*. | Pisahkan ke commit berikutnya. |
| `__init__` (bagian yang memanggil `_find_simulation()` & `_active_providers()`) | line 52‑54 | **A** | **Ya** | Inisialisasi *client* bergantung pada gerbang simulasi. | **KEEP** |

> Karena `_find_simulation()` dan `_active_providers()` serta `__init__` yang menggunakannya adalah inti *safety fence*, bagian tersebut harus tetap berada di commit Phase 1. Sisanya (checkout API) dapat dipisahkan.

### 6. `src/payment_engine/engine.py`
| Hunk | Fungsi | Kategori | Wajib Phase 1? | Risiko | Rekomendasi |
|------|--------|----------|----------------|--------|-------------|
| Seluruh file (`PaymentEngine`, `Entitlement`, `WebhookReceipt`, `consume_webhook`, dll.) | line 1‑132 | **E** | **Tidak** | *Business logic* / *lifecycle* berisi *entitlement*, *dispatch*, dst. | Pisahkan ke commit berikutnya. |

### 7. `src/payment_engine/manager.py`
| Hunk | Fungsi | Kategori | Wajib Phase 1? | Risiko | Rekomendasi |
|------|--------|----------|----------------|--------|-------------|
| Perubahan `PaymentGateway.__init__` (`self._sim = payment.mode == "test"`) | line 152 | **A** | **Ya** | *PaymentGateway* tidak akan meniru simulasi tanpa izin. | **KEEP** |

### 8. `src/payment_engine/providers.py`
| Hunk / Fungsi | Lokasi | Kategori | Wajib Phase 1? | Risiko | Rekomendasi |
|---------------|--------|----------|----------------|--------|-------------|
| `is_simulation_allowed()` | line 321‑333 | **A** | **Ya** | *Safety fence* tidak dapat menentukan mode simulasi. | **KEEP** |
| `list_providers()` | line 284‑301 | **A** | **Ya** | Provider *simulation* dapat terlihat di *customer* mode. | **KEEP** |
| `available_providers()` | line 308‑318 | **A** | **Ya** | Daftar provider tidak sesuai mode. | **KEEP** |
| `SimulationProvider` class | line 112‑173 | **A** (core sim) | **Ya** | Simulasi adalah inti *safety fence*. | **KEEP** |
| `LiveProvider`, `MidtransSandboxProvider`, `XenditSandboxProvider` | line 175‑273 | **D** | **Tidak** | Implementasi integrator nyata, bukan safety fence. | Pisahkan ke commit berikutnya. |
| `register_provider()`, `get_provider()` | line 274‑305 | **D** | **Tidak** | Registry provider umum. | Pisahkan. |

### 9. `tests/conftest.py`
| Hunk | Fungsi | Kategori | Wajib Phase 1? | Risiko | Rekomendasi |
|------|--------|----------|----------------|--------|-------------|
| Set `PAYMENT_TEST_MODE=1` | line 40 | **B** (test infra) | **Ya** (untuk memudahkan uji) | Tidak mengunci mode default untuk uji *customer*. | Pisahkan ke commit *test infra*; uji yang memerlukan mode default harus menghapus env var. |
| `test_db` fixture & dependency overrides | line 100‑159 | **B** | **Ya** (harus ada agar uji berjalan) | Kompleksitas kronis; bukan bagian dari *safety fence* logika. | Pisahkan ke commit *test infra*. |

### 10. `tests/test_api.py`
| Hunk | Fungsi | Kategori | Wajib Phase 1? | Risiko | Rekomendasi |
|------|--------|----------|----------------|--------|-------------|
| Mengubah fixture `client` & `_seed_transaction` untuk menggunakan `test_db` | line 7‑30, 28‑31 | **F** | **Tidak** | Hanya refactor *test infrastructure*. | Pisahkan. |

### 11. `tests/test_payment_api.py`
| Hunk | Fungsi | Kategori | Wajib Phase 1? | Risiko | Rekomendasi |
|------|--------|----------|----------------|--------|-------------|
| Seluruh file (cekout, webhook, refund, entitlement) | line 1‑368 | **C** | **Tidak** | Uji coba API pembayaran, bukan *safety fence*. | Pisahkan. |

### 12. `tests/test_d32_safety_fence.py`
| Hunk | Fungsi | Kategori | Wajib Phase 1? | Risiko | Rekomendasi |
|------|--------|----------|----------------|--------|-------------|
| Seluruh file (tes-mode default, tes list_providers, tes _find_simulation, tes no-fallback, dst.) | line 1‑194 | **B** | **Ya** (verifikasi safety fence) | TanpaTes, *safety fence* tidak terbukti. | **KEEP** |

---

## Audit C — Test Isolation

1. **Mengapa `conftest.py` menetapkan `PAYMENT_TEST_MODE=1`?**  
   Agar *simulation provider* dapat dipakai dalam uji coba yang menghendaki simulasi (misalnya menguji *PaymentClient* dengan mode test). Tanpa env var ini, `is_simulation_allowed()` akan mengembalikan `False` dan simulasi tidak akan muncul.

2. **Apakah test customer mode benar-benar menghapus atau menonaktifkan override tersebut?**  
   **Tidak otomatis.** `conftest.py` menetapkan env var `PAYMENT_TEST_MODE=1` untuk *semua* uji coba. Uji yang ingin memeriksa *fail‑closed* default (mode customer) harus secara eksplisit menghapus env var (misalnya `monkeypatch.delenv("PAYMENT_TEST_MODE", raising=False)`). Ini berarti *Safety Fence* masih dapat diuji di mode default; tetapi *test suite* secara umum beroperasi dalam mode test. Jika tidak ada penghapusan env var, `is_simulation_allowed()` akan selalu mengembalikan `True` dan simulasi akan terlihat meski config `payment.mode` masih `"customer"`.

3. **Apakah test *safety fence* tetap lulus tanpa fixture yang tidak terkait?**  
   **Ya.** `tests/test_d32_safety_fence.py` hanya menggunakan `monkeypatch` untuk mengatur env var dan tidak bergantung pada `test_db` fixture. Jadi, kita dapat melepaskan `test_api.py` (refactor) dan `test_payment_api.py` tanpa merusak *safety fence* uji.

4. **Apakah perubahan `tests/test_api.py` diperlukan untuk Phase 1 atau hanya refactor test umum?**  
   **Hanya refactor test umum.** Perubahan tersebut mengadaptasi *test session* agar menggunakan *isolated SQLite database* (`test_db` fixture). Ini diperlukan untuk uji API yang memanggil endpoint pembayaran, tetapi bukan bagian dari *safety fence* logika. Kategori **F**.

---

## Audit D — Minimal Commit Proposal

| File | Hunk / Fungsi | Kategori | Wajib Phase 1? | Rekomendasi |
|------|---------------|----------|----------------|-------------|
| `config/config.json` | `payment.mode = "customer"` | A | **Ya** | **KEEP** |
| `config/config.json` | `acquirer_*`, `sandbox`, `webhook_verify_signature` | D | **Tidak** | Pisahkan ke commit berikutnya (Phase 2+). |
| `config/config.example.json` | Contoh konfigurasi (`payment.mode = "test"`) | F | **Tidak** | Hapus / pisahkan. |
| `src/api/main.py` | `include_router(payment_router)` | C | **Tidak** | Pisahkan. |
| `src/payment_engine/__init__.py` | Ekspor `PaymentClient`, `PaymentEngine`, dst. | C | **Tidak** | Pisahkan. |
| `src/payment_engine/client.py` | `_find_simulation()`, `_active_providers()`, `__init__` | A | **Ya** | **KEEP** (bagian inti). |
| `src/payment_engine/client.py` | `start_order()`, `poll_order()`, `receive_webhook()`, `refund()`, `_resolve_voucher_discount()`, `_pick_provider()` | C | **Tidak** | Pisahkan ke commit berikutnya. |
| `src/payment_engine/engine.py` | `PaymentEngine`, `Entitlement`, `WebhookReceipt` | E | **Tidak** | Pisahkan. |
| `src/payment_engine/manager.py` | `PaymentGateway._sim` | A | **Ya** | **KEEP** |
| `src/payment_engine/providers.py` | `is_simulation_allowed()`, `list_providers()`, `available_providers()`, `SimulationProvider` | A | **Ya** | **KEEP** |
| `src/payment_engine/providers.py` | `LiveProvider`, `MidtransSandboxProvider`, `XenditSandboxProvider`, `register_provider()`, `get_provider()` | D | **Tidak** | Pisahkan. |
| `tests/test_d32_safety_fence.py` | Uji coba *safety fence* | B | **Ya** | **KEEP** |
| `tests/test_payment_api.py` | Uji coba *checkout API* | C | **Tidak** | Pisahkan. |
| `tests/conftest.py` | `test_db` fixture, `PAYMENT_TEST_MODE` | B (test infra) | **Ya** (infrastruktur) | Pisahkan ke *test infra* commit; jaga agar mode default dapat diuji. |
| `tests/test_api.py` | Refactor *test session* | F | **Tidak** | Pisahkan. |

### 1. Perubahan Minimum yang harus tetap di commit Phase 1
- `config/config.json` (hanya `payment.mode = "customer"`)
- `src/payment_engine/manager.py` (hanya perubahan `PaymentGateway._sim`)
- `src/payment_engine/providers.py` (hanya `is_simulation_allowed()`, `list_providers()`, `available_providers()`, `SimulationProvider`)
- `src/payment_engine/client.py` (hanya `__init__`, `_find_simulation()`, `_active_providers()`)
- `tests/test_d32_safety_fence.py`

### 2. Perubahan yang Harus dikeluarkan dari commit Phase 1
- Semua konfigurasi integrator (`acquirer_*`, `sandbox`, `webhook_verify_signature`)
- Contoh konfigurasi (`config.example.json`)
- Path API (`src/api/main.py`, `src/payment_engine/__init__.py`)
- *Business logic* (`engine.py`)
- *Integration tests* (`test_payment_api.py`)
- *Refactor test* (`test_api.py`)
- *Test infrastructure* (`conftest.py`) kecuali jika sudah ada patch yang mendukung *isolated test*; namun, supaya *fail-closed* dapat diuji, *conftest.py* dapat dipertahankan dalam bentuk lebih kecil, tetapi *test_api.py* bisa dipindahkan.

### 3. Perubahan yang Tidak Boleh Dipisahkan karena Dependency Safety Fence
- `providers.py` ↔ `client.py` ↔ `manager.py` ↔ `test_d32_safety_fence.py`: ketergantungan saling memanggil **harus** tetap bersama.
- `config.json` (mode) ↔ `manager.py` (`_sim`) ↔ `providers.py` (`is_simulation_allowed`) ↔ `client.py` (`_find_simulation/_active_providers`) ↔ `test_d32_safety_fence.py`: urutan pemisahan yang aman adalah **komunikasi pertama mekanisme fail-closed** (config mode), kemudian **implementasi gerbang** (`manager.py`), **fungsi penyaringan provider** (`providers.py`), **client gating** (`client.py`), lalu **uji verifikasi** (`test_d32_safety_fence.py`).

### 4. Perubahan yang Perlu Dipisahkan Sebagian
- `client.py`: bagian gating (A) dan bagian *payment API* (C) perlu dipisahkan fisis.
- `providers.py`: bagian gating/sumber simulasi (A) dan implementasi integrator (D) perlu dipisahkan.
- `config/config.json`: `mode` (A) dan konfigurasi integrator (D) perlu dipindahkan ke file/hunk terpisah.
- `tests/conftest.py` & `tests/test_api.py`: *test infrastructure* (B/F) dipisahkan dari *safety fence* tes (B) agar perubahan uji dapat dilakukan tanpa memengaruhi bisnis critique.

---

## Audit E — Verifikasi Integritas

| Pemeriksaan | Hasil | Keterangan |
|-------------|-------|------------|
| **Branch aktif** | `feature/d3-2-phase1-safety-fence` | Sudah benar. |
| **HEAD hash** | `eee9705377ed3368d53e01c563cc9226398443a3` | Sama dengan commit yang diaudit. |
| **Status git** | *Working tree* berisi perubahan (beberapa file diubah, *untracked* banyak dokumen). | Tidak ada modifikasi berkat audit ini; file baru `docs/d3-2-phase1-functional-dependency-audit.md` ditambahkan saja. |
| **Semua perubahan belum tercommit** | Sudah tercatat pada *working tree* (sumber & test). | Tidak dilakukan reset / checkout / stash. |
| **Commit hash tidak berubah** | Sudah diverifikasi dengan `git log -1` & `git rev-parse HEAD`. | Commit asli tetap utuh. |

> **Catatan:** Audit ini hanya menambahkan file laporan baru; tidak ada file yang dimodifikasi, dihapus, atau dipindahkan. *Working tree* tetap seperti sebelum audit (selain penambahan laporan).

---

## Verdict

**MINIMAL SCOPE IDENTIFIED**

Dengan mengekstrak **hanya** mekanisme fail‑closed (`config.json`), **implementasi gate** (`manager.py`, `providers.py`, `client.py` sebagian), dan **uji verifikasi** (`test_d32_safety_fence.py`), *Simulation Safety Fence* Phase 1 dapat berfungsi dengan benar. Selanjutnya implementasi integrator, API pembayaran, *business logic*, dan *test infrastructure* dapat dipindahkan ke commit berikutnya.

---

*Selesai. Menunggu persetujuan.*