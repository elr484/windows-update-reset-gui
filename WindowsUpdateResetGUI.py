"""
Windows Update Components Reset - PyQt5 GUI (v2.0)
Step-by-step Windows Update & CBS Component Store repair utility for Windows 10 & 11.

KEY FEATURES & SAFETY IMPROVEMENTS (v2.0):
- Checkable 11-step repair pipeline with Quick Reset (~1 min, skips DISM/SFC) & Full Deep Repair presets
- Optional pre-repair System Restore Point creation (Checkpoint-Computer)
- Safe registry cleanup scoped strictly to Windows Update & Update PolicyManager keys
  (never deletes unrelated OS PolicyManager or local gpedit.msc rules unless opted in)
- Tree-wide process termination (taskkill /F /T) on Stop so DISM/SFC never stay orphaned
- Measures and reports exact SoftwareDistribution & Catroot2 disk space freed (MB/GB)
- Live streaming sub-status line + Matrix-styled Live Log Viewer dialog
- Live "System Reboot Required" detector with one-click Restart PC button
- Frozen-aware UAC auto-elevation for both Python script and standalone PyInstaller .exe
"""

import ctypes
import os
import shutil
import subprocess
import sys
import tempfile
import time
from dataclasses import dataclass
from typing import Callable, List, Optional, Tuple

CREATE_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)


# ----------------------------
# Silent dependency bootstrap
# ----------------------------

def _pip_install_silent(packages: List[str]) -> bool:
    try:
        subprocess.run(
            [sys.executable, "-m", "pip", "--disable-pip-version-check", "install", "--upgrade", "pip", "-q"],
            capture_output=True,
            text=True,
            creationflags=CREATE_NO_WINDOW,
        )
        cmd = [sys.executable, "-m", "pip", "--disable-pip-version-check", "install", "-q"] + packages
        r = subprocess.run(cmd, capture_output=True, text=True, creationflags=CREATE_NO_WINDOW)
        return r.returncode == 0
    except Exception:
        return False


def ensure_deps():
    if getattr(sys, "frozen", False):
        return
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

from PyQt5.QtCore import Qt, QThread, QTimer, pyqtSignal  # noqa: E402
from PyQt5.QtGui import QFont  # noqa: E402
from PyQt5.QtWidgets import (  # noqa: E402
    QApplication,
    QCheckBox,
    QDialog,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QTextEdit,
    QVBoxLayout,
    QWidget,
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
        if getattr(sys, "frozen", False):
            # Running as compiled PyInstaller .exe
            params = " ".join(f'"{a}"' for a in sys.argv[1:])
            ctypes.windll.shell32.ShellExecuteW(None, "runas", sys.executable, params, None, 1)
        else:
            script = os.path.abspath(sys.argv[0])
            extra = " ".join(f'"{a}"' for a in sys.argv[1:])
            params = f'"{script}" {extra}'.strip()
            ctypes.windll.shell32.ShellExecuteW(None, "runas", sys.executable, params, None, 1)
        sys.exit(0)
    except Exception as e:
        print(f"Elevation failed: {e}")


# ----------------------------
# Command Helpers & Logging
# ----------------------------

LOG_FILE_PATH = os.path.join(os.environ.get("TEMP", r"C:\Windows\Temp"), "WindowsUpdateResetGUI.log")
LAST_LOG_LINE = "Ready to start Windows Update repair sequence."
TotalBytesFreed = 0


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
                f.write(" WINDOWS UPDATE RESET & REPAIR MASTER LOG (v2.0)\n")
                f.write(f" Date/Time: {timestamp}\n")
                f.write(f" Log File:  {LOG_FILE_PATH}\n")
                f.write("==========================================================\n\n")
        except Exception:
            pass


ensure_log_file_exists()


def write_app_log(msg: str):
    global LAST_LOG_LINE
    ensure_log_file_exists()
    clean = (msg or "").strip()
    if clean:
        first_line = clean.splitlines()[-1].strip()
        if first_line:
            LAST_LOG_LINE = first_line[:140]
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
        CreateFileW.argtypes = [
            wintypes.LPCWSTR,
            wintypes.DWORD,
            wintypes.DWORD,
            ctypes.c_void_p,
            wintypes.DWORD,
            wintypes.DWORD,
            ctypes.c_void_p,
        ]
        CreateFileW.restype = wintypes.HANDLE

        handle = CreateFileW(
            path,
            GENERIC_READ,
            FILE_SHARE_READ | FILE_SHARE_WRITE | FILE_SHARE_DELETE,
            None,
            OPEN_EXISTING,
            FILE_ATTRIBUTE_NORMAL,
            None,
        )
        if handle in (-1, 0, 0xFFFFFFFF, 0xFFFFFFFFFFFFFFFF):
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

        return buf.raw[: bytes_read.value].decode("utf-8", errors="replace")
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


CURRENT_SUBPROCESS: Optional[subprocess.Popen] = None


def kill_current_subprocess():
    """Terminates the active command and its entire child process tree (including DISM/SFC)."""
    global CURRENT_SUBPROCESS
    proc = CURRENT_SUBPROCESS
    if proc is not None:
        try:
            write_app_log(f"TERMINATING PROCESS TREE (PID {proc.pid}) DUE TO USER STOP REQUEST...")
            subprocess.run(
                ["taskkill", "/F", "/T", "/PID", str(proc.pid)],
                capture_output=True,
                text=True,
                timeout=8,
                creationflags=CREATE_NO_WINDOW,
            )
            if proc.poll() is None:
                proc.kill()
        except Exception as e:
            write_app_log(f"Error killing process tree: {e}")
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
            text=True,
            creationflags=CREATE_NO_WINDOW,
        )
        CURRENT_SUBPROCESS = proc
        stdout, _ = proc.communicate(timeout=timeout)
        CURRENT_SUBPROCESS = None
        ok = proc.returncode == 0
        out = (stdout or "").strip()
        if out:
            write_app_log(f"OUTPUT [{proc.returncode}]: {out}")
        else:
            write_app_log(f"RESULT [{proc.returncode}]: Command completed.")
        return ok, out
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


