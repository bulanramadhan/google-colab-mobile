#!/usr/bin/env python3
"""Build Google Colab Manager Android APK from a Colab/Linux environment.

Python counterpart of build_android.sh. Keeps the same signing, verification,
Flutter test, and Google Drive artifact-backup guarantees.
"""
from __future__ import annotations

import hashlib
import os
import re
import shutil
import subprocess
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MODE = sys.argv[1] if len(sys.argv) > 1 else "debug"
GOOGLE_SERVER_CLIENT_ID = os.environ.get(
    "GOOGLE_SERVER_CLIENT_ID",
    "447491041204-7rjftjddm6ej2t5apcuat5neh8n93ooa.apps.googleusercontent.com",
)
DRIVE_ROOT = Path("/content/drive/MyDrive")
DRIVE_PROJECT = DRIVE_ROOT / "colab-projects/google-colab-mobile"
ANDROID_USER_HOME = Path(os.environ.get("ANDROID_USER_HOME", str(Path.home() / ".android")))
LOCAL_DEBUG_KEYSTORE = ANDROID_USER_HOME / "debug.keystore"
DRIVE_KEYSTORE_DIR = DRIVE_ROOT / "colab-projects/google-colab-manager/keys"
DRIVE_DEBUG_KEYSTORE = DRIVE_KEYSTORE_DIR / "debug.keystore"
EXPECTED_ANDROID_SHA1 = "D4:61:2F:51:53:85:01:80:93:93:2D:AB:2F:CE:F5:95:FB:F3:59:6B"
EXPECTED_GRADLE_WRAPPER_JAR_SHA256 = "2db75c40782f5e8ba1fc278a5574bab070adccb2d21ca5a6e5ed840888448046"
EXPECTED_GRADLE_DISTRIBUTION_SHA256 = "2ab88d6de2c23e6adae7363ae6e29cbdd2a709e992929b48b6530fd0c7133bd6"


def info(message: str) -> None:
    print(message, flush=True)


def run(command: list[str], *, env: dict[str, str], cwd: Path = ROOT) -> None:
    info("[RUN] " + " ".join(command))
    subprocess.run(command, cwd=cwd, env=env, check=True)


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def bootstrap_environment(env: dict[str, str]) -> dict[str, str]:
    """Load the native Python Colab toolchain bootstrap."""
    setup = ROOT / "scripts/setup_colab_android.py"
    if not setup.is_file():
        raise RuntimeError(f"Bootstrap Python tidak ditemukan: {setup}")
    import importlib.util
    spec = importlib.util.spec_from_file_location("colab_android_setup", setup)
    if spec is None or spec.loader is None:
        raise RuntimeError("Modul setup_colab_android.py tidak dapat dimuat.")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.bootstrap_environment(env)

def ensure_debug_keystore(env: dict[str, str]) -> str:
    if not DRIVE_ROOT.is_dir():
        raise RuntimeError(
            "Google Drive belum ter-mount; signing identity lama wajib tersedia di Drive."
        )
    if not DRIVE_DEBUG_KEYSTORE.is_file():
        raise RuntimeError(
            "Keystore debug yang sudah terdaftar tidak ditemukan pada lokasi kanonis: "
            f"{DRIVE_DEBUG_KEYSTORE}. Build dihentikan; keystore baru tidak akan dibuat."
        )

    ANDROID_USER_HOME.mkdir(parents=True, exist_ok=True)
    shutil.copy2(DRIVE_DEBUG_KEYSTORE, LOCAL_DEBUG_KEYSTORE)
    LOCAL_DEBUG_KEYSTORE.chmod(0o600)
    certificate = subprocess.run(
        [
            "keytool", "-list", "-v", "-keystore", str(LOCAL_DEBUG_KEYSTORE),
            "-storepass", "android", "-alias", "androiddebugkey",
        ],
        env=env, text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
        check=True,
    ).stdout
    actual_sha1 = key_fingerprint(certificate, "SHA1")
    if actual_sha1.replace(":", "").upper() != EXPECTED_ANDROID_SHA1.replace(":", "").upper():
        raise RuntimeError(
            "SHA-1 keystore tidak cocok dengan signing identity Google OAuth yang sudah terdaftar. "
            "Build dihentikan; jangan membuat/mendaftarkan identitas pengganti. "
            f"Expected={EXPECTED_ANDROID_SHA1}; actual={actual_sha1}"
        )
    info("[SUCCESS] Existing canonical keystore matches the registered Android OAuth SHA-1.")
    return certificate

