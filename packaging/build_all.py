"""End-to-end build pipeline producing independent HerbaRAJ_Setup.exe in herba.exe/."""
from __future__ import annotations

import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
STAGE = ROOT / "packaging" / "build_stage"
OUT_DIR = ROOT / "herba.exe"
ICON_PATH = ROOT / "config" / "jarvis.ico"


def _run(cmd: list[str], cwd: Path = ROOT) -> None:
    print(">>", " ".join(cmd), flush=True)
    subprocess.run(cmd, cwd=str(cwd), check=True)


def build_clean_seed_db(seed_db_path: Path) -> Path:
    if seed_db_path.exists():
        seed_db_path.unlink()
    seed_db_path.parent.mkdir(parents=True, exist_ok=True)
    if str(ROOT) not in sys.path:
        sys.path.insert(0, str(ROOT))
    from herbaraj.data.database import init_db
    from herbaraj.data.repositories import HerbaRepository
    from herbaraj.knowledge.artifacts_indexer import index_artifacts_directory
    from herbaraj.knowledge.loader import seed_products_if_empty

    init_db(seed_db_path)
    repo = HerbaRepository(seed_db_path)
    seed_products_if_empty(repo)
    art_dir = ROOT / "Artifacts"
    if art_dir.exists():
        index_artifacts_directory(artifacts_dir=art_dir, db_path=seed_db_path, force=True)
    print(f"Built clean catalog seed DB at {seed_db_path} ({seed_db_path.stat().st_size} bytes)")
    return seed_db_path


def build_app_bundle(pyinstaller_exe: Path, seed_db_path: Path) -> Path:
    dist_dir = STAGE / "dist"
    work_dir = STAGE / "work_app"
    shutil.rmtree(dist_dir, ignore_errors=True)
    shutil.rmtree(work_dir, ignore_errors=True)

    add_datas = [
        (ROOT / "Artifacts", "Artifacts"),
        (ROOT / "core", "core"),
        (ROOT / "actions", "actions"),
        (ROOT / "plugins", "plugins"),
        (ROOT / "herbaraj" / "knowledge" / "products.json", "herbaraj/knowledge"),
        (ICON_PATH, "config"),
        (seed_db_path, "config"),
    ]
    hidden_imports = [
        "main",
        "ui",
        "herbaraj",
        "herbaraj.ui.workspace",
        "herbaraj.data.database",
        "herbaraj.data.repositories",
        "herbaraj.knowledge.catalog_parser",
        "herbaraj.knowledge.artifacts_indexer",
        "herbaraj.reports.body_composition_report",
        "herbaraj.reports.certificate",
        "herbaraj.reports.charts",
        "herbaraj.services.handoff_service",
        "herbaraj.services.progress_service",
        "herbaraj.services.herba_brain",
        "herbaraj.services.voice_bridge",
        "actions.herba_actions",
        "core",
        "core.gemini",
        "core.action_loader",
        "core.plugin_loader",
        "core.tls",
        "memory",
        "memory.config_manager",
        "memory.memory_manager",
        "memory.session_memory",
        "memory.md_profiles",
        "memory.identity_memory",
        "providers",
        "gui",
        "dashboard",
        "PyQt6.QtPrintSupport",
        "PyQt6.QtSvg",
        "pypdfium2",
        "PyPDF2",
        "pdfplumber",
        "docx",
        "openpyxl",
        "pptx",
        "google.genai",
        "sounddevice",
        "numpy",
        "cv2",
        "PIL",
        "mss",
        "requests",
        "certifi",
        "bs4",
        "ddgs",
        "psutil",
        "pyperclip",
        "win32com.client",
    ]
    collect_all = ["PyQt6", "pypdfium2", "certifi"]

    cmd = [
        str(pyinstaller_exe),
        "--noconfirm",
        "--clean",
        "--onedir",
        "--windowed",
        "--name", "HerbaRAJ",
        "--icon", str(ICON_PATH),
        "--distpath", str(dist_dir),
        "--workpath", str(work_dir),
        "--specpath", str(STAGE),
        "--paths", str(ROOT),
    ]
    for src, dst in add_datas:
        if src.exists():
            cmd.extend(["--add-data", f"{src};{dst}"])
    for hi in hidden_imports:
        cmd.extend(["--hidden-import", hi])
    for pkg in collect_all:
        cmd.extend(["--collect-all", pkg])
    for subpkg in ("herbaraj", "core", "memory", "actions", "providers", "gui"):
        if (ROOT / subpkg).exists():
            cmd.extend(["--collect-submodules", subpkg])

    cmd.append(str(ROOT / "run_herbaraj.py"))
    _run(cmd)

    app_dir = dist_dir / "HerbaRAJ"
    # Mirror icon into install root/config/jarvis.ico for desktop & Start Menu shortcuts
    cfg_dir = app_dir / "config"
    cfg_dir.mkdir(parents=True, exist_ok=True)
    shutil.copy2(ICON_PATH, cfg_dir / "jarvis.ico")
    return app_dir


def create_payload_zip(app_dir: Path, payload_zip: Path) -> Path:
    if payload_zip.exists():
        payload_zip.unlink()
    print(f"Compressing {app_dir} -> {payload_zip} ...", flush=True)
    with zipfile.ZipFile(payload_zip, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zf:
        for f in sorted(app_dir.rglob("*")):
            rel = f.relative_to(app_dir)
            if f.is_dir():
                continue
            zf.write(f, rel.as_posix())
    print(f"Payload ready: {payload_zip.stat().st_size / (1024 * 1024):.1f} MB", flush=True)
    return payload_zip


def build_installer_exe(pyinstaller_exe: Path, payload_zip: Path) -> Path:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    work_inst = STAGE / "work_installer"
    shutil.rmtree(work_inst, ignore_errors=True)

    cmd = [
        str(pyinstaller_exe),
        "--noconfirm",
        "--clean",
        "--onefile",
        "--windowed",
        "--name", "HerbaRAJ_Setup",
        "--icon", str(ICON_PATH),
        "--distpath", str(OUT_DIR),
        "--workpath", str(work_inst),
        "--specpath", str(STAGE),
        "--add-data", f"{payload_zip};.",
        "--add-data", f"{ICON_PATH};.",
        "--hidden-import", "win32com.client",
        "--hidden-import", "PyQt6",
        str(ROOT / "packaging" / "installer_app.py"),
    ]
    _run(cmd)
    out_exe = OUT_DIR / "HerbaRAJ_Setup.exe"
    print(f"Installer generated: {out_exe} ({out_exe.stat().st_size / (1024 * 1024):.1f} MB)")
    return out_exe


def main() -> int:
    STAGE.mkdir(parents=True, exist_ok=True)
    pyinstaller_exe = Path(sys.executable).resolve().parent / "pyinstaller.exe"
    if not pyinstaller_exe.exists():
        raise FileNotFoundError(f"pyinstaller.exe not found at {pyinstaller_exe}")

    seed_db = build_clean_seed_db(STAGE / "herbaraj_seed.db")
    app_dir = build_app_bundle(pyinstaller_exe, seed_db)
    payload_zip = create_payload_zip(app_dir, STAGE / "HerbaRAJ_Payload.zip")
    build_installer_exe(pyinstaller_exe, payload_zip)
    return 0


if __name__ == "__main__":
    sys.exit(main())
