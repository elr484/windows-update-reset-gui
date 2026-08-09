# Windows Update Reset GUI

A step-by-step graphical utility to reset Windows Update components, purge corrupted caches, repair DISM & SFC system integrity, and view live repair logs.

Designed specifically for **Windows 10** and **Windows 11**.

![Windows Update Reset GUI](Screenshot_Actual.png)

---

## ✨ Features

- **Step-by-Step Graphical Workflow** — Real-time progress tracking with visual status indicators and timing estimates.
- **Live Streaming Log Viewer** — Matrix-styled real-time log window with auto-scroll, log copy, and Notepad export.
- **Automated 11-Step Repair Pipeline** — Resets services, clears update caches, fixes permissions, and executes system component store repair.
- **Reboot Pending Detector** — Live detection for pending system restart requirements.
- **UAC Auto-Elevation** — Automatically requests Administrator privileges on startup.

---

## 🛠️ Repair Steps Performed

1. **Stop Services** — Halts `wuauserv`, `BITS`, `cryptsvc`, `UsoSvc`, `dosvc`, `WaaSMedicSvc`, `appidsvc`, `TrustedInstaller`, and `msiserver`.
2. **QMGR Cleanup** — Removes background downloader job data.
3. **Cache Purge** — Clears `SoftwareDistribution` and `Catroot2` folders.
4. **Registry Cleanup** — Resets Windows Update policy keys and removes `pending.xml`.
5. **Network Reset** — Resets BITS queue and Winsock network stack.
6. **Permission Reset** — Restores default SDDL security descriptors.
7. **System & CBS Repair** — Audits EFI space and runs real-time `DISM` & `SFC` scans.
8. **DLL Re-registration** — Re-registers core Windows Update libraries.
9. **Group Policy Refresh** — Clears policy caches and executes `gpupdate /force`.
10. **Service Startup Configuration** — Re-enables and starts all update services.
11. **Trigger Update Scan** — Initiates `UsoClient` scan and download cycles.

---

## 🔍 Common Error Codes Resolved

This utility helps resolve stuck update states and common Windows Update error codes:

- `0x80070002` / `0x80070003` — File / Path Not Found corruptions
- `0x800f081f` / `0x800f0906` — CBS / DISM source corruptions
- `0x800705b4` — Windows Update timeout errors
- `0x80240034` / `0x8024a000` — WU engine & download queue hangs
- `0x80070422` — Service disabled conflicts
- `0x80070020` — SoftwareDistribution file locking issues

---

## 🚀 How to Run

1. Download **`WindowsUpdateResetGUI.exe`**.
2. Right-click and select **Run as Administrator** (or accept the UAC prompt).

---

## 📄 Log Output
Log output is stored continuously at:
`%TEMP%\WindowsUpdateResetGUI.log`

---

## 🔑 Hash Verification (SHA-256)

```powershell
Get-FileHash WindowsUpdateResetGUI.exe -Algorithm SHA256
```
`C98B29733B340DA337983164E0E813791CA07F36EC9702D9A309A862FEAB2D6B`

---

## 🏷️ Search Keywords
`windows-update-repair` `reset-windows-update` `dism-online-cleanup` `sfc-scannow-fix` `softwaredistribution-clear` `catroot2-reset` `wuauserv-repair` `windows-11-update-fix` `windows-10-update-fix`

---

## ⚖️ License
MIT License. See `LICENSE` for details.
