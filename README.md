# Xinoobie Photobooth

## Overview

**Xinoobie Photobooth** — Professional desktop photobooth software for:
- Korean-style photobooth events
- Self photo studio
- Event photobooth
- Professional photography studio

Offline-first desktop application with modular architecture. Designed for future multi-booth and multi-branch deployment.

**Product Lead**: Muhammad Nur Wahid (xinoobie)

---

## Architecture Overview

```
┌─────────────────────────────────────────────────────┐
│                 CUSTOMER INTERFACE                    │
│         Touchscreen fullscreen (PySide6)              │
│  Welcome → Start → Language → Package → ... → Thank You │
└─────────────────────────────────────────────────────┘
                              ▲
                              │ Qt Signals / Local events
┌─────────────────────────────────────────────────────┐
│                 APP CORE                            │
│  Config · Logging · Utils · Error Handling          │
└─────────────────────────────────────────────────────┘
        │          │          │          │          │
┌───────┴──┐ ┌─────┴────┐ ┌───┴──────┐ ┌────┴──────┐ ┌─────┴──────┐
│ Camera   │ │ Photo     │ │ Frame    │ │ Print     │ │ Payment    │
│ Engine   │ │ Session   │ │ Engine   │ │ Engine    │ │ Engine     │
└──────────┘ └──────────┘ └──────────┘ └──────────┘ └────────────┘
        │          │          │          │          │
        └──────────┴──────────┴──────────┴──────────┘
                          │
        ┌─────────────────┼─────────────────┐
        │                 │                 │
┌───────▼──────┐  ┌───────▼──────┐  ┌──────▼──────┐
│  Database    │  │   API (API)  │  │  Hardware    │
│  (SQLite/PSQL)│  │  REST + WS   │  │  Abstraction │
└──────────────┘  └──────────────┘  └─────────────┘
```

---

## Directory Structure

```
D:\PERCODINGAN AI\Xinoobie-Photobooth
├── README.md
├── requirements.txt
├── setup.py
├── docs/
│   ├── SRS.md
│   ├── ARCHITECTURE.md
│   ├── UI_DESIGN.md
│   └── ROADMAP.md
├── src/
│   ├── __init__.py
│   ├── main.py
│   ├── app_core/
│   ├── customer_interface/
│   ├── admin_dashboard/
│   ├── camera_engine/
│   ├── photo_session_engine/
│   ├── image_processing_engine/
│   ├── frame_engine/
│   ├── layout_engine/
│   ├── printing_engine/
│   ├── payment_engine/
│   ├── qr_engine/
│   ├── storage_engine/
│   ├── database/
│   ├── api/
│   ├── hardware_abstraction/
│   ├── logging/
│   └── testing/
├── tests/
├── scripts/
└── assets/
    ├── frames/
    ├── filters/
    ├── layouts/
    └── photos/
```

---

## Tech Stack

| Layer | Technology |
|---|---|
| Desktop GUI | PySide6 (Qt 6) |
| Image Processing | OpenCV, Pillow, NumPy |
| Camera (Primary) | Sony ZV-E10 via Sony Camera Remote SDK (Phase 2) |
| Camera (Alternative) | OpenCV USB webcam (fallback) |
| Database | SQLite (local) → PostgreSQL (future) |
| Backend API | FastAPI + WebSocket |
| QR Code | qrcode library |
| Installer | PyInstaller → NSIS Windows installer |
| Portable Mode | Created via build script |

---

## Development Phases

