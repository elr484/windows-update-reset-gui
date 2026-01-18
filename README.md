# Windows Update Reset GUI

Windows Update repair utility with a step-by-step graphical interface.
Resets Windows Update components, clears caches, repairs services, and detects restart-required state.

## Features
- Step-by-step GUI with progress and checkmarks
- Resets Windows Update services and components
- Clears SoftwareDistribution and Catroot2
- Repairs BITS and Windows Update services
- Detects if a system restart is required
- Designed for Windows 10 and Windows 11

## Download
Download the latest release from:
https://github.com/elr484/windows-update-reset-gui/releases

## Security / SmartScreen Notice
This utility is **unsigned**.
Windows SmartScreen may display a warning stating **"Unknown publisher"**.

To run:
1. Click **More info**
2. Click **Run anyway**

This is normal for independent utilities.

> Note: Some antivirus engines may report false positives for administrative repair tools.
> This is common for utilities that modify system services and registry settings.

## Hash Verification
You can verify file integrity with the following command:

```powershell
Get-FileHash WindowsUpdateResetGUI.exe -Algorithm SHA256
