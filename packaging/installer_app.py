"""Independent Windows GUI & CLI Setup Wizard / Uninstaller for HerbaRAJ."""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
import winreg
import zipfile
from pathlib import Path
from typing import Optional


APP_NAME = "HerbaRAJ"
DISPLAY_NAME = "HerbaRAJ — Wellness Coaching AI"
APP_VERSION = "1.0.0"
UNINSTALL_REG_KEY = r"Software\Microsoft\Windows\CurrentVersion\Uninstall\HerbaRAJ"
EXE_NAME = "HerbaRAJ.exe"
UNINSTALLER_NAME = "UninstallHerbaRAJ.exe"


def _payload_zip_path() -> Path:
    if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
        return Path(sys._MEIPASS) / "HerbaRAJ_Payload.zip"
    return Path(__file__).resolve().parent / "build_stage" / "HerbaRAJ_Payload.zip"


def default_install_dir() -> Path:
    local = Path(os.environ.get("LOCALAPPDATA") or Path.home())
    return local / APP_NAME


def _create_shortcut(target: Path, link_path: Path, icon_path: Path, work_dir: Path, args: str = "") -> None:
    link_path.parent.mkdir(parents=True, exist_ok=True)
    try:
        import win32com.client  # type: ignore

        shell = win32com.client.Dispatch("WScript.Shell")
        sc = shell.CreateShortCut(str(link_path))
        sc.TargetPath = str(target)
        sc.Arguments = args
        sc.WorkingDirectory = str(work_dir)
        if icon_path.exists():
            sc.IconLocation = str(icon_path)
        sc.Save()
        return
    except Exception:
        pass

    ps = (
        "$ws = New-Object -ComObject WScript.Shell; "
        f"$s = $ws.CreateShortcut('{str(link_path)}'); "
        f"$s.TargetPath = '{str(target)}'; "
        f"$s.Arguments = '{args}'; "
        f"$s.WorkingDirectory = '{str(work_dir)}'; "
        + (f"$s.IconLocation = '{str(icon_path)}'; " if icon_path.exists() else "")
        + "$s.Save()"
    )
    subprocess.run(
        ["powershell", "-NoProfile", "-WindowStyle", "Hidden", "-Command", ps],
        check=False,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )


def _desktop_link() -> Path:
    return Path(os.environ.get("USERPROFILE") or Path.home()) / "Desktop" / f"{APP_NAME}.lnk"


def _start_menu_dir() -> Path:
    appdata = Path(os.environ.get("APPDATA") or Path.home())
    return appdata / "Microsoft" / "Windows" / "Start Menu" / "Programs" / APP_NAME


def _register_uninstaller(install_dir: Path, uninstaller_exe: Path) -> None:
    try:
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, UNINSTALL_REG_KEY) as k:
            winreg.SetValueEx(k, "DisplayName", 0, winreg.REG_SZ, DISPLAY_NAME)
            winreg.SetValueEx(k, "DisplayVersion", 0, winreg.REG_SZ, APP_VERSION)
            winreg.SetValueEx(k, "Publisher", 0, winreg.REG_SZ, "HerbaRAJ")
            winreg.SetValueEx(k, "InstallLocation", 0, winreg.REG_SZ, str(install_dir))
            winreg.SetValueEx(k, "UninstallString", 0, winreg.REG_SZ, f'"{uninstaller_exe}" --uninstall')
            winreg.SetValueEx(k, "DisplayIcon", 0, winreg.REG_SZ, str(install_dir / EXE_NAME))
            winreg.SetValueEx(k, "NoModify", 0, winreg.REG_DWORD, 1)
            winreg.SetValueEx(k, "NoRepair", 0, winreg.REG_DWORD, 1)
    except Exception:
        pass


