# Windows Update Reset GUI

A powerful, step-by-step graphical utility to diagnose, reset, and repair Windows Update components, clear system caches, service CBS/DISM store corruptions, and monitor live log diagnostics.

Designed specifically for **Windows 10** and **Windows 11**.

![Windows Update Reset GUI](Screenshot_Actual.png)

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
  10. Configure service startup types & start services.
  11. Trigger Windows Update scan & download (`UsoClient`).
- **Restart Pending Detection**: Built-in live monitoring for pending system reboots (`HKLM\SOFTWARE\Microsoft\Windows\CurrentVersion\Component Based Servicing\RebootPending`).
- **Elevated UAC Auto-Relaunch**: Seamlessly prompts for Administrator privileges if executed standard.

---

## 🚀 How to Run

1. Download `WindowsUpdateResetGUI.exe` from Releases or the repository.
2. Right-click `WindowsUpdateResetGUI.exe` and select **Run as Administrator** (or double-click to accept the UAC prompt).

---

## 📄 Live Log Location
All repair activities and sub-process outputs are logged continuously to:
`%TEMP%\WindowsUpdateResetGUI.log`

---

## 🛡️ Security / SmartScreen Notice
When running administrative repair utilities, Windows SmartScreen or Antivirus programs may display warnings regarding elevated system service modifications or unsigned executables.

If prompted:
1. Click **More info**
2. Click **Run anyway**

---

## 🔑 Hash Verification (SHA-256)
You can verify file integrity in PowerShell:

```powershell
Get-FileHash WindowsUpdateResetGUI.exe -Algorithm SHA256
```

**Expected Hash:**
`C98B29733B340DA337983164E0E813791CA07F36EC9702D9A309A862FEAB2D6B`

---

## ⚖️ License
Distributed under the MIT License. See `LICENSE` for more information.
