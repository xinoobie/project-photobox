# D3.2 — C1 Provider State Contract Report

Repository: `D:\PERCODINGAN AI\Xinoobie-Photobooth`
Scope: **C1 only — normalized ProviderState contract. Tidak ada C2–C5.**
Status: **SELESAI — menunggu persetujuan Idun sebelum C2.**

## 1. Apa yang diimplementasikan

Modul baru: `src/payment_engine/provider_state.py`.

- `ProviderStatus` enum dengan sembilan nilai wajib C0: `PAID`, `PENDING`,
  `EXPIRED`, `FAILED`, `CANCELLED`, `UNKNOWN`, `PROVIDER_UNAVAILABLE`, `TIMEOUT`,
  `INVALID_RESPONSE`.
- `ProviderState` frozen dataclass: normalized status, provider id, order ref,
  provider transaction id, amount, currency, raw status, UTC ISO observed_at,
  correlation_id unik, retryable, error_class, dan `validation_input` yang sudah
  diredaksi.
- `normalize_provider_state(provider, order_ref, ...)` memanggil antarmuka
  existing `get_order()` apa adanya, lalu menormalkan hasil dan mengklasifikasikan
  exception. Tidak ada network call, DB session, atau ProviderStateyang diubah.
- `validate_provider_state(state, txn)` melakukan validasi murni:
  order reference, provider transaction id, amount (toleransi 1e-6), currency,
  dan status error. Menghasilkan `ProviderValidationOutcome` dengan flag
  `dispatch_permitted` dan `entitlement_permitted` **sebagai deklarasi desain
  untuk checkpoint berikutnya**, bukan eksekusi.
- Exception adapter yang dikenal: `ProviderTimeoutError`,
  `ProviderUnavailableError`, `InvalidProviderResponseError`; built-in
  `TimeoutError`, `ConnectionError`, `OSError`, `ValueError`, `TypeError`,
  `KeyError` juga diklasifikasikan. Error tidak ditelan: `error_class` dan
  `validation_input.reason` menyimpannya.
- `get_order()` yang mengembalikan `None` → `PROVIDER_UNAVAILABLE`, bukan
  `PENDING/PAID/FAILED`. Legacy `SimulationProvider.get_order()` tetap kompatibel.
- `is_expired()` lokal tidak pernah dipakai untuk menyimpulkan `EXPIRED`.
- Tidak ada provider integration baru, tidak ada kredensial, tidak ada endpoint
  reconciliasi, tidak ada state synchronization, tidak ada entitlement mutation.

## 2. Test doubles deterministik

File: `tests/test_d32_provider_state.py` — 34 test cases (termasuk parameterisasi).

- `_DoubleProvider` mengimplementasikan `PaymentProvider` dengan `get_order()`
  deterministik untuk PAID, PENDING, EXPIRED, FAILED, CANCELLED, UNKNOWN,
  INVALID_RESPONSE, TIMEOUT, PROVIDER_UNAVAILABLE.
- Test doubles memakai seed `SIM-ORDER-882111`, `SIM-TXN-882111`, 25000 IDR.
- Tidak ada real provider, tidak ada sleep, tidak ada network.
- Test khusus membuktikan timeout/unavailable/unknown/invalid:
  - hasil validasi `rejected`,
  - `dispatch_permitted=False`, `entitlement_permitted=False`,
  - transaksi, `payment_events`, dan `entitlements` tidak berubah pada DB
    terisolasi `test_db`.

## 3. Urutan webhook D3.1

Tidak ada perubahan pada `src/api/payment.py` atau
`src/api/payment_validation.py`. Urutan yang berlaku tetap:

```text
signature → business validation → accepted-only dedup → record → commit → dispatch
```

Tidak ada webhook signature yang disyaratkan untuk `normalize_provider_state()`;
ini sesuai pembedaan C1 antara webhook ingestion dan internal reconciliation.
Tidak ada perbaikan/perubahan kontrak map atau skema DB.

## 4. Hasil test aktual

Semua perintah dijalankan dengan
`D:/PERCODINGAN AI/Xinoobie-Photobooth/venv2/Scripts/python.exe`,
pytest 8.3.3 + pytest-asyncio 1.2.0, `-p no:cacheprovider`, berurutan.

| Perintah | Exit | Hasil |
|---|---|---|
| `pytest tests/test_d32_provider_state.py -v` | 0 | **34 passed** |
| `pytest tests/test_d3_webhook_business_validation.py tests/test_d31_idempotency_scenarios.py tests/test_d31_migration.py tests/test_d31_concurrency.py -v` | 0 | **36 passed** |
| `pytest tests/test_payment_api.py -v` | 0 | **14 passed** |
| `pytest tests/ -v` (run 1, proses baru) | 0 | **268 passed, 0 failed, 0 errors** |
| `pytest tests/ -v` (run 2, proses baru) | 0 | **268 passed, 0 failed, 0 errors** |

Log lengkap:
`C:/Users/Lenovo/AppData/Local/hermes/cache/scratch/c1_focused.txt`,
`c1_d31_focused.txt`, `c1_payment_api.txt`, `c1_full_1.txt`, `c1_full_2.txt`.

Sebelum C1: 234 passed. Sesudah C1: 268 passed (34 test baru). Dua run penuh
identik.

## 5. Perubahan file

| File | Status | Alasan |
|---|---|---|
| `src/payment_engine/provider_state.py` | baru | model + normalisasi + validasi ProviderState |
| `tests/test_d32_provider_state.py` | baru | test kontrak, 9 outcome, error handling, no-mutation |
| `docs/d3-2-c1-provider-state-report.md` | baru | laporan ini |

Baseline git tetap: **9 tracked modified**. Untracked bertambah menjadi **126**
(dari 123: dua file source/test baru + laporan ini). Tidak ada git
reset/checkout/clean/stash/commit, tidak ada file lama dihapus.

## 6. Risiko tersisa

1. `ProviderValidationOutcome.dispatch_permitted` dan
   `entitlement_permitted` hanya deklarasi; belum ada workflow yang
   mengonsumsinya. C2–C4 harus mempertahankan arti ini.
2. Konkurensi multi-process/WAL/cross-host masih belum dibuktikan; test C1
   murni fungsi, bukan konkurensi provider request.
3. Adapter nyata (Midtrans/Xendit) belum mengimplementasikan `get_order()`;
   C1 hanya membuktikan lapisan normalisasi di atas antarmuka existing dan
   test double.
4. `None` dari adapter dinormalkan sebagai `PROVIDER_UNAVAILABLE`; keputusan
   ini mengikuti C0 dan harus dipertahankan di C2.
5. Field `validation_input` adalah allowlist; future checkpoint tidak boleh
   menambahkan header, token, QR URL, atau body mentah.

## 7. Final stop

C1 selesai. Tidak ada C2–C5, tidak ada deployment, tidak ada provider nyata,
tidak ada produksi/Ubuntu Server. **STOP dan tunggu persetujuan Idun.**