def perform_install(
    install_dir: Path,
    desktop_shortcut: bool = True,
    start_menu_shortcut: bool = True,
    progress_cb=None,
) -> Path:
    payload = _payload_zip_path()
    if not payload.exists():
        raise FileNotFoundError(f"Embedded application payload not found: {payload}")

    install_dir = install_dir.resolve()
    install_dir.mkdir(parents=True, exist_ok=True)

    # Preserve existing user data on upgrade
    with zipfile.ZipFile(payload, "r") as zf:
        members = zf.infolist()
        total = max(1, len(members))
        for idx, info in enumerate(members, start=1):
            rel = Path(info.filename)
            target = install_dir / rel
            if info.is_dir():
                target.mkdir(parents=True, exist_ok=True)
            else:
                # Never overwrite coach's live DB, keys, or reports during reinstall/upgrade
                rel_posix = rel.as_posix().lower()
                if rel_posix in ("config/herbaraj.db", "config/api_keys.json") and target.exists():
                    continue
                target.parent.mkdir(parents=True, exist_ok=True)
                with zf.open(info) as src, target.open("wb") as dst:
                    shutil.copyfileobj(src, dst)
            if progress_cb:
                progress_cb(int((idx / total) * 90), f"Installing {rel.name}...")

    exe_path = install_dir / EXE_NAME
    icon_path = install_dir / "config" / "jarvis.ico"
    uninstaller_path = install_dir / UNINSTALLER_NAME

    if getattr(sys, "frozen", False):
        cur_exe = Path(sys.executable).resolve()
        if cur_exe != uninstaller_path:
            try:
                shutil.copy2(cur_exe, uninstaller_path)
            except Exception:
                pass

    if progress_cb:
        progress_cb(94, "Creating shortcuts...")
    if desktop_shortcut:
        _create_shortcut(exe_path, _desktop_link(), icon_path, install_dir)
    if start_menu_shortcut:
        sm = _start_menu_dir()
        _create_shortcut(exe_path, sm / f"{APP_NAME}.lnk", icon_path, install_dir)
        if uninstaller_path.exists():
            _create_shortcut(uninstaller_path, sm / f"Uninstall {APP_NAME}.lnk", icon_path, install_dir, "--uninstall")

    if progress_cb:
        progress_cb(98, "Registering installation...")
    _register_uninstaller(install_dir, uninstaller_path if uninstaller_path.exists() else exe_path)
    if progress_cb:
        progress_cb(100, "Installation complete!")
    return exe_path


def perform_uninstall(install_dir: Path, remove_user_data: bool = False) -> None:
    _desktop_link().unlink(missing_ok=True)
    sm = _start_menu_dir()
    if sm.exists():
        shutil.rmtree(sm, ignore_errors=True)
    try:
        winreg.DeleteKey(winreg.HKEY_CURRENT_USER, UNINSTALL_REG_KEY)
    except Exception:
        pass

    for sub in ("_internal", "Artifacts", "core", "actions", "plugins", "herbaraj"):
        p = install_dir / sub
        if p.exists():
            shutil.rmtree(p, ignore_errors=True)
    (install_dir / EXE_NAME).unlink(missing_ok=True)
    if remove_user_data:
        shutil.rmtree(install_dir / "config", ignore_errors=True)
        shutil.rmtree(install_dir / "memory", ignore_errors=True)

    # Deferred self-cleanup for UninstallHerbaRAJ.exe if running from inside install_dir
    if getattr(sys, "frozen", False):
        self_exe = Path(sys.executable).resolve()
        if self_exe.parent == install_dir.resolve():
            cmd = f'ping 127.0.0.1 -n 3 > nul & del /f /q "{self_exe}"'
            if remove_user_data:
                cmd += f' & rmdir /s /q "{install_dir}"'
            subprocess.Popen(
                ["cmd", "/c", cmd],
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )


