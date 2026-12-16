# Laporan — Payment API Test Isolation Repair

Tanggal: 2026-11-26
Scope: **Payment API test isolation ONLY.** D3.2 Phase 2 tetap **HOLD — IMPLEMENTATION NOT AUTHORIZED**.

---

## 1. Root cause

Error:

```
sqlite3.ProgrammingError: You can only execute one statement at a time.
```

Sumber: `src/database/database.py`, `Database.init_db()`, blok `seed_queries`.

Pada baris ~120, string seed `system_settings` diakhiri dengan:

```python
"... '2026-11-24T00:00:00Z');\""
```

Karakter `\"` (escaped double-quote) di dalam literal Python menghasilkan **tanda kutip ganda literal `"`** di akhir SQL, setelah semicolon:

```sql
... '2026-11-24T00:00:00Z');"
```

`aiosqlite`/`sqlite3` melihat `"` setelah `;` sebagai awal statement kedua, sehingga `exec_driver_sql()` menolak dengan *"You can only execute one statement at a time."* Karena seed dijalankan sebelum `_run_migrations()`, seluruh `init_db(create_tables=True)` gagal — sehingga **semua test yang memakai fixture `test_db` error di setup**, bukan karena logika payment.

Reproduksi terisolasi (sqlite3 in-memory, tabel `system_settings` sudah ada):

| Varian | SQL tail | Hasil |
|---|---|---|
| BUGGY (sebelum) | `...');"` | `ProgrammingError: You can only execute one statement at a time.` |
| CLEAN (sesudah) | `...');` | OK, 2 rows |

Baris ini berasal dari perubahan D3.2 Phase 1 (baris `active_qris_provider_id` ditambahkan ke seed), tetapi **bukan** merupakan implementasi fitur D3.2 Phase 2 — hanya defek sintaks pada string seed. Memperbaikinya tidak menyentuh schema, migration, atau business logic.

## 2. File yang diubah

| File | Perubahan | Alasan |
|---|---|---|
| `src/database/database.py` | Menghapus `\"` berlebih di akhir string seed `system_settings` (satu karakter: `'...');\"` → `'...');`) | Menjadikan seed SQL satu statement yang sah untuk aiosqlite, sehingga `init_db()` sukses dan fixture `test_db` dapat dibuat. Tidak ada perubahan schema/migration/logika. |

`tests/conftest.py` **tidak diubah** — sudah berada dalam state terverifikasi (override `async def` polos untuk `api.main._session` dan `api.payment._session`, teardown: pop overrides → awaited `engine.dispose()` → `gc.collect()` → drain → unlink). `tests/test_payment_api.py` **tidak diubah**. `src/api/payment.py`, provider identity, reconciliation, policy, webhook, entitlement, lifecycle **tidak disentuh**.

Catatan: fungsi `_reset_shared_db()` di `tests/test_payment_api.py` masih merujuk `Config.instance().db_path`, tetapi **tidak dipanggil di mana pun** (hanya definisi). Tidak diubah agar perubahan tetap minimal; dicatat sebagai risiko sisa.

## 3. Bukti isolasi database

Dengan `pytest -s`, satu path SQLite unik per test terlihat (14 test → 14 path berbeda), semuanya di bawah `pytest-of-Lenovo/pytest-<sesi>/<test>/test.db`, bukan di direktori data produksi:

```
.../pytest-799/test_changed_package_does_not_0/test.db
.../pytest-799/test_create_qris_order0/test.db
.../pytest-799/test_entitlement_freezes_quota0/test.db
... (14 path unik)
```

- `conftest.py` men-set `DATA_DIR` ke `tempfile.mkdtemp(prefix="xinoobie-test-")` sebelum import `api`, sehingga singleton `Config.instance().db_path` tidak pernah dipakai test.
- `os.environ["PAYMENT_TEST_MODE"] = "1"`.
- Override dependency mengarahkan semua request ke engine per-test.
- Teardown melepas override, men-`await` `engine.dispose()`, `gc.collect()`, lalu unlink dengan retry.
- **0** kemunculan `PermissionError`/`WinError 32` pada seluruh run → tidak ada file DB yang masih terkunci antar-test.
- Tiap test memanggil `_seed_payment_data(test_db)` sehingga session 900 selalu `waiting_payment` di DB-nya sendiri.