- **Phase 1 — Foundation** (this document's scope):
  Project structure, database, main application, customer interface shell, admin login.
- **Phase 2 — Camera**
- **Phase 3 — Photo Engine**
- **Phase 4 — Printing**
- **Phase 5 — Digital Delivery**
- **Phase 6 — Business System**
- **Phase 7 — Commercial Release**
  - scripts/build_app.py, scripts/build_installer.py, scripts/create_portable.bat,
    scripts/generate_license.py

## Phase 6 — Business System  (COMPLETE)

- payment_engine wired into the customer UI (payment_screen.py): each confirmed
  payment records a transaction and is verified before moving to printing.
- Added package init files for qr_engine, storage_engine and payment_engine
  (these were namespace packages, which broke imports) plus a license generator.
- Added tests/test_payment_engine.py (create / verify / refund / by-session).

## Current Status

- **Admin Dashboard** (COMPLETE): React 18 + TypeScript + Vite app in
  `src/admin_dashboard/` — Dashboard, Transactions, Sessions, Packages,
  Hardware, Storage, Analytics, Vouchers, Delivery + Login. Vite proxies
  `/api` to the FastAPI backend; `npm run build` is clean.
- **Payment Gateway + Vouchers** (COMPLETE): gateway method enabled with a
  simulation `PaymentGateway` (real acquirer integration point), voucher
  create/apply/deactivate, transaction verify/refund exposed over the API.
- **Digital Delivery** (COMPLETE): gallery password protection (PBKDF2, never
  plaintext), expiring links + signed access tokens, persistent offline upload
  queue with automatic retry/backoff, local "cloud" provider (offline-first)
  and an S3-compatible integration point. Public download API + admin Delivery
  page. See `src/qr_engine/{security,store}.py`,
  `src/storage_engine/{cloud,upload_queue}.py`, `src/api/delivery.py`.
- **Security & System Management** (COMPLETE): real admin/operator authentication
  (PBKDF2 password + PIN, never plaintext), signed expiring bearer tokens, RBAC
  (`admin` full / `operator` read-run) enforced on every admin endpoint, user
  management, change-password. Backup & restore (consistent SQLite snapshots +
  photos + config, keep-count pruning). Config-driven customer-data retention
  policy (`system_settings.retention_days`) — photos only deleted past the
  explicit policy. Kiosk/auto-start exposed as config (OS lockdown left to the
  operator). Dashboard: real Login (password/PIN), auth guard, Users + Settings
  pages, logout. See `src/app_core/security.py`, `src/api/{auth,system}.py`,
  `src/storage_engine/backup.py`. Default login `admin/admin123`, PIN `123456`
  (change on first login).
- **Printing Hardening** (COMPLETE): print preview rendering (photo composed on
  the target paper canvas at print DPI, downscaled preview served publicly),
  automatic retry with exponential backoff + attempt exhaustion, manual retry,
  crash-safe print history & error log (`print_history.db`), printer scan.
  Admin Printing page (job history, retry, preview modal, stats). See
  `src/printing_engine/{preview,history}.py`, `src/api/printing.py`.
- **Photo Editor Overlays** (COMPLETE): sticker, text and logo overlays
  (non-destructive). Built-in procedural stickers (heart/star/smiley/crown/
  sparkles/flower) + custom PNGs; outlined text; corner/center logo placement
  with scale/opacity. Overlay stack stored in the session and re-applied at
  print time. Editor "Sticker" tab (sticker grid, text input, logo, clear).
  See `src/image_processing_engine/overlays.py`.
- **SOFT FLASH BEAUTY filter** (COMPLETE): permanent built-in beauty editorial
  preset — "smooth flawless skin + dramatic flash + soft shadow + wide-angle +
  high contrast + soft makeup". Real OpenCV pipeline (edge-preserving skin
  smoothing with texture retention, skin-mask blemish retouch, peach soft-makeup
  tint, centre flash lift + highlight bloom, soft vignette/shadow, CLAHE +
  S-curve contrast, subtle centre-preserving wide-angle barrel, chroma blend-back
  to keep natural skin tone). Non-destructive; identity/face shape preserved.
  Adjustable intensity (0–100%). One canonical implementation
  (`image_processing_engine/beauty.py`) shared by the live camera preview, filter
  thumbnails and the final saved photo, so preview == output. Selectable before
  capture; originals kept, filtered result saved as a separate file.
- **Phase 7 — Commercial Release** (COMPLETE):
  - scripts/build_app.py — PyInstaller build (one-folder default, `--onefile`
    option). **Verified:** produces `dist/XinoobiePhotobooth/XinoobiePhotobooth.exe`
    (≈299 MB bundle) that launches and runs the full customer flow standalone.
  - scripts/build_installer.py + scripts/installer.nsi — NSIS Windows installer.
    **Verified:** compiles `dist/XinoobiePhotobooth-Setup-1.0.0.exe` (≈88 MB,
    LZMA) with shortcuts, registry entries and uninstaller (NSIS 3.13).
  - scripts/create_portable.bat — self-contained portable build (venv + source +
    config/assets in one folder, launcher runs entirely from `%~dp0`).
  - app_core/updater.py — auto-update architecture: manifest check → version
    compare → download → SHA-256 verify → stage pending update → apply on next
    launch. Offline-safe (inert when no `update.manifest_url`); wired into
    `main.py` startup. 19 tests.
  - scripts/generate_license.py — licence file generator.

### Run the backend + dashboard

```bat
:: API (port 8000)
set PYTHONPATH=src
venv2\Scripts\python -m uvicorn api.main:app --host 127.0.0.1 --port 8000

:: Admin dashboard (port 3000, proxies /api -> :8000)
cd src\admin_dashboard
npm install
npm run dev
```

Tests: `venv2\Scripts\python -m pytest tests/ -q` (164 passing).

## License & Copyright

Copyright © 2026 Muhammad Nur Wahid. All rights reserved.
