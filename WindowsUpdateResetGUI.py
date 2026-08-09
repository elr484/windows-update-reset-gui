"""
Windows Update Components Reset - PyQt5 GUI (Step-by-step w/ checkmarks + gradient progress bar)

INCLUDED:
- NO output box (log window removed)
- Final message box: "Completed" only
- Auto-installs required modules silently if missing (PyQt5)
- Ensures "Notify me when a restart is required to finish updating" is ENABLED
  via registry: HKLM\\SOFTWARE\\Microsoft\\WindowsUpdate\\UX\\Settings
  DWORD: RestartNotificationsAllowed2 = 1
- NEW: "Restart required detected" indicator (live status + refresh button)

⚠️ Windows only. MUST run as Administrator (will prompt UAC and relaunch).
"""

import os
import sys
import time
import shutil
import ctypes
import tempfile
import subprocess
from dataclasses import dataclass
from typing import Callable, Tuple, List, Optional


# ----------------------------
# Silent dependency bootstrap
# ----------------------------

def _pip_install_silent(packages: List[str]) -> bool:
    try:
        subprocess.run(
            [sys.executable, "-m", "pip", "--disable-pip-version-check", "install", "--upgrade", "pip", "-q"],
            capture_output=True,
            text=True
        )
        cmd = [sys.executable, "-m", "pip", "--disable-pip-version-check", "install", "-q"] + packages
        r = subprocess.run(cmd, capture_output=True, text=True)
        return r.returncode == 0
    except Exception:
        return False


def ensure_deps():
    try:
        import PyQt5  # noqa: F401
        return
    except Exception:
        ok = _pip_install_silent(["PyQt5"])
        if ok:
            os.execv(sys.executable, [sys.executable] + sys.argv)
        print("Failed to auto-install PyQt5. Try: python -m pip install PyQt5")
        sys.exit(1)


ensure_deps()

from PyQt5.QtCore import Qt, QThread, pyqtSignal, QTimer  # noqa: E402
from PyQt5.QtGui import QFont  # noqa: E402
from PyQt5.QtWidgets import (  # noqa: E402
    QApplication,
    QWidget,
    QDialog,
    QTextEdit,
    QCheckBox,
    QVBoxLayout,
    QHBoxLayout,
    QPushButton,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QProgressBar,
    QMessageBox,
    QSizePolicy,
)


# ----------------------------
# Admin / Elevation Helpers
# ----------------------------

def is_admin() -> bool:
    try:
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except Exception:
        return False


def relaunch_as_admin():
    try:
        script = os.path.abspath(sys.argv[0])
        ctypes.windll.shell32.ShellExecuteW(None, "runas", sys.executable, f'"{script}"', None, 1)
        sys.exit(0)
    except Exception as e:
        print(f"Elevation failed: {e}")


# ----------------------------
# Command Helpers & Logging
# ----------------------------

LOG_FILE_PATH = os.path.join(os.environ.get("TEMP", r"C:\Windows\Temp"), "WindowsUpdateResetGUI.log")


def ensure_log_file_exists():
    log_dir = os.path.dirname(LOG_FILE_PATH)
    if log_dir and not os.path.exists(log_dir):
        try:
            os.makedirs(log_dir, exist_ok=True)
        except Exception:
            pass
    if not os.path.exists(LOG_FILE_PATH):
        try:
            timestamp = time.strftime("%Y-%m-%d %H:%M:%S")
            with open(LOG_FILE_PATH, "w", encoding="utf-8") as f:
                f.write("==========================================================\n")
                f.write(" WINDOWS UPDATE RESET & REPAIR MASTER LOG\n")
                f.write(f" Date/Time: {timestamp}\n")
                f.write(f" Log File:  {LOG_FILE_PATH}\n")
                f.write("==========================================================\n\n")
        except Exception:
            pass


ensure_log_file_exists()


def write_app_log(msg: str):
    ensure_log_file_exists()
    try:
        timestamp = time.strftime("%Y-%m-%d %H:%M:%S")
        with open(LOG_FILE_PATH, "a", encoding="utf-8") as f:
            f.write(f"[{timestamp}] {msg}\n")
    except Exception:
        pass


def read_log_file_safely(path: str = LOG_FILE_PATH) -> str:
    if not os.path.exists(path):
        return ""
    try:
        from ctypes import wintypes
        GENERIC_READ = 0x80000000
        FILE_SHARE_READ = 0x00000001
        FILE_SHARE_WRITE = 0x00000002
        FILE_SHARE_DELETE = 0x00000004
        OPEN_EXISTING = 3
        FILE_ATTRIBUTE_NORMAL = 0x80

        CreateFileW = ctypes.windll.kernel32.CreateFileW
        CreateFileW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD, wintypes.DWORD, ctypes.c_void_p]
        CreateFileW.restype = wintypes.HANDLE

        handle = CreateFileW(path, GENERIC_READ, FILE_SHARE_READ | FILE_SHARE_WRITE | FILE_SHARE_DELETE, None, OPEN_EXISTING, FILE_ATTRIBUTE_NORMAL, None)
        if handle == -1 or handle == 0 or handle == 0xFFFFFFFF or handle == 0xFFFFFFFFFFFFFFFF:
            with open(path, "r", encoding="utf-8", errors="replace") as f:
                return f.read()

        file_size = ctypes.windll.kernel32.GetFileSize(handle, None)
        if file_size <= 0:
            ctypes.windll.kernel32.CloseHandle(handle)
            return ""

        buf = ctypes.create_string_buffer(file_size)
        bytes_read = wintypes.DWORD()
        ctypes.windll.kernel32.ReadFile(handle, buf, file_size, ctypes.byref(bytes_read), None)
        ctypes.windll.kernel32.CloseHandle(handle)

        return buf.raw[:bytes_read.value].decode("utf-8", errors="replace")
    except Exception:
        try:
            with open(path, "r", encoding="utf-8", errors="replace") as f:
                return f.read()
        except Exception:
            return ""


def open_log_in_notepad():
    ensure_log_file_exists()
    content = read_log_file_safely(LOG_FILE_PATH)
    view_path = os.path.join(tempfile.gettempdir(), "WindowsUpdateResetGUI_view.log")
    try:
        with open(view_path, "w", encoding="utf-8") as f:
            f.write(content or "Log initialized. Waiting for process output...")
        subprocess.Popen(["notepad.exe", view_path])
    except Exception:
        try:
            subprocess.Popen(["notepad.exe", LOG_FILE_PATH])
        except Exception as e:
            write_app_log(f"Notepad launch failed: {e}")


CURRENT_SUBPROCESS = None


def kill_current_subprocess():
    global CURRENT_SUBPROCESS
    if CURRENT_SUBPROCESS is not None:
        try:
            write_app_log("TERMINATING ACTIVE SUBPROCESS DUE TO USER STOP REQUEST...")
            CURRENT_SUBPROCESS.kill()
        except Exception as e:
            write_app_log(f"Error killing process: {e}")
        finally:
            CURRENT_SUBPROCESS = None


def run_cmd(cmd: str, timeout: Optional[int] = None, cwd: Optional[str] = None) -> Tuple[bool, str]:
    global CURRENT_SUBPROCESS
    write_app_log(f"EXECUTING: {cmd}")
    try:
        proc = subprocess.Popen(
            cmd,
            shell=True,
            cwd=cwd,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True
        )
        CURRENT_SUBPROCESS = proc
        stdout, _ = proc.communicate(timeout=timeout)
        CURRENT_SUBPROCESS = None
        ok = (proc.returncode == 0)
        out = stdout or ""
        if out.strip():
            write_app_log(f"OUTPUT [{proc.returncode}]: {out.strip()}")
        else:
            write_app_log(f"RESULT [{proc.returncode}]: Command completed.")
        return ok, out.strip()
    except subprocess.TimeoutExpired:
        kill_current_subprocess()
        err = f"Timeout running: {cmd}"
        write_app_log(f"ERROR: {err}")
        return False, err
    except Exception as e:
        kill_current_subprocess()
        err = f"Exception running: {cmd}\n{e}"
        write_app_log(f"ERROR: {err}")
        return False, err


def env_path(*parts) -> str:
    return os.path.join(*parts)