def ensure_gradle_wrapper(env: dict[str, str]) -> None:
    properties = ROOT / "android/gradle/wrapper/gradle-wrapper.properties"
    if not properties.is_file():
        raise RuntimeError("Gradle wrapper properties tidak ditemukan.")
    lines = properties.read_text(encoding="utf-8").splitlines()
    expected_url = "distributionUrl=https\\://services.gradle.org/distributions/gradle-8.10.2-all.zip"
    expected_sum = f"distributionSha256Sum={EXPECTED_GRADLE_DISTRIBUTION_SHA256}"
    if expected_url not in lines or expected_sum not in lines:
        raise RuntimeError("Gradle wrapper URL/checksum tidak sesuai baseline yang dipatok.")
    wrapper = ROOT / "android/gradle/wrapper/gradle-wrapper.jar"
    gradlew = ROOT / "android/gradlew"
    if wrapper.is_file() and gradlew.is_file():
        actual = sha256(wrapper)
        if actual != EXPECTED_GRADLE_WRAPPER_JAR_SHA256:
            raise RuntimeError(
                "Gradle wrapper JAR SHA-256 mismatch; refusing to execute it. "
                f"Expected={EXPECTED_GRADLE_WRAPPER_JAR_SHA256}; actual={actual}"
            )
        return

    info("[INFO] Generating Gradle wrapper from Flutter templates...")
    with tempfile.TemporaryDirectory(prefix="gcm-wrapper-") as temporary:
        scaffold = Path(temporary) / "wrapper_seed"
        run(
            [
                "flutter", "create", "--platforms=android",
                "--org", "com.bulanramadhan",
                "--project-name", "wrapper_seed", str(scaffold),
            ],
            env=env,
        )
        source_gradlew = scaffold / "android/gradlew"
        source_wrapper = scaffold / "android/gradle/wrapper/gradle-wrapper.jar"
        if not source_gradlew.is_file() or not source_wrapper.is_file():
            raise RuntimeError("Flutter scaffold tidak menghasilkan Gradle wrapper.")
        wrapper.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source_gradlew, gradlew)
        shutil.copy2(source_wrapper, wrapper)
        gradlew.chmod(0o755)
        actual = sha256(wrapper)
        if actual != EXPECTED_GRADLE_WRAPPER_JAR_SHA256:
            raise RuntimeError(
                "Generated Gradle wrapper JAR SHA-256 mismatch; refusing to execute it. "
                f"Expected={EXPECTED_GRADLE_WRAPPER_JAR_SHA256}; actual={actual}"
            )


def key_fingerprint(certificate: str, label: str) -> str:
    match = re.search(rf"{label}:\s*([0-9A-Fa-f:]+)", certificate)
    if not match:
        raise RuntimeError(f"Fingerprint {label} tidak ditemukan pada keystore.")
    return match.group(1).upper()


