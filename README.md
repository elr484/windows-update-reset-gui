# Windows Update Reset GUI (v2.0)

A step-by-step graphical utility to reset Windows Update components, purge corrupted caches, repair DISM & SFC system integrity, and view live repair logs.

Designed specifically for **Windows 10** and **Windows 11**.

![Windows Update Reset GUI](Screenshot_Actual.png)

---

## ✨ Features (v2.0)

- **⚡ Quick Reset (~1 min) & 🛠️ Full Deep Repair Presets** — Run a fast 60-second service/cache reset (skipping DISM/SFC) or a complete 11-step component store repair.
- **Selective Step Checkboxes** — Toggle any individual repair step on or off, and double-click any completed step to inspect its execution summary.
- **Pre-Repair System Restore Point** — Optional one-click `Checkpoint-Computer` restore point before making service or registry changes.
- **Safe Scoped Registry & Group Policy Cleanup** — Resets Windows Update client IDs and update-specific policy keys without wiping unrelated OS `PolicyManager` settings or local `gpedit.msc` rules (unless explicitly opted in).
- **Disk Space Freed Counter** — Measures `SoftwareDistribution` and `Catroot2` before deletion and reports exact MB/GB freed.
- **Live Activity Sub-Banner & Matrix Log Viewer** — Streams the latest command/DISM output line live on the main window, plus a full live log dialog with auto-scroll, clipboard copy, and Notepad export.
- **Process-Tree Stop Termination** — Clicking **Stop** cleanly terminates the entire child process tree (`taskkill /F /T`) so `dism.exe` or `sfc.exe` never remain orphaned in the background.
- **Reboot Pending Detector & Restart Button** — Live detection for pending system restart requirements with a one-click **Restart PC** button.
- **UAC Auto-Elevation** — Automatically requests Administrator privileges on startup.

---

## 🛠️ Repair Steps Performed

1. **Stop Services** — Halts `wuauserv`, `BITS`, `cryptsvc`, `UsoSvc`, `dosvc`, `WaaSMedicSvc`, `appidsvc`, `TrustedInstaller`, and `msiserver`.
2. **QMGR Cleanup** — Removes background downloader job queue files (`qmgr*.dat` / `qmgr*.db`).
3. **Cache Purge** — Clears `SoftwareDistribution` and `Catroot2` folders and reports disk space freed.
4. **Safe Registry Cleanup** — Resets Windows Update client identity values, clears update-specific policy keys, and removes stuck `winsxs\pending.xml` (with backup).
5. **Network & Proxy Reset** — Resets BITS queue, Winsock catalog, and WinHTTP proxy settings.
6. **Permission Reset** — Restores default SDDL security descriptors for `BITS` and `wuauserv`.
7. **System & CBS Repair** — Audits UEFI partition font space, repairs corrupt CBS package registry entries, and runs real-time `DISM` & `SFC /scannow` scans.
8. **DLL Re-registration** — Re-registers core Windows Update and Cryptography libraries in `System32`.
9. **Group Policy Refresh** — Executes `gpupdate /force` (with an optional checkbox to purge local Group Policy folders if needed).
10. **Service Startup Configuration** — Re-enables and starts all update services.
11. **Trigger Update Scan** — Initiates `UsoClient` refresh, scan, and download cycles.

---

## 🔍 Common Error Codes Resolved

This utility helps resolve stuck update states and common Windows Update error codes:

- `0x80070002` / `0x80070003` — File / Path Not Found corruptions
- `0x800f081f` / `0x800f0906` / `0x800f0922` — CBS / DISM source & EFI partition space corruptions
- `0x800705b4` — Windows Update timeout errors
- `0x80240034` / `0x8024a000` — WU engine & download queue hangs
- `0x80070422` — Service disabled conflicts
- `0x80070020` — `SoftwareDistribution` file locking issues

---

## 🚀 How to Run

### Option A: Standalone Executable
1. Download **`WindowsUpdateResetGUI.exe`**.
2. Run it and accept the UAC Administrator prompt.

### Option B: Run from Python Source
```powershell
pip install -r requirements.txt
python WindowsUpdateResetGUI.py
```

---

## 📄 Log Output
Log output is stored continuously at:
`%TEMP%\WindowsUpdateResetGUI.log`

---

## 🔑 Hash Verification (SHA-256)

```powershell
Get-FileHash WindowsUpdateResetGUI.exe -Algorithm SHA256
```
`3597F3E00E648BDFDBA92485F26247A63E9547B43066A00EC8BCD92315162D19`

---

## 🏷️ Search Keywords
`windows-update-repair` `reset-windows-update` `dism-online-cleanup` `sfc-scannow-fix` `softwaredistribution-clear` `catroot2-reset` `wuauserv-repair` `windows-11-update-fix` `windows-10-update-fix`

---

## ⚖️ License
MIT License. See `LICENSE` for details.
