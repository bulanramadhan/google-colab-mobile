#!/usr/bin/env python3
"""Termux launcher for the existing Google Colab CLI workflow.

Python port of colab-manager.sh. Keeps using the installed colab command,
including colab exec. No standalone OAuth or replacement runtime client.
"""
from __future__ import annotations
import argparse, base64, json, os, shlex, shutil, subprocess, sys, tarfile, tempfile
from pathlib import Path

SESSION_NAME = os.environ.get("COLAB_SESSION_NAME", "google-colab-manager")
MAX_ARCHIVE_MB = int(os.environ.get("COLAB_MAX_UPLOAD_MB", "32"))
PROJECT_ROOT = Path(__file__).resolve().parent.parent
TEMP_ROOT = Path(os.environ.get("TMPDIR", tempfile.gettempdir()))

def info(message): print(message, flush=True)
def run(command, check=True, capture=False):
    info("[RUN] " + shlex.join(command))
    return subprocess.run(command, check=check, text=True,
        stdout=subprocess.PIPE if capture else None,
        stderr=subprocess.STDOUT if capture else None)

def require_commands():
    missing = [x for x in ("colab", "python", "tar", "base64") if shutil.which(x) is None]
    if missing:
        raise RuntimeError("Perintah belum tersedia: " + ", ".join(missing) +
            "\nPasang dan autentikasi Google Colab CLI terlebih dahulu (colab --help).")

def session_exists():
    return subprocess.run(["colab", "status", "-s", SESSION_NAME],
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).returncode == 0

def ensure_session():
    if session_exists():
        info(f"[OK] Session '{SESSION_NAME}' tersedia.")
        return True
    info(f"[INFO] Session '{SESSION_NAME}' belum tersedia.")
    if input("Buat session baru sekarang? [Y/n]: ").strip().lower() in {"n", "no"}:
        return False
    run(["colab", "new", "-s", SESSION_NAME])
    return True

def remote_exec(script):
    command = ["colab", "exec", "-s", SESSION_NAME, "-f", str(script), "--timeout", "0"]
    info("[RUN] " + shlex.join(command))
    process = subprocess.Popen(
        command, text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, bufsize=1
    )
    lines = []
    if process.stdout is not None:
        for line in process.stdout:
            print(line, end="", flush=True)
            lines.append(line)
    return_code = process.wait()
    output = "".join(lines)
    marker = "COLAB_MANAGER_REMOTE_EXIT_CODE="
    remote_codes = [
        line[len(marker):].strip()
        for line in output.splitlines()
        if line.startswith(marker)
    ]
    if return_code:
        raise subprocess.CalledProcessError(return_code, command, output=output)
    if remote_codes:
        try:
            remote_code = int(remote_codes[-1])
        except ValueError as error:
            raise RuntimeError("Kode keluar remote tidak valid: " + remote_codes[-1]) from error
        if remote_code:
            raise subprocess.CalledProcessError(remote_code, command, output=output)

