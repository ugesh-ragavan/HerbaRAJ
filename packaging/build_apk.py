"""Compile and sign HerbaRAJ_Mobile_TV.apk (Android Mobile + Android TV) using JDK 17 + Android SDK tools."""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ANDROID_DIR = ROOT / "herbaraj_android"
MAIN_DIR = ANDROID_DIR / "app" / "src" / "main"
OUT_DIR = ROOT / "herba.apk"
STAGE = ROOT / "packaging" / "apk_stage"
KEYSTORE = ROOT / "packaging" / "herbaraj_android.jks"


def _find_toolchain() -> tuple[Path, Path]:
    tc = Path(os.environ.get("LOCALAPPDATA") or Path.home()) / "HerbaAndroidToolchain"
    jdk = tc / "jdk17"
    sdk = tc / "android-sdk"
    if not (jdk / "bin" / "javac.exe").exists():
        raise FileNotFoundError(f"JDK 17 not found at {jdk}")
    if not (sdk / "platforms" / "android-34" / "android.jar").exists():
        raise FileNotFoundError(f"android-34 platform not found in {sdk}")
    return jdk, sdk


def _run(cmd: list[str], cwd: Path = ROOT) -> str:
    print(">>", " ".join(cmd), flush=True)
    proc = subprocess.run(cmd, cwd=str(cwd), capture_output=True, text=True)
    if proc.stdout.strip():
        print(proc.stdout.strip(), flush=True)
    if proc.stderr.strip():
        print(proc.stderr.strip(), flush=True)
    if proc.returncode != 0:
        raise subprocess.CalledProcessError(proc.returncode, cmd, proc.stdout, proc.stderr)
    return proc.stdout


def build_apk() -> Path:
    if str(ROOT) not in sys.path:
        sys.path.insert(0, str(ROOT))
    from prepare_android_assets import export_grounded_catalog, generate_android_icons_and_banner

    export_grounded_catalog()
    generate_android_icons_and_banner()

    jdk, sdk = _find_toolchain()
    bt = sdk / "build-tools" / "34.0.0"
    android_jar = sdk / "platforms" / "android-34" / "android.jar"

    aapt2 = bt / "aapt2.exe"
    d8 = bt / "d8.bat"
    zipalign = bt / "zipalign.exe"
    apksigner = bt / "apksigner.bat"
    javac = jdk / "bin" / "javac.exe"
    keytool = jdk / "bin" / "keytool.exe"

    os.environ["JAVA_HOME"] = str(jdk)
    os.environ["PATH"] = f"{jdk / 'bin'};{bt};{os.environ.get('PATH', '')}"

    shutil.rmtree(STAGE, ignore_errors=True)
    STAGE.mkdir(parents=True, exist_ok=True)
    OUT_DIR.mkdir(parents=True, exist_ok=True)

    res_zip = STAGE / "compiled_res.zip"
    gen_dir = STAGE / "gen_src"
    cls_dir = STAGE / "classes"
    dex_dir = STAGE / "dex"
    gen_dir.mkdir(parents=True, exist_ok=True)
    cls_dir.mkdir(parents=True, exist_ok=True)
    dex_dir.mkdir(parents=True, exist_ok=True)

    # 1. Compile Android resources
    _run([str(aapt2), "compile", "--dir", str(MAIN_DIR / "res"), "-o", str(res_zip)])

    # 2. Link resources + AndroidManifest + assets into base APK
    unaligned_apk = STAGE / "unaligned.apk"
    _run([
        str(aapt2), "link",
        "-I", str(android_jar),
        "--manifest", str(MAIN_DIR / "AndroidManifest.xml"),
        "--java", str(gen_dir),
        "-A", str(MAIN_DIR / "assets"),
        "-o", str(unaligned_apk),
        str(res_zip),
    ])

    # 3. Compile Java + R.java (release 11 bytecode compatible with D8 min-api 24)
    java_files = [str(p) for p in sorted(gen_dir.rglob("*.java"))] + [
        str(p) for p in sorted((MAIN_DIR / "java").rglob("*.java"))
    ]
    _run([
        str(javac),
        "--release", "11",
        "-encoding", "UTF-8",
        "-classpath", str(android_jar),
        "-d", str(cls_dir),
        *java_files,
    ])

    # 4. Dex compiled classes with d8
    class_files = [str(p) for p in sorted(cls_dir.rglob("*.class"))]
    _run([
        str(d8),
        "--lib", str(android_jar),
        "--min-api", "24",
        "--release",
        "--output", str(dex_dir),
        *class_files,
    ])

    # 5. Package classes.dex into APK
    dex_file = dex_dir / "classes.dex"
    with zipfile.ZipFile(unaligned_apk, "a", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.write(dex_file, "classes.dex")

    # 6. Zipalign on 4-byte boundary
    aligned_apk = STAGE / "aligned.apk"
    _run([str(zipalign), "-f", "-p", "4", str(unaligned_apk), str(aligned_apk)])

    # 7. Ensure signing keystore exists and sign APK (v1 + v2 + v3)
    if not KEYSTORE.exists():
        _run([
            str(keytool), "-genkeypair", "-v",
            "-keystore", str(KEYSTORE),
            "-alias", "herbaraj",
            "-keyalg", "RSA", "-keysize", "2048",
            "-validity", "10000",
            "-storepass", "herbaraj123",
            "-keypass", "herbaraj123",
            "-dname", "CN=HerbaRAJ, O=HerbaRAJ, C=IN",
        ])

    final_apk = OUT_DIR / "HerbaRAJ_Mobile_TV.apk"
    if final_apk.exists():
        final_apk.unlink()
    _run([
        str(apksigner), "sign",
        "--min-sdk-version", "24",
        "--v1-signing-enabled", "true",
        "--v2-signing-enabled", "true",
        "--v3-signing-enabled", "true",
        "--ks", str(KEYSTORE),
        "--ks-key-alias", "herbaraj",
        "--ks-pass", "pass:herbaraj123",
        "--key-pass", "pass:herbaraj123",
        "--out", str(final_apk),
        str(aligned_apk),
    ])

    # 8. Verify APK signature + dump manifest badging (Mobile + TV verification)
    _run([str(apksigner), "verify", "--verbose", str(final_apk)])
    badging = _run([str(aapt2), "dump", "badging", str(final_apk)])
    print(f"APK Built & Verified: {final_apk} ({final_apk.stat().st_size / (1024 * 1024):.2f} MB)")
    shutil.rmtree(STAGE, ignore_errors=True)
    return final_apk


if __name__ == "__main__":
    build_apk()