## 4. Hasil test SEBELUM dan SESUDAH

| Test | Sebelum perbaikan | Sesudah perbaikan |
|---|---|---|
| `tests/test_d32_provider_id_migration.py` | 6 ERROR (setup `init_db` gagal) | **6 passed** (1.83s) |
| `tests/test_payment_api.py` | 14 ERROR (setup `init_db` gagal) | **14 passed** (≈14s) |
| `tests/test_payment_api.py` run ulang ×3 | — | 14/14, 14/14, 14/14 (identik) |
| `test_payment_closed_terminal_lifecycle.py` + `test_payment_expired_lifecycle.py` + `test_d3_webhook_business_validation.py` + `test_api.py` | — | **39 passed** (38.01s) |
| Full suite `tests/ -q` run 1 | — | **412 passed, 0 failed** (225.92s, exit 0) |
| Full suite `tests/ -q` run 2 | — | **412 passed, 0 failed** (253.00s, exit 0) |

Dua full-suite run berturut-turut (fresh process, `-p no:cacheprovider`) menghasilkan pass/fail count identik → gate order-independence terpenuhi.

Toolchain: Python 3.11.9 (venv2), pytest 8.3.3, pytest-asyncio 1.2.0, SQLAlchemy 2.x/aiosqlite. Perhatian: 54 SAWarning tentang garbage collection koneksi yang belum di-check-in muncul tetapi tidak menyebabkanFailure dan tidak mengubah hasil (peringatan sudah ada sebelumnya).

## 5. Git status akhir

Tracked modified (baseline sudah dirty sebelum task ini; tidak saya ubah selain satu baris di `database.py`):

```
 M src/api/main.py
 M src/database/database.py
 M src/database/models.py
 M src/database/schema.sql
 M src/printing_engine/printer_manager.py
```

Untracked: seluruh dokumen `docs/d3-*`, `scripts/*`, file D3.2 (`src/payment_engine/provider_identity.py`, `reconciliation_*.py`, `src/api/payment_reconciliation*.py`, `tests/test_d32_*.py`, dll.), `src/api/payment.py`, `.phase1-worktree/`, `nul`. Tidak ada file yang dihapus, di-reset, di-checkout, di-stash, di-commit, di-push, di-merge, atau di-deploy.

`git diff --stat` akhir identik dengan baseline (5 file, 226 insertions, 13 deletions) — koreksi saya adalah penggantian satu karakter di dalam baris yang memang sudah termodifikasi.

## 6. Risiko tersisa

1. **D3.2 Phase 2 tetap HOLD.** Tidak ada implementasi fitur D3.2 Phase 2 dalam task ini. Dua acceptance gate masih belum terpenuhi: consumer compatibility sentinel `reconciliation`, dan bukti konkurensi multi-process/WAL/cross-host. Perlu persetujuan baru dari Idun.
2. **`_reset_shared_db()` dead code** di `tests/test_payment_api.py` masih merujuk `Config.instance().db_path` tanpa import `Config`. Tidak dipanggil, jadi tidak berdampak sekarang; jika suatu hari dipanggil, akan melempar `NameError` (bukan kontaminasi) — tetap sebaiknya dibersihkan di task terpisah.
3. **SAWarning koneksi belum di-check-in** pada teardown fixture (54 warnings di full suite). Tidak gagal, tetapi menandakan session FastAPI akan di-close oleh GC; dapat di-hardening dengan menutup session eksplisit di `client` fixture jika diperlukan.
4. **Full suite lambat** (~4 menit) akibat retry unlink 0.25s per test di Windows; bukan kegagalan fungsional.
5. Pytest-asyncio menyetulkan peringatan `asyncio_default_fixture_loop_scope` belum diset — bersifat konfigurasi, bukan isolation failure.

---

**STOP.** Task isolation selesai. D3.2 Phase 2 tidak dilanjutkan tanpa persetujuan baru dari Idun.
