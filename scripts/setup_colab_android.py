#!/usr/bin/env python3
"""Provision Flutter, Java 17 and Android SDK on a fresh Colab/Linux VM."""
from __future__ import annotations
import hashlib, json, os, shutil, stat, subprocess, sys, tarfile, tempfile, urllib.request, zipfile
from pathlib import Path

FLUTTER_VERSION = "3.32.8"
FLUTTER_FRAMEWORK_REVISION = "edada7c56edf4a183c1735310e123c7f923584f1"
# From Google official Flutter release metadata for 3.32.8 (framework revision pinned below).
FLUTTER_SHA256 = "c2c7d75f9be53f10f3fdba2f7e042b2ef0852cc088392b374bcec34c6204ed8c"
ANDROID_HOME = Path(os.environ.get("ANDROID_HOME", os.environ.get("ANDROID_SDK_ROOT", "/content/android-sdk"))).expanduser()
FLUTTER_HOME = Path(os.environ.get("FLUTTER_HOME", "/content/flutter")).expanduser()
JAVA17_HOME = Path("/usr/lib/jvm/java-17-openjdk-amd64")
CMDLINE_TOOLS_URL = "https://dl.google.com/android/repository/commandlinetools-linux-11076708_latest.zip"
# Cross-checked against the Android SDK 12.0 archive digest in the rbtlog transparency record and ARM build recipe.
CMDLINE_TOOLS_SHA256 = "2d2d50857e4eb553af5a6dc3ad507a17adf43d115264b1afc116f95c92e5e258"
CMDLINE_TOOLS_VERSION = "12.0"
FLUTTER_URL = f"https://storage.googleapis.com/flutter_infra_release/releases/stable/linux/flutter_linux_{FLUTTER_VERSION}-stable.tar.xz"

def info(message: str) -> None:
    print(message, flush=True)

def run(command: list[str], *, env: dict[str, str], check: bool = True, input_text: str | None = None):
    info("[RUN] " + " ".join(command))
    return subprocess.run(command, env=env, check=check, text=True, input=input_text)

def download(url: str, destination: Path) -> None:
    destination.parent.mkdir(parents=True, exist_ok=True)
    info(f"[INFO] Downloading {url}")
    request = urllib.request.Request(url, headers={"User-Agent": "GoogleColabManager-build/1.0"})
    with urllib.request.urlopen(request, timeout=60) as response, destination.open("wb") as output:
        shutil.copyfileobj(response, output)

def ensure_java17(env: dict[str, str]) -> None:
    java = JAVA17_HOME / "bin/java"
    if not java.is_file():
        info("[INFO] Installing OpenJDK 17...")
        if not shutil.which("apt-get", path=env.get("PATH")):
            raise RuntimeError("OpenJDK 17 diperlukan tetapi apt-get tidak tersedia.")
        run(["apt-get", "update", "-qq"], env=env)
        run(["apt-get", "install", "-y", "-qq", "openjdk-17-jdk"],
            env={**env, "DEBIAN_FRONTEND": "noninteractive"})
    if not java.is_file():
        raise RuntimeError(f"Instalasi Java 17 tidak menyediakan {java}.")
    env["JAVA_HOME"] = str(JAVA17_HOME)
    env["PATH"] = str(JAVA17_HOME / "bin") + os.pathsep + env.get("PATH", "")

def verify_flutter(flutter: str, env: dict[str, str]) -> None:
    result = subprocess.run(
        [flutter, "--version", "--machine"],
        env=env, text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
        check=True,
    )
    try:
        metadata = json.loads(result.stdout)
    except json.JSONDecodeError as error:
        raise RuntimeError("Flutter tidak menghasilkan metadata versi yang valid.") from error
    if (
        metadata.get("frameworkVersion") != FLUTTER_VERSION
        or metadata.get("frameworkRevision") != FLUTTER_FRAMEWORK_REVISION
    ):
        raise RuntimeError(
            "Flutter toolchain tidak cocok dengan versi/revisi yang dipatok. "
            f"Expected={FLUTTER_VERSION}/{FLUTTER_FRAMEWORK_REVISION}; "
            f"actual={metadata.get('frameworkVersion')}/{metadata.get('frameworkRevision')}"
        )