def _run_gui(uninstall_mode: bool = False) -> int:
    from PyQt6.QtCore import Qt, QThread, pyqtSignal
    from PyQt6.QtGui import QIcon
    from PyQt6.QtWidgets import (
        QApplication,
        QCheckBox,
        QFileDialog,
        QFrame,
        QHBoxLayout,
        QLabel,
        QLineEdit,
        QMessageBox,
        QProgressBar,
        QPushButton,
        QVBoxLayout,
        QWidget,
    )

    class _Worker(QThread):
        prog = pyqtSignal(int, str)
        done = pyqtSignal(str)
        err = pyqtSignal(str)

        def __init__(self, target_dir: Path, desktop: bool, start_menu: bool):
            super().__init__()
            self.target_dir = target_dir
            self.desktop = desktop
            self.start_menu = start_menu

        def run(self):
            try:
                exe = perform_install(
                    self.target_dir,
                    desktop_shortcut=self.desktop,
                    start_menu_shortcut=self.start_menu,
                    progress_cb=lambda pct, msg: self.prog.emit(pct, msg),
                )
                self.done.emit(str(exe))
            except Exception as exc:
                self.err.emit(str(exc))

    app = QApplication(sys.argv)
    ico = (
        Path(sys._MEIPASS) / "jarvis.ico"
        if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS")
        else Path(__file__).resolve().parents[1] / "config" / "jarvis.ico"
    )
    if ico.exists():
        app.setWindowIcon(QIcon(str(ico)))

    if uninstall_mode:
        guess_dir = Path(sys.executable).resolve().parent if getattr(sys, "frozen", False) else default_install_dir()
        dlg = QWidget()
        dlg.setWindowTitle(f"Uninstall {APP_NAME}")
        dlg.setFixedSize(470, 230)
        dlg.setStyleSheet(
            """
            QWidget { background: #F2F6EE; color: #0F2A1D; font-family: 'Segoe UI', sans-serif; }
            QPushButton { background: #FFFFFF; border: 1px solid #6B9071; border-radius: 8px; padding: 8px 16px; color: #0F2A1D; font-weight: 600; }
            QPushButton#Danger { background: #B83B3B; border: none; color: #FFFFFF; font-weight: 700; }
            """
        )
        ul = QVBoxLayout(dlg)
        ul.setContentsMargins(20, 18, 20, 18)
        ul.setSpacing(12)
        ul.addWidget(QLabel(f"<b style='font-size:16px;'>Uninstall {DISPLAY_NAME}</b>"))
        ul.addWidget(QLabel(f"Install folder: <code>{guess_dir}</code>"))
        cb_purge = QCheckBox("Also remove saved customer database, reports, and API settings")
        cb_purge.setChecked(False)
        ul.addWidget(cb_purge)
        ul.addStretch()
        row = QHBoxLayout()
        row.addStretch()
        btn_cancel = QPushButton("Cancel")
        btn_uninst = QPushButton("Uninstall HerbaRAJ")
        btn_uninst.setObjectName("Danger")
        row.addWidget(btn_cancel)
        row.addWidget(btn_uninst)
        ul.addLayout(row)

        def _do_uninstall():
            perform_uninstall(guess_dir, remove_user_data=cb_purge.isChecked())
            QMessageBox.information(dlg, f"Uninstalled {APP_NAME}", f"{APP_NAME} has been removed.")
            dlg.close()

        btn_cancel.clicked.connect(dlg.close)
        btn_uninst.clicked.connect(_do_uninstall)
        dlg.show()
        return app.exec()

    win = QWidget()
    win.setWindowTitle(f"{APP_NAME} Installer")
    win.setFixedSize(560, 400)
    win.setStyleSheet(
        """
        QWidget { background: #F2F6EE; color: #0F2A1D; font-family: 'Segoe UI', sans-serif; }
        QFrame#Hero { background: qlineargradient(x1:0,y1:0,x2:1,y2:1, stop:0 #0F2A1D, stop:1 #375534); border-radius: 12px; }
        QLineEdit { background: #FFFFFF; border: 1px solid #AEC3B0; border-radius: 8px; padding: 7px 10px; color: #0F2A1D; }
        QPushButton { background: #FFFFFF; border: 1px solid #6B9071; border-radius: 8px; padding: 8px 16px; color: #0F2A1D; font-weight: 600; }
        QPushButton#Primary { background: #375534; border: none; color: #FFFFFF; font-weight: 700; }
        QPushButton#Primary:hover { background: #0F2A1D; }
        QProgressBar { background: #E3EED4; border: 1px solid #AEC3B0; border-radius: 6px; text-align: center; height: 22px; }
        QProgressBar::chunk { background: #375534; border-radius: 5px; }
        """
    )

    lay = QVBoxLayout(win)
    lay.setContentsMargins(20, 18, 20, 18)
    lay.setSpacing(12)

    hero = QFrame()
    hero.setObjectName("Hero")
    hl = QVBoxLayout(hero)
    hl.setContentsMargins(18, 16, 18, 16)
    t1 = QLabel(f"<b style='font-size:20px; color:#FFFFFF;'>{DISPLAY_NAME}</b>")
    t1.setStyleSheet("background:transparent;")
    t2 = QLabel("<span style='font-size:12px; color:#E3EED4;'>Standalone Wellness Coaching Workspace · Version 1.0.0</span>")
    t2.setStyleSheet("background:transparent;")
    hl.addWidget(t1)
    hl.addWidget(t2)
    lay.addWidget(hero)

    lay.addWidget(QLabel("<b>Install Folder:</b>"))
    dir_row = QHBoxLayout()
    dir_edit = QLineEdit(str(default_install_dir()))
    browse_btn = QPushButton("Browse...")
    dir_row.addWidget(dir_edit, stretch=1)
    dir_row.addWidget(browse_btn)
    lay.addLayout(dir_row)

    cb_desktop = QCheckBox("Create Desktop shortcut")
    cb_desktop.setChecked(True)
    cb_start = QCheckBox("Create Start Menu shortcuts")
    cb_start.setChecked(True)
    cb_launch = QCheckBox("Launch HerbaRAJ when setup finishes")
    cb_launch.setChecked(True)
    lay.addWidget(cb_desktop)
    lay.addWidget(cb_start)
    lay.addWidget(cb_launch)

    status_lbl = QLabel("Ready to install HerbaRAJ independently on this PC.")
    status_lbl.setStyleSheet("color:#375534; font-size:12px;")
    pbar = QProgressBar()
    pbar.setValue(0)
    lay.addWidget(status_lbl)
    lay.addWidget(pbar)

    lay.addStretch()
    btn_row = QHBoxLayout()
    btn_row.addStretch()
    cancel_btn = QPushButton("Cancel")
    install_btn = QPushButton("Install HerbaRAJ")
    install_btn.setObjectName("Primary")
    btn_row.addWidget(cancel_btn)
    btn_row.addWidget(install_btn)
    lay.addLayout(btn_row)

    state = {"worker": None, "installed_exe": None}

    def _browse():
        chosen = QFileDialog.getExistingDirectory(win, "Choose Install Directory", dir_edit.text())
        if chosen:
            p = Path(chosen)
            dir_edit.setText(str(p if p.name.lower() == APP_NAME.lower() else p / APP_NAME))

    def _start_install():
        install_btn.setEnabled(False)
        browse_btn.setEnabled(False)
        cancel_btn.setEnabled(False)
        w = _Worker(Path(dir_edit.text().strip()), cb_desktop.isChecked(), cb_start.isChecked())
        state["worker"] = w
        w.prog.connect(lambda pct, msg: (pbar.setValue(pct), status_lbl.setText(msg)))

        def _finished(exe_str: str):
            state["installed_exe"] = exe_str
            status_lbl.setText(f"Installed successfully to {Path(exe_str).parent}")
            install_btn.setText("Finish")
            install_btn.setEnabled(True)
            install_btn.clicked.disconnect()
            install_btn.clicked.connect(_finish_and_launch)

        def _failed(err: str):
            QMessageBox.critical(win, "Installation Failed", err)
            install_btn.setEnabled(True)
            browse_btn.setEnabled(True)
            cancel_btn.setEnabled(True)

        w.done.connect(_finished)
        w.err.connect(_failed)
        w.start()

    def _finish_and_launch():
        if cb_launch.isChecked() and state["installed_exe"]:
            subprocess.Popen([state["installed_exe"]], cwd=str(Path(state["installed_exe"]).parent))
        win.close()

    browse_btn.clicked.connect(_browse)
    cancel_btn.clicked.connect(win.close)
    install_btn.clicked.connect(_start_install)
    win.show()
    return app.exec()


