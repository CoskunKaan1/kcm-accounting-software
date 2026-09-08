# 🛡️ KCM Insurance & Agency Management Software

<div align="center">

![Python](https://img.shields.io/badge/Python-3.10%2B-blue?style=for-the-badge&logo=python)
![PyQt6](https://img.shields.io/badge/GUI-PyQt6-green?style=for-the-badge&logo=qt)
![SQLite](https://img.shields.io/badge/Database-SQLite3-003B57?style=for-the-badge&logo=sqlite)
![Platform](https://img.shields.io/badge/Platform-Windows-0078D6?style=for-the-badge&logo=windows)
![License](https://img.shields.io/badge/License-MIT-orange?style=for-the-badge)

**A modern, lightning-fast, offline-first accounting, policy tracking, and customer relationship management system tailored for insurance agencies and brokers.**

</div>

---

## 📌 About the Project

**KCM Insurance & Agency Management Software** is a desktop application engineered to streamline daily agency operations, eliminate missed policy renewals, manage customer receivables/payables accurately, and deliver real-time agency production analytics.

Built entirely on a local **SQLite** architecture, all data stays strictly on your machine without relying on third-party cloud servers, guaranteeing maximum privacy, speed, and seamless offline reliability.

---

## ✨ Key Features

### 👥 1. Advanced Customer Management (CRM)
- Fast customer creation, editing, and instant live search.
- Turkish National ID (TCKN) and Tax ID (VKN) validation with automatic formatting.
- Real-time customer balance, debt, and credit calculations.
- One-click export of customer account statements to **PDF** and **CSV**.

### 📋 2. Policy & Financial Transactions
- Debit policy issuing (receivables) and credit collection/payment tracking.
- Multiple payment methods: Cash, Credit Card, and Bank Wire / EFT.
- Filter by License Plate, Vehicle Registration Serial No, Chassis Number, and Policy Number.
- **Floating Batch Action Bar:** Select multiple rows to bulk delete, export targeted batch PDF statements, or dispatch bulk WhatsApp notifications.
- **Instant Undo:** Recover accidentally deleted records with a single click using built-in interactive toast notifications.

### 📷 3. Vehicle Registration QR & Image Parser
- Automatically scan vehicle registration documents and extract **License Plate, Registration Serial No, Chassis No, and Customer Names** directly from QR codes or document images.
- Completely eliminates manual data entry mistakes and saves time.

### ⏰ 4. Expiration & Renewal Tracking
- Automated tracking and categorization of upcoming renewals (30 days, 15 days, 7 days, or expired).
- **One-Click WhatsApp Dispatch:** Pre-populated, personalized policy renewal reminder messages sent directly via WhatsApp.
- Export categorized renewal lists into high-resolution corporate PDF reports.

### 📄 5. External Policy PDF Auto-Extractor
- Import native policy PDF documents issued by major insurance companies (Allianz, Anadolu, AXA, Quick, etc.).
- Automatically parses and extracts **Customer Name, ID Number, Plate, Expiration Date, Insurance Company, and Premium Amount** via regex-driven text extraction.

### 📊 6. Agency Analytics & Production Reports
- **Matplotlib** interactive visualization: Monthly revenue charts, company distribution pie charts, and policy category metrics.
- Executive KPI Cards: Total Premium Volume, Total Issued Policies, Active Customers, and Pending Renewals.
- Export periodic agency production reports into ready-to-print official PDF documents.

### 🎨 7. Modern User Experience (UI/UX)
- **Dark & Light Mode** with dynamic theme switching.
- **Command Palette (`Ctrl + K`):** Keyboard-driven search, tab switching, and instant shortcut launcher.
- **Responsive Dialogs:** Form areas equipped with smooth scrolling (`QScrollArea`) optimized for small laptop screens and Windows high-DPI scaling (125% / 150%).
- Automatic timestamped backups and one-click manual database backups to `backups/`.

---

## 🛠️ Tech Stack

| Technology | Purpose |
|---|---|
| **Python 3.10+** | Core programming language |
| **PyQt6** | Modern desktop graphical user interface |
| **SQLite3** | Zero-configuration, zero-latency local database engine |
| **Matplotlib** | Real-time analytics and financial dashboard visualizations |
| **OpenCV & PyZbar** | Computer vision and vehicle registration QR barcode decoder |
| **PyPDF** | Text mining and automated parsing of insurance policy PDFs |
| **Pillow (PIL)** | Image rendering and format conversions |

---

## 🚀 Getting Started

### Prerequisites
- Python **3.10 or higher** installed on Windows.

### 1. Clone the Repository
```bash
git clone https://github.com/CoskunKaan1/kcm-accounting-software.git
cd kcm-accounting-software
```

### 2. Set Up a Virtual Environment (Recommended)
```bash
python -m venv venv
venv\Scripts\activate
```

### 3. Install Dependencies
```bash
pip install -r requirements.txt
```

### 4. Launch the Application
```bash
python main.py
```

---

## 📦 Building a Standalone `.exe`

You can package the entire application into a single, portable Windows executable that runs on any PC without requiring Python:

```bash
# Install PyInstaller
pip install pyinstaller

# Build single-file executable with hidden console
pyinstaller --noconsole --onefile --name "KCM_Muhasebe" --collect-all pyzbar main.py
```

Once compilation completes, your executable will be located in **`dist/KCM_Muhasebe.exe`**.

> [!NOTE]
> Keep `customers.db` in the same directory as `KCM_Muhasebe.exe` so your customer records persist across sessions.

---

## 📂 Project Architecture

```text
kcm-accounting-software/
├── database/                # SQLite database manager and CRUD queries
│   ├── __init__.py
│   └── db.py
├── ui/                      # PyQt6 presentation layer
│   ├── dialogs/             # Customer, Policy, WhatsApp, and Filter modal dialogs
│   ├── widgets/             # Custom widgets (Toast notifications, badges)
│   ├── icons.py             # SVG and system icon manager
│   ├── main_window.py       # Main application window, tabs, and layout
│   └── styles.py            # Dark / Light QSS stylesheet themes
├── utils/                   # Shared utility modules
│   ├── formatting.py        # Currency, date, and phone number formatters
│   ├── pdf_exporter.py      # HTML-to-PDF statement rendering engine
│   ├── policy_pdf_parser.py # Regex-powered PDF policy document extractor
│   ├── qr_scanner.py        # Vehicle registration QR code image reader
│   └── whatsapp.py          # WhatsApp Web API URL generator
├── backups/                 # Automatic and manual database backup snapshots
├── constants.py             # Insurance providers, policy types, and app paths
├── main.py                  # Application entry point
├── requirements.txt         # Project dependencies
└── README.md                # Project documentation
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
| `Ctrl + B` | Instantly Backup Database to `backups/` folder |
| `F5` | Refresh All Tables and Dashboard Data |
| `Esc` | Clear Active Selections or Dismiss Modals |

---

## 📄 License

This project is open-source software licensed under the **MIT License**. See the `LICENSE` file for more information.

---

<div align="center">
  Developed by <b>Kaan Coşkun</b> • KCM Insurance & Accounting Solutions
</div>