def ensure_flutter(env: dict[str, str]) -> None:
    existing = shutil.which("flutter", path=env.get("PATH"))
    if existing:
        verify_flutter(existing, env)
        info(f"[SUCCESS] Flutter pinned version verified: {existing}")
        return

    flutter = FLUTTER_HOME / "bin/flutter"
    if not flutter.is_file():
        info(f"[INFO] Installing pinned Flutter {FLUTTER_VERSION}...")
        FLUTTER_HOME.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(prefix="gcm-flutter-") as temp:
            archive = Path(temp) / "flutter.tar.xz"
            download(FLUTTER_URL, archive)
            digest_state = hashlib.sha256()
            with archive.open("rb") as archive_stream:
                for chunk in iter(lambda: archive_stream.read(1024 * 1024), b""):
                    digest_state.update(chunk)
            digest = digest_state.hexdigest()
            if digest != FLUTTER_SHA256:
                raise RuntimeError(
                    "SHA-256 Flutter archive tidak cocok; ekstraksi dibatalkan. "
                    f"Expected={FLUTTER_SHA256}; actual={digest}"
                )
            with tarfile.open(archive, "r:xz") as bundle:
                bundle.extractall("/content", filter="data")
    if not flutter.is_file():
        raise RuntimeError(f"Flutter tidak ditemukan setelah instalasi: {flutter}")
    verify_flutter(str(flutter), env)
    env["PATH"] = str(FLUTTER_HOME / "bin") + os.pathsep + env.get("PATH", "")

def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def safe_extract_zip(archive: Path, destination: Path) -> None:
    root = destination.resolve()
    with zipfile.ZipFile(archive) as bundle:
        for member in bundle.infolist():
            member_path = Path(member.filename)
            if member_path.is_absolute() or ".." in member_path.parts:
                raise RuntimeError(f"Path traversal dalam Android SDK archive: {member.filename}")
            unix_mode = (member.external_attr >> 16) & 0xFFFF
            if stat.S_ISLNK(unix_mode):
                raise RuntimeError(f"Symlink tidak diizinkan dalam Android SDK archive: {member.filename}")
            target = (root / member.filename).resolve()
            if target != root and root not in target.parents:
                raise RuntimeError(f"Path archive keluar dari direktori ekstraksi: {member.filename}")
        bundle.extractall(root)


def ensure_android_sdk(env: dict[str, str]) -> None:
    ANDROID_HOME.mkdir(parents=True, exist_ok=True)
    sdkmanager = ANDROID_HOME / "cmdline-tools/latest/bin/sdkmanager"
    if not sdkmanager.is_file():
        info("[INFO] Installing Android command-line tools...")
        with tempfile.TemporaryDirectory(prefix="gcm-android-sdk-") as temp:
            archive = Path(temp) / "cmdline-tools.zip"
            download(CMDLINE_TOOLS_URL, archive)
            actual_sha256 = sha256_file(archive)
            if actual_sha256 != CMDLINE_TOOLS_SHA256:
                raise RuntimeError(
                    "SHA-256 Android command-line tools tidak cocok; ekstraksi dibatalkan. "
                    f"Expected={CMDLINE_TOOLS_SHA256}; actual={actual_sha256}"
                )
            safe_extract_zip(archive, Path(temp) / "unpacked")
            extracted = Path(temp) / "unpacked/cmdline-tools"
            target = ANDROID_HOME / "cmdline-tools/latest"
            target.parent.mkdir(parents=True, exist_ok=True)
            if target.exists():
                shutil.rmtree(target)
            shutil.move(str(extracted), str(target))
    if not sdkmanager.is_file():
        raise RuntimeError(f"sdkmanager tidak ditemukan: {sdkmanager}")
    sdk_version = subprocess.run(
        [str(sdkmanager), "--version"],
        env=env, text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
        check=True,
    ).stdout.strip()
    if sdk_version != CMDLINE_TOOLS_VERSION:
        raise RuntimeError(
            "Android command-line tools tidak cocok dengan versi yang dipatok. "
            f"Expected={CMDLINE_TOOLS_VERSION}; actual={sdk_version}"
        )

    # ZIP extraction and Drive-backed SDK caches can lose Unix executable bits.
    # Restore execute permission for every Unix launcher in cmdline-tools/bin
    # before invoking sdkmanager (and before Flutter discovers the SDK).
    sdk_bin_path = ANDROID_HOME / "cmdline-tools/latest/bin"
    for launcher in sdk_bin_path.iterdir():
        if not launcher.is_file():
            continue
        try:
            with launcher.open("rb") as stream:
                has_shebang = stream.read(2) == b"#!"
            if has_shebang:
                launcher.chmod(
                    launcher.stat().st_mode
                    | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH
                )
        except OSError as error:
            raise RuntimeError(
                f"Tidak dapat memperbaiki izin executable {launcher}: {error}"
            ) from error

    if not os.access(sdkmanager, os.X_OK):
        raise RuntimeError(
            f"sdkmanager masih tidak executable setelah perbaikan izin: {sdkmanager}"
        )

    sdk_bin = str(sdk_bin_path)
    env["ANDROID_HOME"] = str(ANDROID_HOME)
    env["ANDROID_SDK_ROOT"] = str(ANDROID_HOME)
    env["PATH"] = os.pathsep.join([sdk_bin, str(ANDROID_HOME / "platform-tools"), env.get("PATH", "")])
    info("[INFO] Accepting Android SDK licenses...")
    run([str(sdkmanager), f"--sdk_root={ANDROID_HOME}", "--licenses"],
        env=env, check=False, input_text="y\n" * 100)
    run([str(sdkmanager), f"--sdk_root={ANDROID_HOME}", "platform-tools",
         "platforms;android-35", "build-tools;35.0.0", "ndk;27.0.12077973"], env=env)

