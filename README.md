# Windows Update Reset GUI

A powerful, step-by-step graphical utility written in Python (PyQt5) to diagnose, reset, and repair Windows Update components, clear system caches, service CBS/DISM store corruptions, and monitor live log diagnostics.

Designed specifically for **Windows 10** and **Windows 11**.

---

## ✨ Features

- **Step-by-Step Graphical Workflow**: Real-time progress bar, visual checkmarks, and dynamic timing estimation.
- **Live Master System Repair Log Viewer**: Built-in real-time log viewer dialog with matrix-style streaming text, auto-scroll, log copy, and Notepad integration.
- **Comprehensive 11-Step Repair Pipeline**:
  1. Stops core update services (`wuauserv`, `BITS`, `cryptsvc`, `UsoSvc`, `dosvc`, `WaaSMedicSvc`, `appidsvc`, `TrustedInstaller`, `msiserver`).
  2. Clears QMGR data and background downloader files.
  3. Purges corrupted `SoftwareDistribution` and `Catroot2` caches.
  4. Cleans update registry keys, pending queues, and `pending.xml`.
  5. Resets BITS queue and Winsock network stack (`netsh winsock reset`).
  6. Restores default service security descriptor permissions (SDDL).
  7. Runs CBS Component Store, EFI partition audit, and real-time async `DISM` & `SFC` system repairs.
  8. Re-registers all core Windows Update DLL assemblies.
  9. Clears and refreshes Group Policy caches (`gpupdate /force`).
  10. Reconfigures and guarantees core service startup types.
  11. Triggers fresh Windows Update scan and download cycles (`UsoClient`).
- **Restart Pending Detection**: Built-in live monitoring for pending system reboots (`HKLM\SOFTWARE\Microsoft\Windows\CurrentVersion\Component Based Servicing\RebootPending`).
- **Elevated UAC Auto-Relaunch**: Seamlessly prompts for Administrator privileges if executed standard.

---

## 🚀 How to Run

### Option 1: Run Python Script Directly (Recommended)
Make sure Python 3.x is installed.

1. Open PowerShell or Command Prompt as Administrator.
2. Run the script:
   ```bash
   python WindowsUpdateResetGUI.py
   ```
*(Note: Dependencies like `PyQt5` will be automatically installed silently on first launch if missing).*

---

## 📄 Live Log Location
All repair activities and sub-process outputs are logged continuously to:
`%TEMP%\WindowsUpdateResetGUI.log`

---

## 🛡️ Security / SmartScreen Notice
When running administrative repair utilities, Windows SmartScreen or Antivirus programs may display warnings regarding elevated system service modifications or unsigned scripts.

If prompted:
1. Click **More info**
2. Click **Run anyway**

---

## ⚖️ License
Distributed under the MIT License. See `LICENSE` for more information.