def is_uninstaller_invocation(args: list[str], exe_path: Optional[Path] = None, frozen: Optional[bool] = None) -> bool:
    """Return True when explicitly passed --uninstall OR launched via Uninstall*.exe."""
    if any(a.lower() in ("/uninstall", "--uninstall") for a in args):
        return True
    is_frz = getattr(sys, "frozen", False) if frozen is None else frozen
    if is_frz:
        ep = exe_path or Path(sys.executable)
        if ep.name.lower().startswith("uninstall"):
            return True
    return False


def main() -> int:
    args = sys.argv[1:]
    silent = any(a.lower() in ("/silent", "/verysilent", "--silent") for a in args)
    uninstall = is_uninstaller_invocation(args)
    no_shortcuts = any(a.lower() in ("--no-shortcuts", "/noshortcuts") for a in args)

    target_dir = default_install_dir()
    for i, a in enumerate(args):
        if a.lower().startswith(("/dir=", "--dir=")):
            target_dir = Path(a.split("=", 1)[1].strip('"'))
        elif a.lower() in ("--dir", "/dir") and i + 1 < len(args):
            target_dir = Path(args[i + 1].strip('"'))

    if uninstall:
        if silent:
            guess = Path(sys.executable).resolve().parent if getattr(sys, "frozen", False) else target_dir
            perform_uninstall(guess, remove_user_data=False)
            return 0
        return _run_gui(uninstall_mode=True)

    if silent:
        exe = perform_install(
            target_dir,
            desktop_shortcut=not no_shortcuts,
            start_menu_shortcut=not no_shortcuts,
        )
        print(f"Installed: {exe}")
        return 0

    return _run_gui(uninstall_mode=False)


if __name__ == "__main__":
    sys.exit(main())