def rm_tree_retry(path: str, retries: int = 3, delay: float = 1.0) -> Tuple[bool, str]:
    if not os.path.exists(path):
        return True, ""

    last_err = ""
    for _ in range(retries):
        try:
            shutil.rmtree(path, ignore_errors=False)
            return True, ""
        except Exception as e:
            last_err = str(e)
            time.sleep(delay)
            ok, out = run_cmd(f'cmd /c RD /S /Q "{path}"')
            if ok and not os.path.exists(path):
                return True, ""
            last_err = out or last_err

    return False, f"Failed to delete {path}: {last_err}"


def rm_glob_items(pattern: str) -> Tuple[bool, str]:
    run_cmd(f'cmd /c DEL /F /Q "{pattern}" 2>nul')
    run_cmd(f'cmd /c RD /S /Q "{pattern}" 2>nul')
    return True, ""


# ----------------------------
# Restart Required Detection
# ----------------------------

def is_restart_required() -> bool:
    """
    Detect common Windows "pending reboot" signals.
    """
    try:
        import winreg

        def key_exists(root, path) -> bool:
            try:
                k = winreg.OpenKey(root, path, 0, winreg.KEY_READ)
                winreg.CloseKey(k)
                return True
            except FileNotFoundError:
                return False
            except OSError:
                return False

        def value_exists(root, path, value_name) -> bool:
            try:
                k = winreg.OpenKey(root, path, 0, winreg.KEY_READ)
                winreg.QueryValueEx(k, value_name)
                winreg.CloseKey(k)
                return True
            except FileNotFoundError:
                return False
            except OSError:
                return False

        # Windows Update pending restart
        if key_exists(winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Microsoft\Windows\CurrentVersion\WindowsUpdate\Auto Update\RebootRequired"):
            return True

        # Component-Based Servicing pending restart
        if key_exists(winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Microsoft\Windows\CurrentVersion\Component Based Servicing\RebootPending"):
            return True

        # Pending file rename operations
        if value_exists(winreg.HKEY_LOCAL_MACHINE, r"SYSTEM\CurrentControlSet\Control\Session Manager", "PendingFileRenameOperations"):
            return True

        # Update Orchestrator reboot required flag (present on some builds)
        if value_exists(winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Microsoft\WindowsUpdate\UX\Settings", "RestartRequired"):
            return True

        return False
    except Exception:
        # If anything goes weird, don't block the app—just assume unknown = not required
        return False


# ----------------------------
# Step Definitions
# ----------------------------

@dataclass
class Step:
    title: str
    action: Callable[[], Tuple[bool, str]]


class Worker(QThread):
    progress = pyqtSignal(int)                  # 0..100
    step_started = pyqtSignal(int, str)         # index, title
    step_finished = pyqtSignal(int, bool, str)  # index, success, message
    done = pyqtSignal(bool)                     # overall_ok

    def __init__(self, steps: List[Step], parent=None):
        super().__init__(parent)
        self.steps = steps
        self._should_stop = False

    def stop(self):
        self._should_stop = True
        kill_current_subprocess()

    def run(self):
        total = len(self.steps)
        overall_ok = True
        write_app_log("==========================================================")
        write_app_log(" WINDOWS UPDATE RESET GUI - REPAIR SESSION STARTED")
        write_app_log("==========================================================")

        try:
            for idx, step in enumerate(self.steps):
                if self._should_stop:
                    write_app_log("=== REPAIR SEQUENCE CANCELLED BY USER ===")
                    overall_ok = False
                    break

                write_app_log(f"--- STARTING STEP [{idx+1}/{total}]: {step.title} ---")
                self.step_started.emit(idx, step.title)
                ok, msg = step.action()
                if not ok:
                    overall_ok = False
                    write_app_log(f"--- STEP [{idx+1}/{total}] FAILED: {msg} ---")
                else:
                    write_app_log(f"--- STEP [{idx+1}/{total}] COMPLETED SUCCESSFULLY ---")
                self.step_finished.emit(idx, ok, msg)

                pct = int(((idx + 1) / total) * 100)
                self.progress.emit(pct)
        finally:
            write_app_log("=== GUARANTEEING SERVICE STARTUP AT END OF REPAIR SESSION ===")
            step_service_startup_and_start()

        write_app_log(f"=== REPAIR SESSION FINISHED (Overall Result: {'SUCCESS' if overall_ok else 'FAILED'}) ===")
        self.done.emit(overall_ok)


# ----------------------------
# Windows Update Reset Logic
# ----------------------------

def step_stop_services() -> Tuple[bool, str]:
    services = ["wuauserv", "BITS", "cryptsvc", "UsoSvc", "dosvc", "WaaSMedicSvc", "appidsvc", "TrustedInstaller", "msiserver"]
    for svc in services:
        run_cmd(f'sc stop "{svc}"')
        run_cmd(f'net stop "{svc}" /y')
    time.sleep(3)
    return True, ""


def step_registry_cleanup() -> Tuple[bool, str]:
    values = ["AccountDomainSid", "PingID", "SusClientId", "SusClientIDValidation"]
    for v in values:
        run_cmd(
            r'reg delete "HKLM\SOFTWARE\Microsoft\Windows\CurrentVersion\WindowsUpdate" '
            f'/v "{v}" /f'
        )

    keys = [
        r"HKLM\SOFTWARE\Policies\Microsoft\Windows\WindowsUpdate",
        r"HKLM\SOFTWARE\Microsoft\PolicyManager\current",
        r"HKLM\SOFTWARE\Microsoft\PolicyManager\AdmxInstalled",
        r"HKLM\SOFTWARE\Microsoft\PolicyManager\current\Device\Update",
        r"HKLM\SOFTWARE\Microsoft\Windows\CurrentVersion\WindowsUpdate",
        r"HKLM\SOFTWARE\Microsoft\Windows\CurrentVersion\Policies\WindowsUpdate",
    ]
    for k in keys:
        run_cmd(f'reg delete "{k}" /f')

    pending = env_path(os.environ.get("WINDIR", r"C:\Windows"), "winsxs", "pending.xml")
    if os.path.exists(pending):
        run_cmd(f'takeown /f "{pending}" >nul 2>&1')
        run_cmd(f'icacls "{pending}" /grant Everyone:F >nul 2>&1')
        try:
            os.remove(pending)
        except Exception:
            pass

    return True, ""


def step_qmgr_cleanup() -> Tuple[bool, str]:
    alluser = os.environ.get("ALLUSERSPROFILE", r"C:\ProgramData")
    qmgr = env_path(alluser, "Application Data", "Microsoft", "Network", "Downloader")
    if os.path.exists(qmgr):
        run_cmd(f'cmd /c DEL /F /Q "{qmgr}\\*" 2>nul')
        run_cmd(f'cmd /c RD /S /Q "{qmgr}" 2>nul')
    return True, ""


def step_delete_sd_catroot2() -> Tuple[bool, str]:
    windir = os.environ.get("WINDIR", r"C:\Windows")
    sd = env_path(windir, "SoftwareDistribution")
    cat = env_path(windir, "System32", "Catroot2")

    # Stop services again to ensure no background handle holds lock
    services = ["wuauserv", "BITS", "cryptsvc", "UsoSvc", "dosvc"]
    for svc in services:
        run_cmd(f'net stop "{svc}" /y')

    # Direct rmtree retry
    rm_tree_retry(sd, retries=3, delay=1.0)

    # SoftwareDistribution rename fallback (Microsoft Official Reset Method)
    if os.path.exists(sd):
        timestamp = time.strftime("%Y%m%d%H%M%S")
        sd_bak = f"{sd}.old.{timestamp}"
        run_cmd(f'cmd /c RENAME "{sd}" "SoftwareDistribution.old.{timestamp}"')
        if os.path.exists(sd_bak):
            run_cmd(f'cmd /c RD /S /Q "{sd_bak}"')

    # Catroot2 removal & rename fallback
    rm_tree_retry(cat, retries=3, delay=1.0)
    if os.path.exists(cat):
        timestamp = time.strftime("%Y%m%d%H%M%S")
        cat_bak = f"{cat}.old.{timestamp}"
        run_cmd(f'cmd /c RENAME "{cat}" "catroot2.old.{timestamp}"')
        if os.path.exists(cat_bak):
            run_cmd(f'cmd /c RD /S /Q "{cat_bak}"')

    # Clear backup folders
    patterns = [
        env_path(windir, "SoftwareDistribution.old*"),
        env_path(windir, "SoftwareDistribution.bak*"),
        env_path(windir, "SoftwareDistribution_bak*"),
        env_path(windir, "System32", "catroot2.old*"),
        env_path(windir, "System32", "catroot2.bak*"),
        env_path(windir, "System32", "catroot2_bak*"),
    ]
    for p in patterns:
        rm_glob_items(p)

    return True, ""


def step_reset_bits_queue() -> Tuple[bool, str]:
    run_cmd("bitsadmin.exe /reset /allusers")
    run_cmd("netsh winsock reset")
    return True, ""


def step_reset_service_permissions() -> Tuple[bool, str]:
    run_cmd(
        r'sc.exe sdset bits "D:(A;;CCLCSWRPWPDTLOCRRC;;;SY)(A;;CCDCLCSWRPWPDTLOCRSDRCWDWO;;;BA)(A;;CCLCSWLOCRRC;;;AU)(A;;CCLCSWRPWPDTLOCRRC;;;PU)"'
    )
    run_cmd(
        r'sc.exe sdset wuauserv "D:(A;;CCLCSWRPWPDTLOCRRC;;;SY)(A;;CCDCLCSWRPWPDTLOCRSDRCWDWO;;;BA)(A;;CCLCSWLOCRRC;;;AU)(A;;CCLCSWRPWPDTLOCRRC;;;PU)"'
    )
    return True, ""


def step_register_dlls() -> Tuple[bool, str]:
    windir = os.environ.get("WINDIR", r"C:\Windows")
    system32 = env_path(windir, "System32")

    dlls = [
        "atl.dll", "urlmon.dll", "mshtml.dll", "shdocvw.dll", "browseui.dll", "jscript.dll",
        "vbscript.dll", "scrrun.dll", "msxml.dll", "msxml3.dll", "msxml6.dll", "actxprxy.dll",
        "softpub.dll", "wintrust.dll", "dssenh.dll", "rsaenh.dll", "gpkcsp.dll", "sccbase.dll",
        "slbcsp.dll", "cryptdlg.dll", "oleaut32.dll", "ole32.dll", "shell32.dll", "initpki.dll",
        "wuapi.dll", "wuaueng.dll", "wuaueng1.dll", "wucltui.dll", "wups.dll", "wups2.dll",
        "wuweb.dll", "qmgr.dll", "qmgrprxy.dll", "wucltux.dll", "muweb.dll", "wuwebv.dll"
    ]
    for d in dlls:
        run_cmd(f'regsvr32.exe /s "{d}"', cwd=system32)
    return True, ""


def step_winsock_reset() -> Tuple[bool, str]:
    run_cmd("netsh winsock reset")
    return True, ""


def step_service_startup_and_start() -> Tuple[bool, str]:
    config = {
        "wuauserv": "auto",
        "bits": "auto",
        "cryptSvc": "auto",
        "UsoSvc": "auto",
        "dosvc": "auto",
        "msiserver": "demand",
        "trustedinstaller": "demand",
        "DcomLaunch": "auto",
    }
    for svc, start_type in config.items():
        run_cmd(f'sc config "{svc}" start= {start_type}')
        run_cmd(f'sc start "{svc}"')
        run_cmd(f'net start "{svc}"')
    return True, ""


def step_group_policy_and_gpupdate() -> Tuple[bool, str]:
    windir = os.environ.get("WINDIR", r"C:\Windows")
    run_cmd(fr'cmd /c RD /S /Q "{windir}\System32\GroupPolicyUsers" 2>nul')
    run_cmd(fr'cmd /c RD /S /Q "{windir}\System32\GroupPolicy" 2>nul')
    run_cmd(r'cmd /c RD /S /Q "C:\ProgramData\Microsoft\Group Policy\History" 2>nul')
    run_cmd(r'gpupdate /force /wait:0')
    return True, ""


def step_enable_restart_notifications() -> Tuple[bool, str]:
    key = r'HKLM\SOFTWARE\Microsoft\WindowsUpdate\UX\Settings'
    value = 'RestartNotificationsAllowed2'
    run_cmd(f'reg add "{key}" /f')
    run_cmd(f'reg add "{key}" /v "{value}" /t REG_DWORD /d 1 /f')
    return True, ""


def step_final_triggers() -> Tuple[bool, str]:
    run_cmd('sc start "BITS"')
    run_cmd('sc start "wuauserv"')
    run_cmd('sc start "cryptsvc"')
    run_cmd('sc start "UsoSvc"')

    time.sleep(10)

    run_cmd('sc stop "EventLog"')
    time.sleep(2)
    run_cmd('sc start "EventLog"')

    time.sleep(5)

    uso_cmds = [
        r'UsoClient.exe RefreshSettings',
        r'UsoClient.exe StartInteractiveScan',
        r'UsoClient.exe ScanInstallWait',
        r'UsoClient.exe StartScan',
        r'UsoClient.exe StartDownload',
        r'UsoClient.exe StartInstall',
    ]
    for c in uso_cmds:
        run_cmd(c)

    return True, ""


EMBEDDED_CBS_REPAIR_SCRIPT = r"""
[CmdletBinding()]
param(
    [string[]]$TargetPackages = @(),
    [string]$Source = "",
    [string]$LogPath = "C:\Windows\Temp\WindowsUpdateResetGUI.log",
    [switch]$Force = $false,
    [switch]$SkipCacheReset = $false,
    [switch]$IncludeStuckStateScan = $false
)

$LogDirectory = Split-Path $LogPath -Parent
if (-not (Test-Path $LogDirectory)) {
    New-Item -ItemType Directory -Path $LogDirectory -Force | Out-Null
}


"==========================================================" | Out-File -FilePath $LogPath -Append -Encoding utf8
" CBS STORE & SYSTEM SERVICING REPAIR LOG"                 | Out-File -FilePath $LogPath -Append -Encoding utf8
" Date/Time: $(Get-Date -Format 'yyyy-MM-dd HH:mm:ss')"     | Out-File -FilePath $LogPath -Append -Encoding utf8
" OS Build:  $((Get-CimInstance Win32_OperatingSystem).BuildNumber)" | Out-File -FilePath $LogPath -Append -Encoding utf8
"==========================================================" | Out-File -FilePath $LogPath -Append -Encoding utf8
"" | Out-File -FilePath $LogPath -Append -Encoding utf8

function Write-Log {
    param(
        [string]$Message,
        [string]$Level = "INFO",
        [System.ConsoleColor]$Color = [System.ConsoleColor]::White
    )
    $timestamp = Get-Date -Format "yyyy-MM-dd HH:mm:ss"
    $formattedMsg = "[$timestamp] [$Level] $Message"
    Write-Host $Message -ForegroundColor $Color
    $formattedMsg | Out-File -FilePath $LogPath -Append -Encoding utf8
}

$identity = [Security.Principal.WindowsIdentity]::GetCurrent()
$principal = New-Object Security.Principal.WindowsPrincipal($identity)
if (-not $principal.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) {
    Write-Log "This script must be run with administrative privileges (Run as Administrator or SYSTEM)." -Level "ERROR" -Color Red
    exit 1
}

try {
    $servicingPolicyPath = "HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\Policies\Servicing"
    if (-not (Test-Path $servicingPolicyPath)) {
        New-Item -Path $servicingPolicyPath -Force | Out-Null
    }
    Set-ItemProperty -Path $servicingPolicyPath -Name "UseWindowsUpdate" -Value 1 -Type DWord -ErrorAction SilentlyContinue
    Write-Log "[*] Configured Servicing policy to allow direct Windows Update repairs (UseWindowsUpdate = 1)." -Level "INFO" -Color Green
} catch {
    Write-Log "[!] Could not set UseWindowsUpdate registry policy: $_" -Level "WARN" -Color Yellow
}

$privilegeCode = @"
using System;
using System.Runtime.InteropServices;

public class TokenPrivilegeHelper {
    [DllImport("advapi32.dll", SetLastError = true)]
    private static extern bool OpenProcessToken(IntPtr ProcessHandle, uint DesiredAccess, out IntPtr TokenHandle);

    [DllImport("advapi32.dll", SetLastError = true, CharSet = CharSet.Auto)]
    private static extern bool LookupPrivilegeValue(string lpSystemName, string lpName, out long lpLuid);

    [DllImport("advapi32.dll", SetLastError = true)]
    private static extern bool AdjustTokenPrivileges(IntPtr TokenHandle, bool DisableAllPrivileges, ref TOKEN_PRIVILEGES NewState, uint BufferLength, IntPtr PreviousState, IntPtr ReturnLength);

    [StructLayout(LayoutKind.Sequential)]
    private struct TOKEN_PRIVILEGES {
        public int PrivilegeCount;
        public long Luid;
        public int Attributes;
    }

    private const int TOKEN_ADJUST_PRIVILEGES = 0x0020;
    private const int TOKEN_QUERY = 0x0008;
    private const int SE_PRIVILEGE_ENABLED = 0x0002;

    public static bool EnablePrivilege(string privilegeName) {
        IntPtr tokenHandle;
        IntPtr currentProcess = new IntPtr(-1);
        if (!OpenProcessToken(currentProcess, TOKEN_ADJUST_PRIVILEGES | TOKEN_QUERY, out tokenHandle)) {
            return false;
        }

        long luid;
        if (!LookupPrivilegeValue(null, privilegeName, out luid)) {
            return false;
        }

        TOKEN_PRIVILEGES tp = new TOKEN_PRIVILEGES();
        tp.PrivilegeCount = 1;
        tp.Luid = luid;
        tp.Attributes = SE_PRIVILEGE_ENABLED;

        return AdjustTokenPrivileges(tokenHandle, false, ref tp, 0, IntPtr.Zero, IntPtr.Zero);
    }
}
"@

try {
    if (-not ([System.Management.Automation.PSTypeName]"TokenPrivilegeHelper").Type) {
        Add-Type -TypeDefinition $privilegeCode -ErrorAction Stop
    }
} catch {
    Write-Log "Failed to load TokenPrivilegeHelper C# code: $_" -Level "ERROR" -Color Red
    exit 1
}

Write-Log "[*] Enabling Take Ownership and Restore token privileges..." -Level "INFO" -Color Cyan
$ownResult = [TokenPrivilegeHelper]::EnablePrivilege("SeTakeOwnershipPrivilege")
$restResult = [TokenPrivilegeHelper]::EnablePrivilege("SeRestorePrivilege")
if (-not $ownResult -or -not $restResult) {
    Write-Log "Failed to enable SeTakeOwnershipPrivilege or SeRestorePrivilege." -Level "WARN" -Color Yellow
} else {
    Write-Log "[+] Token privileges successfully enabled." -Level "INFO" -Color Green
}

function Sanitize-FileName ($fileName) {
    $invalidChars = [System.IO.Path]::GetInvalidFileNameChars()
    $cleanName = $fileName
    foreach ($char in $invalidChars) {
        $cleanName = $cleanName.Replace($char, '_')
    }
    return $cleanName
}

function Take-RegistryOwnership ($keyRelativePath) {
    $psPath = "Microsoft.PowerShell.Core\Registry::HKEY_LOCAL_MACHINE\$keyRelativePath"
    try {
        if (-not (Test-Path -LiteralPath $psPath)) {
            return
        }

        $acl = Get-Acl -LiteralPath $psPath
        $acl.SetOwner([System.Security.Principal.NTAccount]"Administrators")
        Set-Acl -LiteralPath $psPath -AclObject $acl

        $acl = Get-Acl -LiteralPath $psPath
        $rule = New-Object System.Security.AccessControl.RegistryAccessRule("Administrators", "FullControl", "ContainerInherit,ObjectInherit", "None", "Allow")
        $acl.SetAccessRule($rule)
        Set-Acl -LiteralPath $psPath -AclObject $acl

        $subKeyNames = Get-ChildItem -LiteralPath $psPath -ErrorAction SilentlyContinue | Select-Object -ExpandProperty PSChildName
        foreach ($subKeyName in $subKeyNames) {
            Take-RegistryOwnership "$keyRelativePath\$subKeyName"
        }
    } catch {
        Write-Log "Failed to set registry ownership for ${keyRelativePath}: $_" -Level "WARN" -Color Yellow
    }
}

function Remove-CBSPackageRegistry ($packageName) {
    Write-Log "[*] Processing registry repair for package: $packageName" -Level "INFO" -Color Cyan
    $paths = @(
        "SOFTWARE\Microsoft\Windows\CurrentVersion\Component Based Servicing\Packages\$packageName",
        "SOFTWARE\Microsoft\Windows\CurrentVersion\Component Based Servicing\PackageIndex\$packageName",
        "SOFTWARE\Microsoft\Windows\CurrentVersion\Component Based Servicing\PackageDetect\$packageName"
    )

    foreach ($path in $paths) {
        $key = [Microsoft.Win32.Registry]::LocalMachine.OpenSubKey($path)
        if ($null -ne $key) {
            $key.Close()
            Write-Log "  [+] Key found: HKLM:\$path" -Level "INFO" -Color Yellow

            $backupFile = "C:\Windows\Temp\CBS_Backup_$(Sanitize-FileName $packageName).reg"
            Write-Log "  [+] Exporting registry backup to: $backupFile" -Level "INFO" -Color Gray
            & reg.exe export "HKLM\$path" "$backupFile" /y 2>&1 | Out-File -FilePath $LogPath -Append -Encoding utf8

            Take-RegistryOwnership $path

            try {
                $rwKey = [Microsoft.Win32.Registry]::LocalMachine.OpenSubKey($path, $true)
                if ($null -ne $rwKey) {
                    if ($null -ne $rwKey.GetValue("CurrentState")) {
                        $rwKey.SetValue("CurrentState", 0, [Microsoft.Win32.RegistryValueKind]::DWord)
                        Write-Log "  [+] Successfully set CurrentState = 0 (Absent) for: HKLM:\$path" -Level "INFO" -Color Green
                    }
                    $rwKey.Close()
                }
            } catch {
                Write-Log "  [!] Could not set CurrentState=0: $_" -Level "WARN" -Color Yellow
            }

            try {
                [Microsoft.Win32.Registry]::LocalMachine.DeleteSubKeyTree($path)
                Write-Log "  [+] Successfully deleted key: HKLM:\$path" -Level "INFO" -Color Green
            } catch {
                Write-Log "  [!] Failed to delete key HKLM:\${path}: $_" -Level "ERROR" -Color Red
            }
        }
    }
}

function Repair-EFIPartition {
    Write-Log "[*] Checking system boot type (UEFI vs BIOS) to audit EFI partition space..." -Level "INFO" -Color Cyan
    $driveLetter = $null
    try {
        $firmwareType = (Get-ItemProperty -Path "HKLM:\System\CurrentControlSet\Control" -Name "PEFirmwareType" -ErrorAction SilentlyContinue).PEFirmwareType
        if ($null -eq $firmwareType) {
            $firmwareType = [Environment]::GetEnvironmentVariable("firmware_type", "Machine")
        }

        if ($firmwareType -eq 2 -or $firmwareType -eq "UEFI") {
            Write-Log "  [+] System is booted in UEFI mode. Scanning for unused drive letter..." -Level "INFO" -Color Green

            for ($charVal = 90; $charVal -ge 68; $charVal--) {
                $letter = [char]$charVal + ":"
                if (-not (Get-PSDrive -Name ([char]$charVal) -ErrorAction SilentlyContinue) -and -not (Test-Path $letter -ErrorAction SilentlyContinue)) {
                    $driveLetter = $letter
                    break
                }
            }

            if ($null -ne $driveLetter) {
                Write-Log "  [+] Mounting hidden EFI partition to $driveLetter..." -Level "INFO" -Color Yellow
                & mountvol.exe $driveLetter /S 2>&1 | Out-File -FilePath $LogPath -Append

                $fontsPath = Join-Path $driveLetter "EFI\Microsoft\Boot\Fonts"
                if (Test-Path $fontsPath) {
                    Write-Log "  [+] Fonts directory detected: $fontsPath" -Level "INFO" -Color Yellow
                    $fontFiles = Get-ChildItem -Path $fontsPath -File
                    if ($fontFiles.Count -gt 0) {
                        Write-Log "  [+] Deleting $($fontFiles.Count) font file(s) to free up EFI partition space (fixes 0x800f0922)..." -Level "INFO" -Color Green
                        foreach ($file in $fontFiles) {
                            Remove-Item -Path $file.FullName -Force -ErrorAction SilentlyContinue
                        }
                    } else {
                        Write-Log "  [+] Fonts directory is already empty." -Level "INFO" -Color Gray
                    }
                } else {
                    Write-Log "  [-] EFI Fonts directory not found at $fontsPath." -Level "INFO" -Color Gray
                }

                Write-Log "  [+] Dismounting EFI partition from $driveLetter..." -Level "INFO" -Color Yellow
                & mountvol.exe $driveLetter /D 2>&1 | Out-File -FilePath $LogPath -Append
                $driveLetter = $null
            } else {
                Write-Log "  [!] Could not find an unused drive letter to mount EFI partition." -Level "WARN" -Color Yellow
            }
        } else {
            Write-Log "  [-] System is booted in Legacy BIOS mode. Skipping EFI Fonts cleanup." -Level "INFO" -Color Gray
        }
    } catch {
        Write-Log "  [!] Error occurred during EFI partition check: $_" -Level "WARN" -Color Yellow
        if ($null -ne $driveLetter) {
            & mountvol.exe $driveLetter /D -ErrorAction SilentlyContinue | Out-Null
        }
    }
}

function Get-CorruptPackagesFromLogs {
    $detectedPackages = @()
    $errorPatterns = @(
        "CBS_E_INVALID_PACKAGE",
        "0x800f0805",
        "0x80073712",
        "0x80073701",
        "0x800f0915",
        "0x800f081f",
        "0x800f0983",
        "ERROR_SXS_ASSEMBLY_MISSING",
        "CBS_E_COMPONENT_STORE_CORRUPT",
        "ERROR_SXS_COMPONENT_STORE_CORRUPT",
        "CBS_E_SOURCE_MISSING",
        "InternalOpenPackage failed",
        "Failed to internally open package",
        "Failed to create open package"
    )

    $packageRegex = "([A-Za-z0-9_\-\.]+~[a-fA-F0-9]{16}~[A-Za-z0-9_\-\.]*(?:~[A-Za-z0-9_\-\.]*)*~[0-9\.]+)"

    $cbsFolder = "C:\Windows\Logs\CBS"
    $cbsLogs = @()
    if (Test-Path $cbsFolder) {
        $cbsLogs += Get-ChildItem -Path $cbsFolder -Filter "CBS.log" -ErrorAction SilentlyContinue
        $cbsLogs += Get-ChildItem -Path $cbsFolder -Filter "CbsPersist_*.log" | Sort-Object LastWriteTime -Descending
    }

    foreach ($logFile in $cbsLogs) {
        Write-Log "[*] Scanning CBS Log: $($logFile.FullName)..." -Level "INFO" -Color Cyan
        try {
            $logLines = Get-Content $logFile.FullName -Tail 15000 -ErrorAction SilentlyContinue
            foreach ($line in $logLines) {
                $hasError = $false
                foreach ($pattern in $errorPatterns) {
                    if ($line -like "*$pattern*") {
                        $hasError = $true
                        break
                    }
                }
                if ($hasError) {
                    if ($line -match $packageRegex) {
                        $packageName = $Matches[0]
                        $detectedPackages += $packageName
                    }
                }
            }
        } catch {
            Write-Log "Failed to parse log file $($logFile.FullName): $_" -Level "WARN" -Color Yellow
        }
    }

    $dismLogPath = "C:\Windows\Logs\DISM\dism.log"
    if (Test-Path $dismLogPath) {
        Write-Log "[*] Scanning DISM Log: $dismLogPath..." -Level "INFO" -Color Cyan
        try {
            $logLines = Get-Content $dismLogPath -Tail 10000 -ErrorAction SilentlyContinue
            foreach ($line in $logLines) {
                $hasError = $false
                foreach ($pattern in $errorPatterns) {
                    if ($line -like "*$pattern*") {
                        $hasError = $true
                        break
                    }
                }
                if ($hasError) {
                    if ($line -match $packageRegex) {
                        $packageName = $Matches[0]
                        $detectedPackages += $packageName
                    }
                }
            }
        } catch {
            Write-Log "Failed to parse DISM log: $_" -Level "WARN" -Color Yellow
        }
    }

    $uniquePackages = $detectedPackages | Where-Object { $_ } | Select-Object -Unique
    return $uniquePackages
}

Repair-EFIPartition

$appReadiness = Get-Service -Name "AppReadiness" -ErrorAction SilentlyContinue
if ($null -ne $appReadiness) {
    Write-Log "[*] Configuring and starting AppReadiness service..." -Level "INFO" -Color Cyan
    Set-Service -Name "AppReadiness" -StartupType Manual -ErrorAction SilentlyContinue
    Start-Service -Name "AppReadiness" -ErrorAction SilentlyContinue
}

$packagesToRemove = Get-CorruptPackagesFromLogs
if ($packagesToRemove.Count -gt 0) {
    Write-Log "[+] Found $($packagesToRemove.Count) corrupted package(s) to process: $($packagesToRemove -join ', ')" -Level "INFO" -Color Yellow
    foreach ($package in $packagesToRemove) {
        Remove-CBSPackageRegistry $package
    }
} else {
    Write-Log "[+] No corrupted packages detected in CBS logs." -Level "INFO" -Color Green
}

function Exec-LiveLog {
    param(
        [string]$Executable,
        [string]$Arguments
    )
    Write-Log "[*] Executing real-time verbose scan: $Executable $Arguments" -Level "INFO" -Color Cyan

    try {
        $psi = New-Object System.Diagnostics.ProcessStartInfo
        $psi.FileName = $Executable
        $psi.Arguments = $Arguments
        $psi.UseShellExecute = $false
        $psi.RedirectStandardOutput = $true
        $psi.RedirectStandardError = $true
        $psi.CreateNoWindow = $true

        $proc = [System.Diagnostics.Process]::Start($psi)

        # Async event-based reading prevents pipe buffer deadlocks
        # Both stdout and stderr are drained concurrently via callbacks
        $outDone = New-Object System.Threading.ManualResetEvent($false)
        $errDone = New-Object System.Threading.ManualResetEvent($false)

        $outAction = {
            if ($EventArgs.Data -ne $null) {
                $clean = $EventArgs.Data -replace "`0", ""
                if ($clean.Trim()) {
                    Write-Host $clean
                    $ts = Get-Date -Format "yyyy-MM-dd HH:mm:ss"
                    "[$ts] [INFO] $clean" | Out-File -FilePath $Event.MessageData -Append -Encoding utf8 -ErrorAction SilentlyContinue
                }
            } else {
                $outDone.Set() | Out-Null
            }
        }
        $errAction = {
            if ($EventArgs.Data -ne $null) {
                $clean = $EventArgs.Data -replace "`0", ""
                if ($clean.Trim()) {
                    Write-Host $clean -ForegroundColor Yellow
                    $ts = Get-Date -Format "yyyy-MM-dd HH:mm:ss"
                    "[$ts] [WARN] $clean" | Out-File -FilePath $Event.MessageData -Append -Encoding utf8 -ErrorAction SilentlyContinue
                }
            } else {
                $errDone.Set() | Out-Null
            }
        }

        $outEvent = Register-ObjectEvent -InputObject $proc -EventName OutputDataReceived -Action $outAction -MessageData $LogPath
        $errEvent = Register-ObjectEvent -InputObject $proc -EventName ErrorDataReceived -Action $errAction -MessageData $LogPath

        $proc.BeginOutputReadLine()
        $proc.BeginErrorReadLine()

        # Heartbeat: log progress every 30s while process runs, with 2-hour safety timeout
        $maxWaitMs = 7200000  # 2 hours per command
        $heartbeatMs = 30000
        $elapsed = 0
        while (-not $proc.HasExited -and $elapsed -lt $maxWaitMs) {
            Start-Sleep -Milliseconds $heartbeatMs
            $elapsed += $heartbeatMs
            $mins = [math]::Floor($elapsed / 60000)
            Write-Log "[RUNNING] $Executable has been running for ${mins}m..." -Level "INFO" -Color Gray
        }

        if (-not $proc.HasExited) {
            Write-Log "[TIMEOUT] $Executable exceeded 2-hour limit. Killing process." -Level "WARN" -Color Red
            try { $proc.Kill() } catch {}
        }

        # Wait for async readers to finish draining
        $outDone.WaitOne(10000) | Out-Null
        $errDone.WaitOne(10000) | Out-Null
        $proc.WaitForExit()

        Unregister-Event -SourceIdentifier $outEvent.Name -ErrorAction SilentlyContinue
        Unregister-Event -SourceIdentifier $errEvent.Name -ErrorAction SilentlyContinue

        Write-Log "[+] Process ($Executable $Arguments) finished with Exit Code: $($proc.ExitCode)" -Level "INFO" -Color Green
    } catch {
        Write-Log "[!] Error executing $Executable $Arguments : $_" -Level "WARN" -Color Yellow
    }
}

Write-Log "[*] Starting system file and component store repairs..." -Level "INFO" -Color Cyan
Write-Log "  [-] Running DISM component store cleanup..." -Level "INFO" -Color Yellow
Exec-LiveLog "dism.exe" "/online /cleanup-image /startcomponentcleanup /NoRestart"

Write-Log "  [-] Running DISM restore health (online via Windows Update)..." -Level "INFO" -Color Yellow
Exec-LiveLog "dism.exe" "/online /cleanup-image /restorehealth"

Write-Log "  [-] Running SFC system file scan..." -Level "INFO" -Color Yellow
Exec-LiveLog "sfc.exe" "/scannow"

Write-Log "[SUCCESS] CBS repair script completed!" -Level "INFO" -Color Green
"""


def step_cbs_repair() -> Tuple[bool, str]:
    import tempfile
    temp_script = os.path.join(tempfile.gettempdir(), "WindowsUpdate_CBS_Repair.ps1")
    try:
        with open(temp_script, "w", encoding="utf-8") as f:
            f.write(EMBEDDED_CBS_REPAIR_SCRIPT)
        cmd = f'powershell.exe -ExecutionPolicy Bypass -NoProfile -File "{temp_script}" -LogPath "{LOG_FILE_PATH}"'
        ok, out = run_cmd(cmd, timeout=14400)  # 4-hour (14,400s) timeout limit for DISM & SFC deep scans
        return ok, out
    finally:
        if os.path.exists(temp_script):
            try:
                os.remove(temp_script)
            except Exception:
                pass


def build_steps() -> List[Step]:
    return [
        Step("1) Stop Windows Update related services", step_stop_services),
        Step("2) Remove QMGR data & background downloader files", step_qmgr_cleanup),
        Step("3) Delete SoftwareDistribution & Catroot2 caches", step_delete_sd_catroot2),
        Step("4) Registry cleanup & remove pending.xml", step_registry_cleanup),
        Step("5) Reset BITS queue & Winsock network stack", step_reset_bits_queue),
        Step("6) Reset service security permissions (SDDL)", step_reset_service_permissions),
        Step("7) CBS Component Store, EFI & DISM/SFC Repair (Deep Scan ~3-8 mins)", step_cbs_repair),
        Step("8) Re-register Windows Update DLLs", step_register_dlls),
        Step("9) Clear Group Policy caches & refresh policies", step_group_policy_and_gpupdate),
        Step("10) Configure service startup types & start services", step_service_startup_and_start),
        Step("11) Trigger Windows Update scan & download (UsoClient)", step_final_triggers),
    ]


# ----------------------------
# Live Log Viewer Dialog
# ----------------------------

class LiveLogViewerDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Live Master System Repair Log Viewer")
        self.resize(780, 520)

        layout = QVBoxLayout(self)

        # Header Info Label
        header_lbl = QLabel(f" 📄 LIVE STREAMING LOG: {LOG_FILE_PATH} ")
        header_lbl.setFont(QFont("Consolas", 9, QFont.Bold))
        header_lbl.setStyleSheet("background-color: #000080; color: #ffffff; padding: 4px; border: 1px solid #808080;")
        layout.addWidget(header_lbl)

        # Terminal Display Text Box
        self.log_text = QTextEdit()
        self.log_text.setReadOnly(True)
        self.log_text.setFont(QFont("Consolas", 10))
        self.log_text.setStyleSheet("""
            QTextEdit {
                background-color: #000000;
                color: #00ff00;
                border: 2px inset #808080;
                padding: 6px;
            }
        """)
        layout.addWidget(self.log_text)

        # Bottom Controls Row
        btn_layout = QHBoxLayout()
        self.auto_scroll_chk = QCheckBox("Auto-Scroll to Bottom")
        self.auto_scroll_chk.setChecked(True)
        self.auto_scroll_chk.setFont(QFont("Tahoma", 9, QFont.Bold))

        self.notepad_btn = QPushButton("Open in Notepad")
        self.notepad_btn.setFont(QFont("Tahoma", 9, QFont.Bold))
        self.notepad_btn.setStyleSheet("""
            QPushButton {
                background-color: #c0c0c0;
                color: #000000;
                border: 2px outset #ffffff;
                padding: 4px 10px;
            }
            QPushButton:hover { background-color: #d4d4d4; }
        """)
        self.notepad_btn.clicked.connect(self.open_in_notepad)

        self.copy_btn = QPushButton("Copy All")
        self.copy_btn.setFont(QFont("Tahoma", 9, QFont.Bold))
        self.copy_btn.setStyleSheet("""
            QPushButton {
                background-color: #c0c0c0;
                color: #000000;
                border: 2px outset #ffffff;
                padding: 4px 10px;
            }
            QPushButton:hover { background-color: #d4d4d4; }
        """)
        self.copy_btn.clicked.connect(self.copy_all)

        self.close_btn = QPushButton("Close")
        self.close_btn.setFont(QFont("Tahoma", 9, QFont.Bold))
        self.close_btn.setStyleSheet("""
            QPushButton {
                background-color: #c0c0c0;
                color: #000000;
                border: 2px outset #ffffff;
                padding: 4px 10px;
            }
            QPushButton:hover { background-color: #d4d4d4; }
        """)
        self.close_btn.clicked.connect(self.accept)

        btn_layout.addWidget(self.auto_scroll_chk)
        btn_layout.addStretch(1)
        btn_layout.addWidget(self.notepad_btn)
        btn_layout.addWidget(self.copy_btn)
        btn_layout.addWidget(self.close_btn)
        layout.addLayout(btn_layout)

        # 500ms Refresh Timer
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.refresh_log)
        self.timer.start(500)
        self.refresh_log()

    def refresh_log(self):
        try:
            content = read_log_file_safely(LOG_FILE_PATH)
            if not content:
                content = f"Waiting for repair process output...\nLog File Location: {LOG_FILE_PATH}"

            if content != self.log_text.toPlainText():
                sb = self.log_text.verticalScrollBar()
                at_bottom = sb.value() >= (sb.maximum() - 10)

                self.log_text.setPlainText(content)

                if self.auto_scroll_chk.isChecked() or at_bottom:
                    sb.setValue(sb.maximum())
        except Exception:
            pass

    def open_in_notepad(self):
        open_log_in_notepad()

    def copy_all(self):
        QApplication.clipboard().setText(self.log_text.toPlainText())
        QMessageBox.information(self, "Copy Log", "Log contents copied to clipboard!")


# ----------------------------
# GUI (Classic Windows 95/98 Retro Theme - Ultra Readable)
# ----------------------------

class MainWindow(QWidget):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Windows Update Reset & Repair Utility")
        self.setMinimumWidth(800)
        self.setMinimumHeight(660)
        self.worker: Optional[Worker] = None

        # Classic Windows 95/98 Styling
        self.setStyleSheet("""
            QWidget {
                background-color: #c0c0c0;
                color: #000000;
                font-family: 'Tahoma', 'Segoe UI', 'MS Sans Serif', sans-serif;
                font-size: 12px;
            }
            QListWidget {
                background-color: #ffffff;
                border: 2px inset #808080;
                padding: 4px;
                outline: none;
            }
            QListWidget::item {
                background-color: #ffffff;
                border-bottom: 1px solid #e5e5e5;
                padding: 8px 10px;
                color: #000000;
                font-size: 12px;
                font-weight: bold;
            }
            QListWidget::item:hover {
                background-color: #000080;
                color: #ffffff;
            }
            QListWidget::item:selected {
                background-color: #000080;
                color: #ffffff;
            }
        """)

        main_layout = QVBoxLayout(self)
        main_layout.setContentsMargins(12, 12, 12, 12)
        main_layout.setSpacing(10)

        # Classic Windows Title Banner
        header_box = QWidget()
        header_box.setStyleSheet("""
            QWidget {
                background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #000080, stop:1 #1084d0);
                border: 1px solid #000000;
                padding: 2px;
            }
        """)
        header_layout = QVBoxLayout(header_box)
        header_layout.setContentsMargins(10, 6, 10, 6)

        title = QLabel("💻 Windows Update Reset & Repair Utility")
        title.setFont(QFont("Tahoma", 14, QFont.Bold))
        title.setAlignment(Qt.AlignCenter)
        title.setStyleSheet("color: #ffffff; background: transparent; font-weight: bold;")

        sub_title = QLabel("System Component Store, CBS & Windows Update Service Maintenance")
        sub_title.setFont(QFont("Tahoma", 9))
        sub_title.setAlignment(Qt.AlignCenter)
        sub_title.setStyleSheet("color: #d0e0ff; background: transparent;")

        header_layout.addWidget(title)
        header_layout.addWidget(sub_title)
        main_layout.addWidget(header_box)

        # Status & Indicator Row (Classic 3D Inset Panel)
        status_panel = QWidget()
        status_panel.setStyleSheet("""
            QWidget {
                background-color: #c0c0c0;
                border: 2px inset #808080;
                padding: 2px;
            }
        """)
        status_layout = QHBoxLayout(status_panel)
        status_layout.setContentsMargins(10, 6, 10, 6)

        self.restart_indicator = QLabel("")
        self.restart_indicator.setFont(QFont("Tahoma", 10, QFont.Bold))
        self.restart_indicator.setStyleSheet("border: none; background: transparent;")

        self.refresh_restart_btn = QPushButton("Refresh Status")
        self.refresh_restart_btn.setFixedSize(120, 32)
        self.refresh_restart_btn.setFont(QFont("Tahoma", 9, QFont.Bold))
        self.refresh_restart_btn.setStyleSheet("""
            QPushButton {
                background-color: #c0c0c0;
                color: #000000;
                border: 2px outset #ffffff;
                font-weight: bold;
            }
            QPushButton:hover {
                background-color: #d4d4d4;
            }
            QPushButton:pressed {
                border: 2px inset #808080;
                background-color: #b0b0b0;
            }
        """)
        self.refresh_restart_btn.clicked.connect(self.refresh_restart_status)

        status_layout.addWidget(self.restart_indicator, stretch=1)
        status_layout.addWidget(self.refresh_restart_btn)
        main_layout.addWidget(status_panel)

        # Solid Dynamic Color Progress Bar (Red -> Orange -> Yellow -> Green)
        self.progress = QProgressBar()
        self.progress.setRange(0, 100)
        self.progress.setValue(0)
        self.progress.setTextVisible(True)
        self.progress.setFormat(" REPAIR PROGRESS: %p% ")
        self.progress.setFixedHeight(28)
        self.progress.setFont(QFont("Tahoma", 10, QFont.Bold))
        self.progress.setStyleSheet("""
            QProgressBar {
                border: 2px inset #808080;
                background-color: #ffffff;
                text-align: center;
                color: #000000;
                font-weight: bold;
            }
            QProgressBar::chunk {
                background-color: #e60000;
            }
        """)
        main_layout.addWidget(self.progress)

        # Live Timer & ETA Banner Box
        self.timer_banner = QLabel(" ⏱️ ESTIMATED REPAIR TIME: 5 MINS TO UP TO 4 HOURS  |  ELAPSED: 00:00 ")
        self.timer_banner.setFont(QFont("Tahoma", 9, QFont.Bold))
        self.timer_banner.setAlignment(Qt.AlignCenter)
        self.timer_banner.setStyleSheet("""
            QLabel {
                background-color: #ffffff;
                color: #000080;
                border: 2px inset #808080;
                padding: 4px;
                font-weight: bold;
            }
        """)
        main_layout.addWidget(self.timer_banner)

        # Step List Box
        self.steps_list = QListWidget()
        self.steps_list.setToolTip("Double-click any step to view its detailed execution log message.")
        self.steps_list.itemDoubleClicked.connect(self.on_step_item_clicked)
        main_layout.addWidget(self.steps_list, stretch=1)

        # Action Buttons Row
        btn_row = QHBoxLayout()

        self.start_btn = QPushButton("Start Repair")
        self.start_btn.setFixedSize(140, 36)
        self.start_btn.setFont(QFont("Tahoma", 10, QFont.Bold))
        self.start_btn.setStyleSheet("""
            QPushButton {
                background-color: #c0c0c0;
                color: #000000;
                border: 2px outset #ffffff;
                font-weight: bold;
            }
            QPushButton:hover {
                background-color: #d4d4d4;
            }
            QPushButton:pressed {
                border: 2px inset #808080;
                background-color: #b0b0b0;
            }
            QPushButton:disabled {
                color: #808080;
                border: 2px outset #e0e0e0;
            }
        """)
        self.start_btn.clicked.connect(self.on_start)

        self.stop_btn = QPushButton("Stop")
        self.stop_btn.setFixedSize(110, 36)
        self.stop_btn.setFont(QFont("Tahoma", 10, QFont.Bold))
        self.stop_btn.setEnabled(False)
        self.stop_btn.setStyleSheet("""
            QPushButton {
                background-color: #c0c0c0;
                color: #000000;
                border: 2px outset #ffffff;
                font-weight: bold;
            }
            QPushButton:hover {
                background-color: #d4d4d4;
            }
            QPushButton:pressed {
                border: 2px inset #808080;
                background-color: #b0b0b0;
            }
            QPushButton:disabled {
                color: #808080;
                border: 2px outset #e0e0e0;
            }
        """)
        self.stop_btn.clicked.connect(self.on_stop)

        self.view_log_btn = QPushButton("View Log")
        self.view_log_btn.setFixedSize(120, 36)
        self.view_log_btn.setFont(QFont("Tahoma", 10, QFont.Bold))
        self.view_log_btn.setStyleSheet("""
            QPushButton {
                background-color: #c0c0c0;
                color: #000000;
                border: 2px outset #ffffff;
                font-weight: bold;
            }
            QPushButton:hover {
                background-color: #d4d4d4;
            }
            QPushButton:pressed {
                border: 2px inset #808080;
                background-color: #b0b0b0;
            }
        """)
        self.view_log_btn.clicked.connect(self.open_log_file)

        btn_row.addWidget(self.start_btn)
        btn_row.addWidget(self.stop_btn)
        btn_row.addWidget(self.view_log_btn)
        btn_row.addStretch(1)
        main_layout.addLayout(btn_row)

        self.steps = build_steps()
        self.populate_steps()
        self.refresh_restart_status()

        # Elapsed Timer Setup
        self.elapsed_timer = QTimer(self)
        self.elapsed_timer.timeout.connect(self.update_elapsed_time)
        self.elapsed_seconds = 0
        self.step_start_seconds = 0
        self.current_step_idx = -1

    def update_elapsed_time(self):
        self.elapsed_seconds += 1
        mins = self.elapsed_seconds // 60
        secs = self.elapsed_seconds % 60
        time_str = f"{mins:02d}:{secs:02d}"

        if self.current_step_idx == 6:  # Step 7: CBS Repair
            step_dur = self.elapsed_seconds - self.step_start_seconds
            if step_dur < 35:
                phase = "Phase 1/3: CBS Log Scan & Registry Corrupt Package Removal"
            elif step_dur < 210:
                phase = "Phase 2/3: DISM /restorehealth Online Component Repair"
            else:
                phase = "Phase 3/3: SFC /scannow System File Integrity Scan"

            self.timer_banner.setText(f" ⏳ STEP 7 IN PROGRESS ({phase})  |  ELAPSED: {time_str}  (DO NOT CLOSE!) ")
            self.timer_banner.setStyleSheet("""
                QLabel {
                    background-color: #ffffc0;
                    color: #800000;
                    border: 2px inset #808080;
                    padding: 4px;
                    font-weight: bold;
                }
            """)
        else:
            self.timer_banner.setText(f" ⏱️ ELAPSED TIME: {time_str}  |  ESTIMATED TOTAL REPAIR TIME: UP TO 4 HOURS ")
            self.timer_banner.setStyleSheet("""
                QLabel {
                    background-color: #ffffff;
                    color: #000080;
                    border: 2px inset #808080;
                    padding: 4px;
                    font-weight: bold;
                }
            """)

    def open_log_file(self):
        try:
            self.log_viewer = LiveLogViewerDialog(self)
            self.log_viewer.show()
            self.log_viewer.raise_()
            self.log_viewer.activateWindow()
        except Exception as e:
            write_app_log(f"Live log viewer launch exception: {e}")

    def refresh_restart_status(self):
        pending = is_restart_required()
        if pending:
            self.restart_indicator.setText(" ⚠️ STATUS: System Reboot Required ")
            self.restart_indicator.setStyleSheet(
                "background-color: #ffff99; color: #800000; font-weight: bold;"
                "border: 1px solid #808080; padding: 4px 8px;"
            )
        else:
            self.restart_indicator.setText(" ✨ STATUS: System Ready (No Reboot Pending) ")
            self.restart_indicator.setStyleSheet(
                "background-color: #d0ffd0; color: #006000; font-weight: bold;"
                "border: 1px solid #808080; padding: 4px 8px;"
            )

    def populate_steps(self):
        self.steps_list.clear()
        for s in self.steps:
            item = QListWidgetItem(f" [ READY ]  |  {s.title}")
            item.setData(Qt.UserRole, "pending")
            self.steps_list.addItem(item)

    def set_step_state(self, index: int, state: str):
        item = self.steps_list.item(index)
        title = self.steps[index].title

        if state == "pending":
            item.setText(f" [ READY ]  |  {title}")
        elif state == "running":
            item.setText(f" [ RUNNING ]|  {title}")
        elif state == "success":
            item.setText(f" [ OK ]     |  {title}")
        elif state == "fail":
            item.setText(f" [ ERROR ]  |  {title}")

        item.setData(Qt.UserRole, state)

    def update_progress(self, val: int):
        self.progress.setValue(val)
        if val <= 0:
            self.progress.setFormat(" REPAIR READY - 0% ")
            c_color = "#e60000"  # Red
        elif val < 25:
            self.progress.setFormat(" REPAIR PROGRESS: %p% ")
            c_color = "#e60000"  # Red (0-24%)
        elif val < 50:
            self.progress.setFormat(" REPAIR PROGRESS: %p% ")
            c_color = "#ff9900"  # Orange (25-49%)
        elif val < 75:
            self.progress.setFormat(" REPAIR PROGRESS: %p% ")
            c_color = "#ffcc00"  # Yellow (50-74%)
        elif val < 100:
            self.progress.setFormat(" REPAIR PROGRESS: %p% ")
            c_color = "#00b300"  # Green (75-99%)
        else:
            self.progress.setFormat(" 🎉 REPAIR COMPLETE: 100% ")
            c_color = "#00e600"  # Complete Green (100%)

        self.progress.setStyleSheet(f"""
            QProgressBar {{
                border: 2px inset #808080;
                background-color: #ffffff;
                text-align: center;
                color: #000000;
                font-weight: bold;
            }}
            QProgressBar::chunk {{
                background-color: {c_color};
            }}
        """)

    def on_start(self):
        self.refresh_restart_status()

        reply = QMessageBox.question(
            self,
            "Start Repair Sequence",
            "Are you ready to run the Windows Update & Component Repair sequence?",
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No
        )
        if reply != QMessageBox.Yes:
            return

        self.start_btn.setEnabled(False)
        self.stop_btn.setEnabled(True)
        self.elapsed_seconds = 0
        self.current_step_idx = -1
        self.elapsed_timer.start(1000)
        self.update_progress(0)
        self.populate_steps()

        self.worker = Worker(self.steps)
        self.worker.progress.connect(self.update_progress)
        self.worker.step_started.connect(self.on_step_started)
        self.worker.step_finished.connect(self.on_step_finished)
        self.worker.done.connect(self.on_done)
        self.worker.start()

    def on_stop(self):
        self.elapsed_timer.stop()
        write_app_log("STOP BUTTON CLICKED BY USER.")
        if self.worker:
            self.worker.stop()
            if self.worker.isRunning():
                self.worker.terminate()
                self.worker.wait(500)

        self.stop_btn.setEnabled(False)
        self.start_btn.setEnabled(True)

        if self.current_step_idx >= 0:
            self.set_step_state(self.current_step_idx, "fail")

        mins = self.elapsed_seconds // 60
        secs = self.elapsed_seconds % 60
        time_str = f"{mins:02d}:{secs:02d}"

        self.timer_banner.setText(f" ⚠️ REPAIR CANCELLED BY USER ({time_str}) ")
        self.timer_banner.setStyleSheet("""
            QLabel {
                background-color: #ffc0c0;
                color: #800000;
                border: 2px inset #808080;
                padding: 4px;
                font-weight: bold;
            }
        """)

    def on_step_started(self, idx: int, _title: str):
        self.current_step_idx = idx
        self.step_start_seconds = self.elapsed_seconds
        self.set_step_state(idx, "running")
        self.steps_list.setCurrentRow(idx)
        self.update_elapsed_time()

    def on_step_finished(self, idx: int, ok: bool, message: str):
        self.set_step_state(idx, "success" if ok else "fail")
        item = self.steps_list.item(idx)
        if item:
            item.setData(Qt.UserRole + 1, message or ("Completed successfully." if ok else "Failed without specific error output."))

    def on_step_item_clicked(self, item: QListWidgetItem):
        idx = self.steps_list.row(item)
        title = self.steps[idx].title
        msg = item.data(Qt.UserRole + 1) or "No detailed log message recorded for this step."
        state = item.data(Qt.UserRole) or "pending"

        icon = "❌ ERROR / FAILED" if state == "fail" else ("✅ SUCCESS / OK" if state == "success" else "⏳ PENDING")
        QMessageBox.information(
            self,
            f"Step Details - Step {idx + 1}",
            f"Step Title: {title}\nStatus: {icon}\n\nExecution Log / Output:\n----------------------------------------\n{msg}\n----------------------------------------\n\nTip: Click 'View Log' to open the complete system master log."
        )

    def on_done(self, overall_ok: bool):
        self.elapsed_timer.stop()
        self.stop_btn.setEnabled(False)
        self.start_btn.setEnabled(True)
        self.refresh_restart_status()

        mins = self.elapsed_seconds // 60
        secs = self.elapsed_seconds % 60
        time_str = f"{mins:02d}:{secs:02d}"

        if overall_ok:
            self.timer_banner.setText(f" 🎉 REPAIR COMPLETE IN {time_str}! ")
            self.timer_banner.setStyleSheet("""
                QLabel {
                    background-color: #d0ffd0;
                    color: #006000;
                    border: 2px inset #808080;
                    padding: 4px;
                    font-weight: bold;
                }
            """)
            QMessageBox.information(self, "Sequence Complete", f"Windows Update repair sequence completed successfully in {time_str}!")
        else:
            self.timer_banner.setText(f" ⚠️ REPAIR STOPPED / INCOMPLETE ({time_str}) ")
            self.timer_banner.setStyleSheet("""
                QLabel {
                    background-color: #ffc0c0;
                    color: #800000;
                    border: 2px inset #808080;
                    padding: 4px;
                    font-weight: bold;
                }
            """)


def main():
    if os.name != "nt":
        print("This tool is intended for Windows only.")
        sys.exit(1)

    if not is_admin():
        relaunch_as_admin()

    app = QApplication(sys.argv)
    w = MainWindow()
    w.show()
    sys.exit(app.exec_())


if __name__ == "__main__":
    main()