def main() -> int:
    if MODE not in {"debug", "release"}:
        print("Usage: python3 scripts/build_android.py [debug|release]", file=sys.stderr)
        return 2
    if not GOOGLE_SERVER_CLIENT_ID:
        raise RuntimeError("Google OAuth Web client ID is missing.")
    if MODE == "release" and not (ROOT / "android/key.properties").is_file():
        raise RuntimeError(
            "Release build requires android/key.properties. "
            "Copy android/key.properties.example and configure your private keystore."
        )

    env = os.environ.copy()
    if not shutil.which("flutter", path=env.get("PATH")):
        info("[INFO] Flutter belum tersedia. Menyiapkan toolchain Colab...")
        env = bootstrap_environment(env)
    if not shutil.which("flutter", path=env.get("PATH")):
        raise RuntimeError("Flutter SDK tetap tidak tersedia setelah bootstrap.")

    key_certificate = ""
    if MODE == "debug":
        key_certificate = ensure_debug_keystore(env)

    ensure_gradle_wrapper(env)
    info("[INFO] Flutter version:")
    run(["flutter", "--version"], env=env)
    info("[INFO] Resolving Dart/Flutter dependencies...")
    run(["flutter", "pub", "get"], env=env)
    info("[INFO] Running static analysis...")
    run(["flutter", "analyze"], env=env)
    info("[INFO] Running tests...")
    run(["flutter", "test"], env=env)

    info(f"[INFO] Building {MODE} APK...")
    run(
        [
            "flutter", "build", "apk", f"--{MODE}",
            f"--dart-define=GOOGLE_SERVER_CLIENT_ID={GOOGLE_SERVER_CLIENT_ID}",
        ],
        env=env,
    )

    pubspec = (ROOT / "pubspec.yaml").read_text(encoding="utf-8")
    version_match = re.search(r"(?m)^version:\s*(\S+)", pubspec)
    if not version_match:
        raise RuntimeError("Field version tidak ditemukan di pubspec.yaml.")
    version = version_match.group(1)
    built_apk = ROOT / f"build/app/outputs/flutter-apk/app-{MODE}.apk"
    if not built_apk.is_file():
        raise RuntimeError(f"APK hasil build tidak ditemukan: {built_apk}")

    # Verify the final signer before copying the APK into dist/ or Drive.
    sdk_root = Path(env.get("ANDROID_SDK_ROOT", env.get("ANDROID_HOME", "/content/android-sdk")))
    build_tools = sdk_root / "build-tools"
    signers = sorted(build_tools.glob("*/apksigner"), key=lambda p: p.parent.name)
    if not signers:
        raise RuntimeError("apksigner tidak ditemukan; sertifikat APK tidak dapat diverifikasi.")
    apk_info = subprocess.run(
        [str(signers[-1]), "verify", "--print-certs", str(built_apk)],
        env=env, text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
        check=True,
    ).stdout
    apk_match = re.search(r"certificate SHA-1 digest:\s*([0-9A-Fa-f]+)", apk_info)
    expected_sha1 = EXPECTED_ANDROID_SHA1.replace(":", "").upper()
    if not apk_match or apk_match.group(1).upper() != expected_sha1:
        raise RuntimeError(
            "SHA-1 sertifikat APK tidak cocok dengan signing identity Google OAuth yang sudah terdaftar.\n"
            + apk_info
        )
    if MODE == "debug":
        key_sha1 = key_fingerprint(key_certificate, "SHA1")
        key_sha256 = key_fingerprint(key_certificate, "SHA256")
        normalized_key = key_sha1.replace(":", "").upper()
        if apk_match.group(1).upper() != normalized_key:
            raise RuntimeError("Sertifikat APK tidak cocok dengan keystore debug yang digunakan.")
    info("[SUCCESS] APK signer matches the existing registered Android OAuth SHA-1.")

    output_dir = ROOT / "dist"
    output_dir.mkdir(exist_ok=True)
    output = output_dir / f"GoogleColabManager-{version}-{MODE}.apk"
    shutil.copy2(built_apk, output)
    checksum = sha256(output)
    (Path(str(output) + ".sha256")).write_text(
        f"{checksum}  {output.name}\n", encoding="utf-8"
    )
    info("\n[SUCCESS] APK created:")
    info(str(output))
    info(f"{checksum}  {output.name}")

    if not DRIVE_ROOT.is_dir():
        raise RuntimeError("Google Drive tidak ter-mount; APK hanya tersedia di dist/ runtime.")

    artifact_dir = Path(os.environ.get("COLAB_ARTIFACT_DIR", str(DRIVE_PROJECT / "builds")))
    artifact_dir.mkdir(parents=True, exist_ok=True)
    snapshot_stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S-UTC")
    snapshot = artifact_dir / f"{output.stem}-{snapshot_stamp}.apk"
    drive_apk = artifact_dir / output.name
    shutil.copy2(output, drive_apk)
    shutil.copy2(output, snapshot)
    for artifact in (drive_apk, snapshot):
        Path(str(artifact) + ".sha256").write_text(
            f"{sha256(artifact)}  {artifact.name}\n", encoding="utf-8"
        )

    local_sha = sha256(output)
    drive_sha = sha256(drive_apk)
    snapshot_sha = sha256(snapshot)
    if local_sha != drive_sha or local_sha != snapshot_sha:
        raise RuntimeError(
            f"Verifikasi salinan APK di Google Drive gagal. "
            f"Lokal={local_sha} Drive={drive_sha} Snapshot={snapshot_sha}"
        )

    info("[SUCCESS] APK Drive terverifikasi (SHA256 cocok):")
    info(str(drive_apk))
    info("[SUCCESS] Salinan bertimestamp:")
    info(str(snapshot))
    info(f"[INFO] SHA256 Drive: {drive_sha}")
    info(f"[INFO] Waktu build UTC: {snapshot_stamp}")

    if MODE == "debug":
        key_sha1 = key_fingerprint(key_certificate, "SHA1")
        key_sha256 = key_fingerprint(key_certificate, "SHA256")
        print("\n" + "=" * 60)
        print(" EXISTING ANDROID OAUTH SIGNING IDENTITY VERIFIED")
        print("=" * 60)
        print("Package name : com.bulanramadhan.googlecolabmanager")
        print(f"SHA-1        : {key_sha1}")
        print(f"SHA-256      : {key_sha256}")
        print(f"Keystore     : {DRIVE_DEBUG_KEYSTORE}")
        print("Alias        : androiddebugkey")
        print("Store pass   : android (debug key only)")
        print("Key pass     : android (debug key only)")
        print("=" * 60)
        info("[INFO] Existing Google Cloud Android OAuth registration is preserved; do not add or replace its SHA-1.")
        info("[INFO] Jangan gunakan debug keystore ini untuk rilis produksi.")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except subprocess.CalledProcessError as error:
        print(f"[ERROR] Perintah gagal dengan exit code {error.returncode}: {error.cmd}", file=sys.stderr)
        raise SystemExit(error.returncode or 1)
    except Exception as error:
        print(f"[ERROR] {error}", file=sys.stderr)
        raise SystemExit(1)