def get_dir_size_bytes(path: str) -> int:
    if not os.path.exists(path):
        return 0
    total = 0
    try:
        for root, _dirs, files in os.walk(path):
            for f in files:
                try:
                    fp = os.path.join(root, f)
                    if not os.path.islink(fp):
                        total += os.path.getsize(fp)
                except Exception:
                    pass
    except Exception:
        pass
    return total


def format_bytes(num_bytes: int) -> str:
    if num_bytes >= 1024 ** 3:
        return f"{num_bytes / (1024 ** 3):.2f} GB"
    if num_bytes >= 1024 ** 2:
        return f"{num_bytes / (1024 ** 2):.1f} MB"
    if num_bytes >= 1024:
        return f"{num_bytes / 1024:.1f} KB"
    return f"{num_bytes} B"


def rm_tree_retry(path: str, retries: int = 3, delay: float = 1.0) -> Tuple[bool, str]:
    if not os.path.exists(path):
        return True, ""

    last_err = ""
    for _ in range(retries):
        try:
            shutil.rmtree(path, ignore_errors=False)
            if not os.path.exists(path):
                return True, ""
        except Exception as e:
            last_err = str(e)
            time.sleep(delay)
            ok, out = run_cmd(f'cmd /c RD /S /Q "{path}"')
            if ok and not os.path.exists(path):
                return True, ""
            last_err = out or last_err

    return (not os.path.exists(path)), f"Failed to delete {path}: {last_err}"


def rm_glob_items(pattern: str) -> Tuple[bool, str]:
    run_cmd(f'cmd /c DEL /F /Q "{pattern}" 2>nul')
    run_cmd(f'cmd /c RD /S /Q "{pattern}" 2>nul')
    return True, ""


# ----------------------------
# Restart Required Detection
# ----------------------------