def check_drive():
    with tempfile.TemporaryDirectory(prefix="colab-manager-", dir=TEMP_ROOT) as tmp:
        probe = Path(tmp) / "check_drive.py"
        probe.write_text(
            "import os\np='/content/drive'\n"
            "print('DRIVE_MOUNTED=' + ('1' if os.path.ismount(p) else '0'), flush=True)\n"
            "print('DRIVE_MYDRIVE=' + ('1' if os.path.isdir(p+'/MyDrive') else '0'), flush=True)\n",
            encoding="utf-8")
        result = subprocess.run(["colab", "exec", "-s", SESSION_NAME, "-f", str(probe), "--timeout", "0"],
            text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        print(result.stdout or "", end="")
        return result.returncode == 0 and "DRIVE_MOUNTED=1" in result.stdout and "DRIVE_MYDRIVE=1" in result.stdout

def mount_drive():
    if not ensure_session(): return False
    info("[INFO] Memeriksa Google Drive pada runtime...")
    if check_drive():
        info("[OK] Google Drive sudah ter-mount.")
        return True
    info("[INFO] Google Drive belum ter-mount. Ikuti instruksi autentikasi dari Colab CLI.")
    run(["colab", "drivemount", "-s", SESSION_NAME])
    info("[INFO] Memverifikasi hasil mount...")
    if not check_drive(): raise RuntimeError("Google Drive belum berhasil diverifikasi.")
    info("[OK] Google Drive berhasil ter-mount.")
    return True

def archive_project(source, archive_path):
    root = source.parent
    for candidate in source.parents:
        if (candidate / "pubspec.yaml").is_file() and (candidate / "android").is_dir():
            root = candidate; break
        if (candidate / ".git").exists():
            root = candidate; break
    relative = source.relative_to(root).as_posix()
    skip_dirs = {".git",".venv","venv","__pycache__",".cache",".pytest_cache",
        ".mypy_cache",".ruff_cache","node_modules","site-packages","outputs","output",
        "downloads","weights","checkpoints",".dart_tool",".idea",".gradle","build","dist"}
    skip_names = {"local.properties","key.properties"}
    skip_suffixes = {".pyc",".pyo",".mp4",".mkv",".webm",".mov",".avi",".pt",".pth",
        ".ckpt",".safetensors",".onnx",".engine",".jks",".keystore"}
    with tarfile.open(archive_path, "w:gz") as tar:
        for current, dirs, files in os.walk(root):
            dirs[:] = sorted(d for d in dirs if d not in skip_dirs and not d.startswith(".colab-manager"))
            for name in sorted(files):
                path = Path(current) / name
                if name in skip_names or path.suffix.lower() in skip_suffixes or path.is_symlink(): continue
                try:
                    if path.stat().st_size > 100 * 1024 * 1024:
                        info(f"[SKIP] File besar: {path.relative_to(root)}"); continue
                except OSError: continue
                tar.add(path, arcname=str(Path(root.name) / path.relative_to(root)), recursive=False)
    expected = f"{root.name}/{relative}"
    with tarfile.open(archive_path, "r:gz") as tar:
        if expected not in tar.getnames(): raise RuntimeError(f"File utama tidak masuk arsip: {expected}")
    info(f"[INFO] Root proyek: {root}")
    info(f"[INFO] File target: {relative}")
    info(f"[OK] Paket proyek dibuat: {archive_path.stat().st_size} bytes")
    return f"{root.name}/{relative}"

def make_runner(archive, relative, extension, args, runner):
    payload = base64.b64encode(archive.read_bytes()).decode("ascii")
    if not relative or relative.startswith("/") or ".." in relative.split("/"):
        raise RuntimeError(f"Path target remote tidak valid: {relative!r}")
    code = f'''import base64, io, os, runpy, subprocess, sys, tarfile
PAYLOAD = {payload!r}
ROOT = "/content/colab-manager-jobs"
SCRIPT_ARGS = {args!r}
os.makedirs(ROOT, exist_ok=True)
archive = tarfile.open(fileobj=io.BytesIO(base64.b64decode(PAYLOAD)), mode="r:gz")
members = archive.getmembers()
for member in members:
    if os.path.isabs(member.name) or ".." in member.name.split("/") or member.issym() or member.islnk():
        raise RuntimeError("Unsafe archive member: " + member.name)
archive.extractall(ROOT, members=members, filter="data")
target = os.path.abspath(os.path.join(ROOT, {relative!r}))
if not os.path.isfile(target): raise FileNotFoundError(target)
os.chdir(os.path.dirname(target))
sys.path.insert(0, os.path.dirname(target))
print("[REMOTE] File target:", target, flush=True)
print("[REMOTE] Folder kerja:", os.getcwd(), flush=True)
'''
    if extension == "py":
        code += '''print("[REMOTE] Menjalankan Python script sebagai subprocess...", flush=True)
process = subprocess.Popen([sys.executable, target] + SCRIPT_ARGS, env=os.environ.copy(),
    stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, bufsize=1)
for line in process.stdout: print(line, end="", flush=True)
code = process.wait()
print("[REMOTE] Python exit code:", code, flush=True)
print("COLAB_MANAGER_REMOTE_EXIT_CODE=" + str(code), flush=True)
'''
    else:
        code += '''print("[REMOTE] Menjalankan Bash script sebagai subprocess...", flush=True)
process = subprocess.Popen(["bash", target] + SCRIPT_ARGS, env=os.environ.copy(),
    stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, bufsize=1)
for line in process.stdout: print(line, end="", flush=True)
code = process.wait()
print("[REMOTE] Bash exit code:", code, flush=True)
print("COLAB_MANAGER_REMOTE_EXIT_CODE=" + str(code), flush=True)
'''
    runner.write_text(code, encoding="utf-8")

def execute_file(file_path=None, file_args=None):
    if not ensure_session(): return False
    if not file_path: file_path = input("Path file Python/Shell di Termux: ").strip()
    source = Path(file_path).expanduser().resolve()
    if not source.is_file(): raise FileNotFoundError(f"File tidak ditemukan: {source}")
    extension = source.suffix.lower().lstrip(".")
    if extension not in {"py","sh"}: raise RuntimeError("Hanya file .py dan .sh yang didukung.")
    if not mount_drive(): return False
    with tempfile.TemporaryDirectory(prefix="colab-manager-run-", dir=TEMP_ROOT) as tmp:
        folder = Path(tmp); archive = folder / "project.tar.gz"; runner = folder / "remote_runner.py"
        info("[INFO] Mengemas script dan file pendukung...")
        relative = archive_project(source, archive)
        size_mb = (archive.stat().st_size + 1048575) // 1048576
        if size_mb > MAX_ARCHIVE_MB:
            raise RuntimeError(f"Paket proyek {size_mb} MB melebihi batas {MAX_ARCHIVE_MB} MB. "
                "Naikkan COLAB_MAX_UPLOAD_MB atau pindahkan file besar ke Google Drive.")
        make_runner(archive, relative, extension, file_args or [], runner)
        info(f"[INFO] Mengirim paket ({size_mb} MB), lalu menjalankan file di runtime Colab...")
        remote_exec(runner)
    return True

def debug_execution():
    with tempfile.TemporaryDirectory(prefix="colab-manager-debug-", dir=TEMP_ROOT) as tmp:
        folder = Path(tmp); (folder / "config").mkdir()
        (folder / "config/default.json").write_text(json.dumps(
            {"debug_fixture": True, "purpose": "verify remote file execution"}), encoding="utf-8")
        probe = folder / "debug_probe.py"
        probe.write_text(
            "import json, sys\nfrom pathlib import Path\n"
            "p=Path(__file__).resolve(); c=p.parent/'config/default.json'\n"
            "assert p.is_file() and c.is_file()\n"
            "assert json.loads(c.read_text())['debug_fixture'] is True\n"
            "print('DEBUG_PYTHON_VERSION='+sys.version.split()[0], flush=True)\n"
            "print('DEBUG_FILE='+str(p), flush=True)\n"
            "print('DEBUG_CONFIG=OK', flush=True)\n"
            "print('COLAB_MANAGER_DEBUG=PASS', flush=True)\n", encoding="utf-8")
        info("[INFO] Menjalankan probe sementara; tidak menjalankan file pengguna.")
        if not execute_file(str(probe)): raise RuntimeError("Uji eksekusi dibatalkan atau gagal.")
        info("[OK] Uji eksekusi file remote selesai.")

def menu():
    global SESSION_NAME
    while True:
        os.system("clear")
        print("="*60 + "\n             GOOGLE COLAB MANAGER\n" + "="*60)
        print(f"Session aktif: {SESSION_NAME}\nProject      : {PROJECT_ROOT}\n" + "="*60)
        print("  1. Periksa status session\n  2. Buat session Colab\n"
              "  3. Periksa / mount Google Drive\n  4. Jalankan file Python atau Shell di Colab\n"
              "  5. Ganti nama session aktif\n  6. Hentikan session\n"
              "  7. Bantuan perintah Colab\n  8. Debug / uji eksekusi\n  0. Keluar")
        choice = input("\nPilih menu [0-8]: ").strip()
        try:
            if choice == "1":
                if session_exists():
                    info(f"[OK] Session '{SESSION_NAME}' terdeteksi.")
                    run(["colab","status","-s",SESSION_NAME], check=False)
                else: info("[INFO] Session tidak ditemukan atau tidak aktif.")
            elif choice == "2":
                if session_exists(): info(f"[OK] Session '{SESSION_NAME}' sudah tersedia.")
                else: run(["colab","new","-s",SESSION_NAME])
            elif choice == "3": mount_drive()
            elif choice == "4": execute_file()
            elif choice == "5":
                value = input("Nama session baru: ").strip()
                if value: SESSION_NAME = value
            elif choice == "6":
                if session_exists() and input(f"Yakin menghentikan '{SESSION_NAME}'? [y/N]: ").strip().lower() in {"y","yes"}:
                    run(["colab","stop","-s",SESSION_NAME])
            elif choice == "7":
                run(["colab","--help"],check=False)
                run(["colab","status","--help"],check=False)
                run(["colab","exec","--help"],check=False)
            elif choice == "8": debug_execution()
            elif choice == "0": return
            else: info("[ERROR] Pilihan tidak valid.")
        except (RuntimeError, OSError, subprocess.CalledProcessError) as exc:
            info(f"[ERROR] {exc}")
        input("\nTekan Enter untuk kembali ke menu...")

def main():
    info("[ERROR] scripts/colab_manager.py is retired and unsupported. Do not use colab exec or wrapper-based execution.")
    return 2

    parser = argparse.ArgumentParser(description="RETIRED: unsupported Termux Colab CLI wrapper.")
    parser.add_argument("file", nargs="?", help="Local .py or .sh file to execute on Colab")
    parser.add_argument("args", nargs=argparse.REMAINDER, help="Arguments passed to remote file")
    options = parser.parse_args()
    require_commands()
    if options.file: execute_file(options.file, options.args)
    else: menu()

if __name__ == "__main__":
    try: main()
    except KeyboardInterrupt:
        print("\n[INFO] Dibatalkan.", file=sys.stderr); raise SystemExit(130)
    except Exception as error:
        print(f"[ERROR] {error}", file=sys.stderr); raise SystemExit(1)