def bootstrap_environment(base_env: dict[str, str] | None = None) -> dict[str, str]:
    env = dict(base_env or os.environ)
    if sys.platform == "linux" and (
        env.get("ANDROID_ROOT") or "com.termux" in env.get("PREFIX", "")
    ):
        raise RuntimeError(
            "Toolchain setup harus berjalan di runtime Google Colab, bukan Termux. "
            "Jalankan bootstrap ini langsung dari notebook/runtime Google Colab. Wrapper Termux/Colab CLI sudah dipensiunkan dan tidak didukung."
        )
    ensure_java17(env)
    ensure_flutter(env)
    ensure_android_sdk(env)
    flutter = shutil.which("flutter", path=env.get("PATH"))
    if not flutter:
        raise RuntimeError("Flutter tidak tersedia setelah bootstrap.")
    run([flutter, "config", "--no-analytics", "--android-sdk", str(ANDROID_HOME)], env=env)
    run([flutter, "doctor", "--android-licenses"], env=env, check=False, input_text="y\n" * 100)
    git = shutil.which("git", path=env.get("PATH"))
    if git and FLUTTER_HOME.is_dir():
        run([git, "config", "--global", "--add", "safe.directory", str(FLUTTER_HOME.resolve())], env=env, check=False)
    info("[OK] Flutter dan Android SDK siap digunakan.")
    run([flutter, "--version"], env=env)
    return env

def main() -> int:
    if sys.platform == "linux" and (
        os.environ.get("ANDROID_ROOT")
        or "com.termux" in os.environ.get("PREFIX", "")
    ):
        info(
            "[ERROR] Script ini adalah bootstrap toolchain untuk runtime Google Colab, bukan Termux. "
            "Wrapper Termux/Colab CLI sudah dipensiunkan. Jalankan bootstrap langsung dari notebook/runtime Google Colab."
        )
        return 2
    if not Path("/content").is_dir() and not os.environ.get("COLAB_RELEASE_TAG"):
        info(
            "[ERROR] Runtime Colab/Linux tidak terdeteksi. "
            "Jalankan setup ini dari notebook Google Colab, bukan Termux."
        )
        return 2
    bootstrap_environment()
    return 0

if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except subprocess.CalledProcessError as error:
        info(f"[ERROR] Perintah gagal (exit {error.returncode}): {error.cmd}")
        raise SystemExit(error.returncode or 1)
    except Exception as error:
        info(f"[ERROR] {error}")
        raise SystemExit(1)
