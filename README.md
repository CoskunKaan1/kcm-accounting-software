# 🛡️ KCM Insurance & Agency Management Software

<div align="center">

![Python](https://img.shields.io/badge/Python-3.11%2B-blue?style=for-the-badge&logo=python)
![PyQt6](https://img.shields.io/badge/Desktop-PyQt6-green?style=for-the-badge&logo=qt)
![Flutter](https://img.shields.io/badge/Mobile-Flutter%20Android-02569B?style=for-the-badge&logo=flutter)
![SQLite](https://img.shields.io/badge/Database-SQLite3%20%2F%20Turso-003B57?style=for-the-badge&logo=sqlite)
![Security](https://img.shields.io/badge/Sync-AES--256--GCM%20E2EE-1E8E3E?style=for-the-badge&logo=letsencrypt)
![License](https://img.shields.io/badge/License-MIT-orange?style=for-the-badge)

**A modern, offline-first accounting, policy tracking, and CRM suite for insurance agencies — featuring a Windows PyQt6 desktop workstation, zero-knowledge AES-256-GCM encrypted Turso cloud sync, and a companion read-only Flutter Android app.**

</div>

---

## 📌 About the Project

**KCM Insurance & Agency Management Software** streamlines daily agency operations, prevents missed policy renewals, tracks multi-currency receivables/installments, archives policy PDFs, and delivers real-time agency production analytics.

The desktop application runs on a fast local **SQLite** database (`customers.db`) as the single source of truth. When mobile access is needed, an optional **one-way, zero-knowledge encrypted sync** pushes compressed **AES-256-GCM** snapshots and chunked PDFs to **Turso (libSQL)** so you can securely inspect customers, renewals, balances, and policy PDFs on your **Android** device.

---

## ✨ Key Features

### 👥 1. Advanced Customer Management (CRM) & PDF Archive
- Fast customer creation, editing, and Turkish-normalized (`İ/ı/Ş/Ğ/Ü/Ö/Ç`) live search.
- Turkish National ID (TCKN) and Tax ID (VKN) validation with automatic formatting.
- Real-time customer balance, debt, advance, and installment tracking.
- Per-customer **Policy PDF Archive** (`policy_pdfs/`) with automatic customer matching by TC/VKN, plate, ruhsat, phone, or masked tokens.
- One-click export/import via **PDF** and **CSV**.

### 📋 2. Policy, Multi-Currency & Installment Transactions
- Debit policy issuing (receivables), installment schedules (`policy_installments`), and collection tracking (Cash, Credit Card, Bank Wire/EFT).
- **Multi-Currency Support (TRY, USD, EUR, GBP)** with automatic **TCMB** live exchange rate fetching and historical rate preservation.
- **Floating Batch Action Bar** & **Instant Undo** toast notifications.

### 📷 3. Vehicle Registration QR & External Policy PDF Parser
- Scan vehicle registration QR codes/images to auto-fill **License Plate, Registration Serial No, Chassis No, and Customer Name**.
- Import external insurance policy PDFs (Allianz, Anadolu, AXA, Quick, etc.) with regex-powered extraction and renewal tracking.

### ⏰ 4. Expiration, Renewals & WhatsApp Integration
- Categorized upcoming renewals (30 / 15 / 7 days / expired) with configurable notification thresholds.
- Customizable **WhatsApp** reminder templates with one-click dispatch.

### 📊 5. Agency Analytics, Commissions & Settings
- **Matplotlib** interactive dashboards: monthly revenue, company distribution, branch-based net commission analysis, and official PDF reports.
- **Swiss Ledger** Dark & Light themes, Command Palette (`Ctrl + K`), PIN lock, and automatic/manual timestamped SQLite backups (`backups/`).

### 🔐 6. Zero-Knowledge Encrypted Cloud Sync (Turso)
- **End-to-End Encryption (AES-256-GCM):** All customer data and PDFs are compressed and encrypted on the desktop *before* leaving the PC. Turso stores only ciphertext blobs.
- **Least-Privilege Tokens:**
  - Desktop uses a **Read-Write** token stored in **Windows Credential Manager** (`keyring`).
  - Android uses a **Read-Only** token stored in **Android Keystore** (`flutter_secure_storage`).
- **Incremental Chunked PDF Sync:** Policy PDFs are split into 512 KB encrypted chunks and synced incrementally via `SHA-256` diffing, with automatic cloud cleanup of deleted files.
- **QR Code Pairing:** Pair the Android app in seconds with a temporary QR code containing only `{turso_url, read_only_token, master_key}` (Read-Write tokens are never exported and identical RW/RO tokens are blocked).

### 📱 7. Companion Flutter Android App (`mobile/`)
- **Read-Only Mobile Viewer** styled to match the desktop's **Swiss Ledger** design language.
- **Security Hardening:** Biometric / device PIN lock on launch & resume (`local_auth`), `FLAG_SECURE` (blocks screenshots & recents previews), HTTPS-only (`usesCleartextTraffic="false"`), and `allowBackup="false"`.
- **4 Core Tabs:** Summary KPIs, Turkish-aware Customer Search, Customer Detail & PDF Archive, and Renewals & External Policies.
- **In-Memory PDF Viewer:** Decrypts and renders PDFs directly from memory (`Uint8List`), with one-tap **WhatsApp sharing** (auto-cleans temporary share cache) and **Save to Device**.

---

## 🛠️ Tech Stack

| Layer | Technologies |
|---|---|
| **Desktop** | Python 3.11+, PyQt6, SQLite3, Matplotlib, OpenCV, PyZbar, PyPDF, Pillow |
| **Cloud Sync & Security** | Turso (libSQL Hrana HTTP v2), `cryptography` (AES-256-GCM), `keyring` (Windows Credential Manager), `qrcode` |
| **Mobile (`mobile/`)** | Flutter 3.50+ (Android), `cryptography`, `flutter_secure_storage`, `local_auth`, `mobile_scanner`, `syncfusion_flutter_pdfviewer`, `share_plus`, `file_saver`, `url_launcher` |

---

## 🚀 Getting Started

### Desktop Setup (Windows)

```bash
git clone https://github.com/CoskunKaan1/kcm-accounting-software.git
cd kcm-accounting-software

python -m venv venv
venv\Scripts\activate

pip install -r requirements.txt
python main.py
```

### Building the Standalone Windows `.exe`

```bash
pip install pyinstaller

pyinstaller --noconfirm --clean --noconsole --onefile \
  --name "KCM_Muhasebe" \
  --icon "logo.ico" \
  --collect-all pyzbar \
  --collect-submodules keyring.backends \
  --hidden-import keyring.backends.Windows \
  main.py
```

> [!NOTE]
> Keep `customers.db` in the same directory as `KCM_Muhasebe.exe` so your local records persist across sessions.

### Building the Android Release `.apk`

```bash
cd mobile
flutter pub get
flutter build apk --release
```

The signed release APK is generated at `mobile/build/app/outputs/flutter-apk/app-release.apk`.

---

## 🧪 Running Tests

```bash
# Desktop unit, UI, and cloud sync tests
py -m unittest tests/test_cloud_sync.py tests/test_cloud_sync_ui.py tests/test_suite.py

# Flutter static analysis, unit/widget tests, and Python<->Dart crypto interop tests
cd mobile
flutter analyze
flutter test
```

---

## 📂 Project Architecture

```text
kcm-accounting-software/
├── database/                   # SQLite database manager, migrations, and CRUD queries
├── ui/                         # PyQt6 presentation layer (Swiss Ledger theme)
│   ├── dialogs/                # Customer, Policy, Installments, PIN, WhatsApp, Filter & Palette dialogs
│   ├── tabs/                   # Dashboard, Customers, Transactions, Renewals, External Policies, Reports, Settings
│   └── widgets/                # Custom cards, charts, sidebar, animations, table items, toasts
├── utils/                      # Shared services and utilities
│   ├── cloud_sync.py           # Zero-knowledge Turso sync engine & QThread worker
│   ├── crypto_sync.py          # AES-256-GCM encryption/decryption & SHA-256 path hashing
│   ├── turso_client.py         # Lightweight Turso Hrana HTTP v2 client
│   ├── currency_service.py     # TCMB live exchange rate fetcher
│   ├── policy_pdf_parser.py    # Regex-powered insurance policy PDF extractor
│   ├── pdf_exporter.py         # Statement & report PDF generator
│   ├── qr_scanner.py           # Vehicle registration QR reader
│   ├── csv_io.py               # CSV import/export
│   └── whatsapp.py             # WhatsApp URL generator
├── mobile/                     # Companion Flutter Android read-only viewer
│   ├── lib/
│   │   ├── models/             # Snapshot data models
│   │   ├── screens/            # Lock, QR Pairing, Home Shell, Customers, Detail, Renewals, PDF Viewer
│   │   ├── services/           # CryptoService, TursoClient, SyncRepository, SecureStore
│   │   ├── theme/              # Swiss Ledger mobile theme
│   │   └── utils/              # Turkish search normalization & ledger analytics
│   └── test/                   # Unit, widget, and Python<->Dart crypto interop tests
├── tests/                      # Desktop unit, UI, and 4-tier E2E test suites
├── constants.py                # App paths, currencies, insurance providers, and defaults
├── main.py                     # Desktop entry point
└── requirements.txt            # Python dependencies
```

---

## ⌨️ Keyboard Shortcuts

| Shortcut | Action |
|---|---|
| `Ctrl + K` | Open Command Palette (Global Search & Quick Actions) |
| `Ctrl + N` | Add New Policy / Transaction |
| `Ctrl + M` | Add New Customer |
| `Ctrl + F` | Open Advanced Filter Wizard |
| `Ctrl + T` | Toggle Dark / Light Theme |
| `Ctrl + P` | Export Current Tab / Statement to PDF |
| `Ctrl + B` | Instantly Backup Database to `backups/` |
| `F5` | Refresh All Tables and Dashboard Data |
| `Esc` | Clear Active Selections or Dismiss Modals |

---

## 📄 License

This project is open-source software licensed under the **MIT License**.

<div align="center">
  Developed by <b>Kaan Coşkun</b> • KCM Insurance & Accounting Solutions
</div>