def is_restart_required() -> bool:
    """Detect common Windows pending reboot signals in the registry."""
    try:
        import winreg

        def key_exists(root, path) -> bool:
            try:
                k = winreg.OpenKey(root, path, 0, winreg.KEY_READ)
                winreg.CloseKey(k)
                return True
            except OSError:
                return False

        def value_exists(root, path, value_name) -> bool:
            try:
                k = winreg.OpenKey(root, path, 0, winreg.KEY_READ)
                winreg.QueryValueEx(k, value_name)
                winreg.CloseKey(k)
                return True
            except OSError:
                return False

        if key_exists(winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Microsoft\Windows\CurrentVersion\WindowsUpdate\Auto Update\RebootRequired"):
            return True
        if key_exists(winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Microsoft\Windows\CurrentVersion\Component Based Servicing\RebootPending"):
            return True
        if value_exists(winreg.HKEY_LOCAL_MACHINE, r"SYSTEM\CurrentControlSet\Control\Session Manager", "PendingFileRenameOperations"):
            return True
        if value_exists(winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Microsoft\WindowsUpdate\UX\Settings", "RestartRequired"):
            return True
        return False
    except Exception:
        return False


# ----------------------------
# Runtime Options
# ----------------------------

APP_OPTIONS = {
    "create_restore_point": True,
    "reset_local_gpo": False,
}


def create_system_restore_point() -> Tuple[bool, str]:
    write_app_log("Creating pre-repair System Restore Point...")
    cmd = (
        'powershell.exe -NoProfile -ExecutionPolicy Bypass -Command '
        '"Enable-ComputerRestore -Drive \'C:\\\' -ErrorAction SilentlyContinue; '
        'Checkpoint-Computer -Description \'Before Windows Update Reset GUI\' '
        '-RestorePointType \'MODIFY_SETTINGS\' -ErrorAction Stop"'
    )
    ok, out = run_cmd(cmd, timeout=120)
    if ok:
        return True, "Created System Restore Point ('Before Windows Update Reset GUI')."
    return False, f"Restore point skipped or throttled by Windows 24h limit: {out}"


# ----------------------------
# Step Definitions
# ----------------------------

@dataclass
class Step:
    title: str
    action: Callable[[], Tuple[bool, str]]
    default_checked: bool = True


class Worker(QThread):
    progress = pyqtSignal(int)                  # 0..100
    step_started = pyqtSignal(int, str)         # index, title
    step_finished = pyqtSignal(int, bool, str)  # index, success, message
    step_skipped = pyqtSignal(int, str)         # index, reason
    done = pyqtSignal(bool, str)                # overall_ok, summary

    def __init__(self, steps: List[Step], selected_indices: List[int], parent=None):
        super().__init__(parent)
        self.steps = steps
        self.selected_indices = set(selected_indices)
        self._should_stop = False

    def stop(self):
        self._should_stop = True
        kill_current_subprocess()

    def run(self):
        global TotalBytesFreed
        TotalBytesFreed = 0
        total_selected = max(1, len(self.selected_indices))
        completed_selected = 0
        overall_ok = True

        write_app_log("==========================================================")
        write_app_log(" WINDOWS UPDATE RESET GUI (v2.0) - REPAIR SESSION STARTED")
        write_app_log("==========================================================")

        if APP_OPTIONS.get("create_restore_point"):
            rp_ok, rp_msg = create_system_restore_point()
            write_app_log(rp_msg)

        try:
            for idx, step in enumerate(self.steps):
                if self._should_stop:
                    write_app_log("=== REPAIR SEQUENCE CANCELLED BY USER ===")
                    overall_ok = False
                    break

                if idx not in self.selected_indices:
                    write_app_log(f"--- SKIPPING STEP [{idx+1}/{len(self.steps)}]: {step.title} (Unchecked) ---")
                    self.step_skipped.emit(idx, "Skipped by user selection.")
                    continue

                write_app_log(f"--- STARTING STEP [{idx+1}/{len(self.steps)}]: {step.title} ---")
                self.step_started.emit(idx, step.title)
                ok, msg = step.action()
                if not ok:
                    overall_ok = False
                    write_app_log(f"--- STEP [{idx+1}/{len(self.steps)}] FAILED: {msg} ---")
                else:
                    write_app_log(f"--- STEP [{idx+1}/{len(self.steps)}] COMPLETED: {msg} ---")
                self.step_finished.emit(idx, ok, msg)

                completed_selected += 1
                pct = int((completed_selected / total_selected) * 100)
                self.progress.emit(pct)
        finally:
            write_app_log("=== GUARANTEEING SERVICE STARTUP AT END OF REPAIR SESSION ===")
            step_service_startup_and_start()

        freed_note = f" (Freed {format_bytes(TotalBytesFreed)} of update cache)" if TotalBytesFreed > 0 else ""
        summary = f"Repair finished: {'SUCCESS' if overall_ok else 'INCOMPLETE/WARN'}{freed_note}"
        write_app_log(f"=== {summary} ===")
        self.done.emit(overall_ok, summary)


# ----------------------------
# Windows Update Reset Logic
# ----------------------------

def step_stop_services() -> Tuple[bool, str]:
    services = [
        "wuauserv",
        "BITS",
        "cryptsvc",
        "UsoSvc",
        "dosvc",
        "WaaSMedicSvc",
        "appidsvc",
        "TrustedInstaller",
        "msiserver",
    ]
    stopped = []
    for svc in services:
        run_cmd(f'sc stop "{svc}"', timeout=25)
        ok, _ = run_cmd(f'net stop "{svc}" /y', timeout=30)
        if ok:
            stopped.append(svc)
    time.sleep(2)
    return True, f"Signaled 9 Windows Update services to stop (actively stopped: {', '.join(stopped) if stopped else 'already idle'})."


def step_qmgr_cleanup() -> Tuple[bool, str]:
    alluser = os.environ.get("ALLUSERSPROFILE", r"C:\ProgramData")
    paths = [
        env_path(alluser, "Application Data", "Microsoft", "Network", "Downloader"),
        env_path(alluser, "Microsoft", "Network", "Downloader"),
    ]
    removed = 0
    for qmgr in paths:
        if os.path.exists(qmgr):
            try:
                for fn in os.listdir(qmgr):
                    if fn.lower().startswith("qmgr"):
                        fp = os.path.join(qmgr, fn)
                        try:
                            os.remove(fp)
                            removed += 1
                        except Exception:
                            pass
            except Exception:
                pass
            run_cmd(f'cmd /c DEL /F /Q "{qmgr}\\qmgr*.dat" 2>nul')
            run_cmd(f'cmd /c DEL /F /Q "{qmgr}\\qmgr*.db" 2>nul')
    return True, f"Cleared BITS QMGR downloader queue files (removed {removed} direct queue file(s))."


def step_delete_sd_catroot2() -> Tuple[bool, str]:
    global TotalBytesFreed
    windir = os.environ.get("WINDIR", r"C:\Windows")
    sd = env_path(windir, "SoftwareDistribution")
    cat = env_path(windir, "System32", "Catroot2")

    bytes_before = get_dir_size_bytes(sd) + get_dir_size_bytes(cat)

    for svc in ["wuauserv", "BITS", "cryptsvc", "UsoSvc", "dosvc"]:
        run_cmd(f'net stop "{svc}" /y', timeout=25)

    rm_tree_retry(sd, retries=3, delay=1.0)
    if os.path.exists(sd):
        timestamp = time.strftime("%Y%m%d%H%M%S")
        sd_bak = f"{sd}.old.{timestamp}"
        run_cmd(f'cmd /c RENAME "{sd}" "SoftwareDistribution.old.{timestamp}"')
        if os.path.exists(sd_bak):
            run_cmd(f'cmd /c RD /S /Q "{sd_bak}"')

    rm_tree_retry(cat, retries=3, delay=1.0)
    if os.path.exists(cat):
        timestamp = time.strftime("%Y%m%d%H%M%S")
        cat_bak = f"{cat}.old.{timestamp}"
        run_cmd(f'cmd /c RENAME "{cat}" "catroot2.old.{timestamp}"')
        if os.path.exists(cat_bak):
            run_cmd(f'cmd /c RD /S /Q "{cat_bak}"')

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

    bytes_after = get_dir_size_bytes(sd) + get_dir_size_bytes(cat)
    freed = max(0, bytes_before - bytes_after)
    TotalBytesFreed += freed
    return True, f"Purged SoftwareDistribution & Catroot2 caches (Freed {format_bytes(freed)})."


def step_registry_cleanup() -> Tuple[bool, str]:
    """Safely resets Windows Update client IDs and update-specific policy overrides without touching unrelated OS policies."""
    values = ["AccountDomainSid", "PingID", "SusClientId", "SusClientIDValidation"]
    deleted_vals = 0
    for v in values:
        ok, _ = run_cmd(
            r'reg delete "HKLM\SOFTWARE\Microsoft\Windows\CurrentVersion\WindowsUpdate" '
            f'/v "{v}" /f'
        )
        if ok:
            deleted_vals += 1

    # Scoped strictly to Windows Update policy keys (never delete root PolicyManager\current or AdmxInstalled!)
    update_policy_keys = [
        r"HKLM\SOFTWARE\Policies\Microsoft\Windows\WindowsUpdate",
        r"HKLM\SOFTWARE\Microsoft\Windows\CurrentVersion\Policies\WindowsUpdate",
        r"HKLM\SOFTWARE\Microsoft\PolicyManager\current\device\Update",
    ]
    deleted_keys = 0
    for k in update_policy_keys:
        ok, _ = run_cmd(f'reg delete "{k}" /f')
        if ok:
            deleted_keys += 1

    step_enable_restart_notifications()

    pending = env_path(os.environ.get("WINDIR", r"C:\Windows"), "winsxs", "pending.xml")
    pending_note = "no stuck pending.xml present"
    if os.path.exists(pending):
        bak = os.path.join(tempfile.gettempdir(), f"pending.xml.bak.{int(time.time())}")
        try:
            shutil.copy2(pending, bak)
        except Exception:
            pass
        run_cmd(f'takeown /f "{pending}" >nul 2>&1')
        run_cmd(f'icacls "{pending}" /grant Administrators:F >nul 2>&1')
        try:
            os.remove(pending)
            pending_note = f"removed stuck pending.xml (backed up to {bak})"
        except Exception as e:
            pending_note = f"could not remove pending.xml: {e}"

    return True, f"Reset {deleted_vals} WU client ID value(s), cleared {deleted_keys} WU policy key(s), {pending_note}."


def step_reset_bits_queue() -> Tuple[bool, str]:
    ok1, out1 = run_cmd("bitsadmin.exe /reset /allusers", timeout=30)
    ok2, out2 = run_cmd("netsh winsock reset", timeout=30)
    ok3, _ = run_cmd("netsh winhttp reset proxy", timeout=20)
    return (ok1 or ok2), f"BITS reset: {out1 or 'OK'} | Winsock & WinHTTP proxy reset: {out2 or 'OK'}"


def step_reset_service_permissions() -> Tuple[bool, str]:
    sddl = "D:(A;;CCLCSWRPWPDTLOCRRC;;;SY)(A;;CCDCLCSWRPWPDTLOCRSDRCWDWO;;;BA)(A;;CCLCSWLOCRRC;;;AU)(A;;CCLCSWRPWPDTLOCRRC;;;PU)"
    ok1, _ = run_cmd(f'sc.exe sdset bits "{sddl}"')
    ok2, _ = run_cmd(f'sc.exe sdset wuauserv "{sddl}"')
    return (ok1 and ok2), f"Restored default SDDL security descriptors for BITS ({'OK' if ok1 else 'WARN'}) and wuauserv ({'OK' if ok2 else 'WARN'})."


def step_register_dlls() -> Tuple[bool, str]:
    windir = os.environ.get("WINDIR", r"C:\Windows")
    system32 = env_path(windir, "System32")

    dlls = [
        "atl.dll", "urlmon.dll", "mshtml.dll", "shdocvw.dll", "browseui.dll", "jscript.dll",
        "vbscript.dll", "scrrun.dll", "msxml.dll", "msxml3.dll", "msxml6.dll", "actxprxy.dll",
        "softpub.dll", "wintrust.dll", "dssenh.dll", "rsaenh.dll", "gpkcsp.dll", "sccbase.dll",
        "slbcsp.dll", "cryptdlg.dll", "oleaut32.dll", "ole32.dll", "shell32.dll", "initpki.dll",
        "wuapi.dll", "wuaueng.dll", "wuaueng1.dll", "wucltui.dll", "wups.dll", "wups2.dll",
        "wuweb.dll", "qmgr.dll", "qmgrprxy.dll", "wucltux.dll", "muweb.dll", "wuwebv.dll",
    ]
    existing = [d for d in dlls if os.path.exists(os.path.join(system32, d))]
    for d in existing:
        run_cmd(f'regsvr32.exe /s "{d}"', cwd=system32, timeout=20)
    return True, f"Re-registered {len(existing)} present Windows Update & Cryptography DLLs in System32."


def step_service_startup_and_start() -> Tuple[bool, str]:
    config = {
        "wuauserv": "auto",
        "bits": "auto",
        "cryptSvc": "auto",
        "UsoSvc": "auto",
        "dosvc": "auto",
        "msiserver": "demand",
        "trustedinstaller": "demand",
    }
    started = []
    for svc, start_type in config.items():
        run_cmd(f'sc config "{svc}" start= {start_type}', timeout=15)
        ok, _ = run_cmd(f'sc start "{svc}"', timeout=20)
        if not ok:
            ok, _ = run_cmd(f'net start "{svc}"', timeout=25)
        if ok:
            started.append(svc)
    return True, f"Configured startup types and started services ({', '.join(started) if started else 'services ready'})."


def step_group_policy_and_gpupdate() -> Tuple[bool, str]:
    windir = os.environ.get("WINDIR", r"C:\Windows")
    gpo_note = "preserved local gpedit.msc folders (safe default)"
    if APP_OPTIONS.get("reset_local_gpo"):
        run_cmd(fr'cmd /c RD /S /Q "{windir}\System32\GroupPolicyUsers" 2>nul')
        run_cmd(fr'cmd /c RD /S /Q "{windir}\System32\GroupPolicy" 2>nul')
        run_cmd(r'cmd /c RD /S /Q "C:\ProgramData\Microsoft\Group Policy\History" 2>nul')
        gpo_note = "purged local GroupPolicy folders (user opted in)"
    ok, out = run_cmd(r"gpupdate /force /wait:0", timeout=60)
    return True, f"Refreshed Group Policy ({gpo_note}). {out[:160]}"


def step_enable_restart_notifications() -> Tuple[bool, str]:
    key = r"HKLM\SOFTWARE\Microsoft\WindowsUpdate\UX\Settings"
    value = "RestartNotificationsAllowed2"
    run_cmd(f'reg add "{key}" /f')
    ok, _ = run_cmd(f'reg add "{key}" /v "{value}" /t REG_DWORD /d 1 /f')
    return ok, "Enabled Windows Update restart notification setting."


def step_final_triggers() -> Tuple[bool, str]:
    for svc in ["BITS", "wuauserv", "cryptsvc", "UsoSvc"]:
        run_cmd(f'sc start "{svc}"', timeout=15)

    time.sleep(2)

    uso_cmds = [
        r"UsoClient.exe RefreshSettings",
        r"UsoClient.exe StartInteractiveScan",
        r"UsoClient.exe StartScan",
        r"UsoClient.exe StartDownload",
    ]
    for c in uso_cmds:
        run_cmd(c, timeout=20)

    return True, "Triggered UsoClient RefreshSettings, StartInteractiveScan, StartScan, and StartDownload."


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
                if ($hasError -and ($line -match $packageRegex)) {
                    $detectedPackages += $Matches[0]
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
                if ($hasError -and ($line -match $packageRegex)) {
                    $detectedPackages += $Matches[0]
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

        $maxWaitMs = 7200000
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
    temp_script = os.path.join(tempfile.gettempdir(), "WindowsUpdate_CBS_Repair.ps1")
    try:
        with open(temp_script, "w", encoding="utf-8") as f:
            f.write(EMBEDDED_CBS_REPAIR_SCRIPT)
        cmd = f'powershell.exe -ExecutionPolicy Bypass -NoProfile -File "{temp_script}" -LogPath "{LOG_FILE_PATH}"'
        ok, out = run_cmd(cmd, timeout=14400)
        return ok, out or "Completed CBS Component Store, EFI, DISM & SFC repair."
    finally:
        if os.path.exists(temp_script):
            try:
                os.remove(temp_script)
            except Exception:
                pass


def build_steps() -> List[Step]:
    return [
        Step("1) Stop Windows Update related services", step_stop_services, True),
        Step("2) Remove QMGR data & background downloader files", step_qmgr_cleanup, True),
        Step("3) Delete SoftwareDistribution & Catroot2 caches", step_delete_sd_catroot2, True),
        Step("4) Safe Registry cleanup & remove stuck pending.xml", step_registry_cleanup, True),
        Step("5) Reset BITS queue, Winsock & WinHTTP proxy", step_reset_bits_queue, True),
        Step("6) Reset service security permissions (SDDL)", step_reset_service_permissions, True),
        Step("7) CBS Component Store, EFI & DISM/SFC Repair (Deep Scan ~5-15 mins)", step_cbs_repair, True),
        Step("8) Re-register Windows Update & Crypto DLLs", step_register_dlls, True),
        Step("9) Refresh Group Policies (gpupdate /force)", step_group_policy_and_gpupdate, True),
        Step("10) Configure service startup types & start services", step_service_startup_and_start, True),
        Step("11) Trigger Windows Update scan & download (UsoClient)", step_final_triggers, True),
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

        header_lbl = QLabel(f" 📄 LIVE STREAMING LOG: {LOG_FILE_PATH} ")
        header_lbl.setFont(QFont("Consolas", 9, QFont.Bold))
        header_lbl.setStyleSheet("background-color: #000080; color: #ffffff; padding: 4px; border: 1px solid #808080;")
        layout.addWidget(header_lbl)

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
# GUI (Classic Windows 95/98 Retro Theme - v2.0)
# ----------------------------

CLASSIC_BTN_STYLE = """
    QPushButton {
        background-color: #c0c0c0;
        color: #000000;
        border: 2px outset #ffffff;
        font-weight: bold;
        padding: 4px 10px;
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
"""


class MainWindow(QWidget):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Windows Update Reset & Repair Utility v2.0")
        self.setMinimumWidth(820)
        self.setMinimumHeight(720)
        self.worker: Optional[Worker] = None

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
                padding: 7px 10px;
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
        main_layout.setSpacing(8)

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

        title = QLabel("💻 Windows Update Reset & Repair Utility v2.0")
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

        # Status & Indicator Row
        status_panel = QWidget()
        status_panel.setStyleSheet("QWidget { background-color: #c0c0c0; border: 2px inset #808080; padding: 2px; }")
        status_layout = QHBoxLayout(status_panel)
        status_layout.setContentsMargins(10, 6, 10, 6)

        self.restart_indicator = QLabel("")
        self.restart_indicator.setFont(QFont("Tahoma", 10, QFont.Bold))

        self.refresh_restart_btn = QPushButton("Refresh Status")
        self.refresh_restart_btn.setFixedSize(120, 30)
        self.refresh_restart_btn.setFont(QFont("Tahoma", 9, QFont.Bold))
        self.refresh_restart_btn.setStyleSheet(CLASSIC_BTN_STYLE)
        self.refresh_restart_btn.clicked.connect(self.refresh_restart_status)

        self.reboot_now_btn = QPushButton("Restart PC")
        self.reboot_now_btn.setFixedSize(105, 30)
        self.reboot_now_btn.setFont(QFont("Tahoma", 9, QFont.Bold))
        self.reboot_now_btn.setStyleSheet(CLASSIC_BTN_STYLE)
        self.reboot_now_btn.clicked.connect(self.on_reboot_pc)

        status_layout.addWidget(self.restart_indicator, stretch=1)
        status_layout.addWidget(self.refresh_restart_btn)
        status_layout.addWidget(self.reboot_now_btn)
        main_layout.addWidget(status_panel)

        # Progress Bar
        self.progress = QProgressBar()
        self.progress.setRange(0, 100)
        self.progress.setValue(0)
        self.progress.setTextVisible(True)
        self.progress.setFormat(" REPAIR PROGRESS: %p% ")
        self.progress.setFixedHeight(26)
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

        # Live Timer & Sub-Status Box
        self.timer_banner = QLabel(" ⏱️ ESTIMATED REPAIR TIME: ~1 MIN (QUICK) OR 5-25 MINS (FULL)  |  ELAPSED: 00:00 ")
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

        self.live_sub_banner = QLabel(" 📟 LIVE ACTIVITY: Ready — choose Quick Reset or Full Deep Repair below. ")
        self.live_sub_banner.setFont(QFont("Consolas", 9))
        self.live_sub_banner.setStyleSheet("""
            QLabel {
                background-color: #000000;
                color: #00ff00;
                border: 2px inset #808080;
                padding: 4px 8px;
            }
        """)
        main_layout.addWidget(self.live_sub_banner)

        # Preset Mode & Safety Options Bar
        preset_row = QHBoxLayout()
        self.btn_preset_quick = QPushButton("⚡ Quick Reset (~1 min)")
        self.btn_preset_quick.setMinimumHeight(28)
        self.btn_preset_quick.setToolTip("Selects Steps 1–6 & 8–11 and skips Step 7 (Deep DISM/SFC scan) for a fast ~1 minute reset.")
        self.btn_preset_quick.setFont(QFont("Tahoma", 9, QFont.Bold))
        self.btn_preset_quick.setStyleSheet(CLASSIC_BTN_STYLE)
        self.btn_preset_quick.clicked.connect(self.select_quick_preset)

        self.btn_preset_full = QPushButton("🛠️ Full Deep Repair (All 11)")
        self.btn_preset_full.setMinimumHeight(28)
        self.btn_preset_full.setToolTip("Selects all 11 repair steps including Step 7 (CBS, EFI, DISM & SFC deep scan).")
        self.btn_preset_full.setFont(QFont("Tahoma", 9, QFont.Bold))
        self.btn_preset_full.setStyleSheet(CLASSIC_BTN_STYLE)
        self.btn_preset_full.clicked.connect(self.select_full_preset)

        self.chk_restore_point = QCheckBox("Create System Restore Point")
        self.chk_restore_point.setChecked(True)
        self.chk_restore_point.setFont(QFont("Tahoma", 9, QFont.Bold))

        self.chk_reset_gpo = QCheckBox("Wipe Local GPO Folders")
        self.chk_reset_gpo.setChecked(False)
        self.chk_reset_gpo.setToolTip("Only check this if local gpedit.msc policies are blocking Windows Update.")
        self.chk_reset_gpo.setFont(QFont("Tahoma", 9))

        preset_row.addWidget(self.btn_preset_quick)
        preset_row.addWidget(self.btn_preset_full)
        preset_row.addStretch(1)
        preset_row.addWidget(self.chk_restore_point)
        preset_row.addWidget(self.chk_reset_gpo)
        main_layout.addLayout(preset_row)

        # Step List Box (with checkboxes!)
        self.steps_list = QListWidget()
        self.steps_list.setToolTip("Check/uncheck steps to customize repair. Double-click any finished step to view its execution output.")
        self.steps_list.itemDoubleClicked.connect(self.on_step_item_clicked)
        main_layout.addWidget(self.steps_list, stretch=1)

        # Action Buttons Row
        btn_row = QHBoxLayout()

        self.start_btn = QPushButton("Start Repair")
        self.start_btn.setFixedSize(140, 36)
        self.start_btn.setFont(QFont("Tahoma", 10, QFont.Bold))
        self.start_btn.setStyleSheet(CLASSIC_BTN_STYLE)
        self.start_btn.clicked.connect(self.on_start)

        self.stop_btn = QPushButton("Stop")
        self.stop_btn.setFixedSize(110, 36)
        self.stop_btn.setFont(QFont("Tahoma", 10, QFont.Bold))
        self.stop_btn.setEnabled(False)
        self.stop_btn.setStyleSheet(CLASSIC_BTN_STYLE)
        self.stop_btn.clicked.connect(self.on_stop)

        self.view_log_btn = QPushButton("View Log")
        self.view_log_btn.setFixedSize(120, 36)
        self.view_log_btn.setFont(QFont("Tahoma", 10, QFont.Bold))
        self.view_log_btn.setStyleSheet(CLASSIC_BTN_STYLE)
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

    def select_quick_preset(self):
        for i in range(self.steps_list.count()):
            item = self.steps_list.item(i)
            # Step 7 is index 6 (CBS/DISM/SFC deep scan)
            item.setCheckState(Qt.Unchecked if i == 6 else Qt.Checked)
        self.live_sub_banner.setText(" 📟 PRESET: Quick Reset selected (~1 min — skips Step 7 Deep DISM/SFC scan). ")

    def select_full_preset(self):
        for i in range(self.steps_list.count()):
            self.steps_list.item(i).setCheckState(Qt.Checked)
        self.live_sub_banner.setText(" 📟 PRESET: Full Deep Repair selected (All 11 steps including DISM & SFC). ")

    def update_elapsed_time(self):
        self.elapsed_seconds += 1
        mins = self.elapsed_seconds // 60
        secs = self.elapsed_seconds % 60
        time_str = f"{mins:02d}:{secs:02d}"

        self.live_sub_banner.setText(f" 📟 LIVE: {LAST_LOG_LINE} ")

        if self.current_step_idx == 6:
            step_dur = self.elapsed_seconds - self.step_start_seconds
            if step_dur < 35:
                phase = "Phase 1/3: CBS Log Scan & EFI Partition Check"
            elif step_dur < 240:
                phase = "Phase 2/3: DISM /StartComponentCleanup & /RestoreHealth"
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
            self.timer_banner.setText(f" ⏱️ ELAPSED TIME: {time_str}  |  STEP {self.current_step_idx + 1}/{len(self.steps)} RUNNING ")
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

    def on_reboot_pc(self):
        reply = QMessageBox.question(
            self,
            "Restart Windows",
            "Save all open work before restarting.\n\nRestart your computer now to finish applying Windows Updates?",
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No,
        )
        if reply == QMessageBox.Yes:
            run_cmd("shutdown.exe /r /t 5 /c \"Restarting to complete Windows Update repair.\"")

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

    def populate_steps(self, preserve_checks: bool = False):
        prev_checks = []
        if preserve_checks and self.steps_list.count() == len(self.steps):
            prev_checks = [self.steps_list.item(i).checkState() for i in range(self.steps_list.count())]

        self.steps_list.clear()
        for idx, s in enumerate(self.steps):
            item = QListWidgetItem(f" [ READY ]  |  {s.title}")
            item.setFlags(item.flags() | Qt.ItemIsUserCheckable)
            chk = prev_checks[idx] if idx < len(prev_checks) else (Qt.Checked if s.default_checked else Qt.Unchecked)
            item.setCheckState(chk)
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
        elif state == "skipped":
            item.setText(f" [ SKIP ]   |  {title}")

        item.setData(Qt.UserRole, state)

    def update_progress(self, val: int):
        self.progress.setValue(val)
        if val <= 0:
            self.progress.setFormat(" REPAIR READY - 0% ")
            c_color = "#e60000"
        elif val < 25:
            self.progress.setFormat(" REPAIR PROGRESS: %p% ")
            c_color = "#e60000"
        elif val < 50:
            self.progress.setFormat(" REPAIR PROGRESS: %p% ")
            c_color = "#ff9900"
        elif val < 75:
            self.progress.setFormat(" REPAIR PROGRESS: %p% ")
            c_color = "#ffcc00"
        elif val < 100:
            self.progress.setFormat(" REPAIR PROGRESS: %p% ")
            c_color = "#00b300"
        else:
            self.progress.setFormat(" 🎉 REPAIR COMPLETE: 100% ")
            c_color = "#00e600"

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

        selected_indices = [
            i for i in range(self.steps_list.count())
            if self.steps_list.item(i).checkState() == Qt.Checked
        ]
        if not selected_indices:
            QMessageBox.warning(self, "No Steps Selected", "Please check at least one repair step to run.")
            return

        APP_OPTIONS["create_restore_point"] = self.chk_restore_point.isChecked()
        APP_OPTIONS["reset_local_gpo"] = self.chk_reset_gpo.isChecked()

        mode_desc = "Full Deep Repair" if 6 in selected_indices else "Quick Reset (Skipping DISM/SFC)"
        reply = QMessageBox.question(
            self,
            "Start Repair Sequence",
            f"Run {len(selected_indices)} selected step(s) [{mode_desc}]?",
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.Yes,
        )
        if reply != QMessageBox.Yes:
            return

        self.start_btn.setEnabled(False)
        self.stop_btn.setEnabled(True)
        self.btn_preset_quick.setEnabled(False)
        self.btn_preset_full.setEnabled(False)
        self.elapsed_seconds = 0
        self.current_step_idx = -1
        self.elapsed_timer.start(1000)
        self.update_progress(0)
        self.populate_steps(preserve_checks=True)

        self.worker = Worker(self.steps, selected_indices)
        self.worker.progress.connect(self.update_progress)
        self.worker.step_started.connect(self.on_step_started)
        self.worker.step_finished.connect(self.on_step_finished)
        self.worker.step_skipped.connect(self.on_step_skipped)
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
        self.btn_preset_quick.setEnabled(True)
        self.btn_preset_full.setEnabled(True)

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

    def on_step_skipped(self, idx: int, reason: str):
        self.set_step_state(idx, "skipped")
        item = self.steps_list.item(idx)
        if item:
            item.setData(Qt.UserRole + 1, reason)

    def on_step_item_clicked(self, item: QListWidgetItem):
        idx = self.steps_list.row(item)
        title = self.steps[idx].title
        msg = item.data(Qt.UserRole + 1) or "No detailed log message recorded for this step yet."
        state = item.data(Qt.UserRole) or "pending"

        icon = (
            "❌ ERROR / FAILED"
            if state == "fail"
            else ("✅ SUCCESS / OK" if state == "success" else ("⏭️ SKIPPED" if state == "skipped" else "⏳ PENDING"))
        )
        QMessageBox.information(
            self,
            f"Step Details - Step {idx + 1}",
            f"Step Title: {title}\nStatus: {icon}\n\nExecution Summary / Output:\n----------------------------------------\n{msg}\n----------------------------------------\n\nTip: Click 'View Log' to open the complete system master log.",
        )

    def on_done(self, overall_ok: bool, summary: str):
        self.elapsed_timer.stop()
        self.stop_btn.setEnabled(False)
        self.start_btn.setEnabled(True)
        self.btn_preset_quick.setEnabled(True)
        self.btn_preset_full.setEnabled(True)
        self.refresh_restart_status()

        mins = self.elapsed_seconds // 60
        secs = self.elapsed_seconds % 60
        time_str = f"{mins:02d}:{secs:02d}"
        self.live_sub_banner.setText(f" 📟 {summary} ")

        if overall_ok:
            self.timer_banner.setText(f" 🎉 REPAIR COMPLETE IN {time_str}!  |  {summary} ")
            self.timer_banner.setStyleSheet("""
                QLabel {
                    background-color: #d0ffd0;
                    color: #006000;
                    border: 2px inset #808080;
                    padding: 4px;
                    font-weight: bold;
                }
            """)
            QMessageBox.information(self, "Sequence Complete", f"Windows Update repair sequence completed in {time_str}!\n\n{summary}")
        else:
            self.timer_banner.setText(f" ⚠️ REPAIR FINISHED WITH WARNINGS ({time_str})  |  {summary} ")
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
