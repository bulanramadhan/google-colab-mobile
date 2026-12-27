#!/data/data/com.termux/files/usr/bin/bash
set -Eeuo pipefail

# Google Colab Manager - Termux CLI
# This is an optional companion to the standalone Android application.

SESSION_NAME="${COLAB_SESSION_NAME:-google-colab-manager}"
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"
TMP_DIR=""
MAX_ARCHIVE_MB="${COLAB_MAX_UPLOAD_MB:-32}"
DEFAULT_REMOTE_DIR="/content/drive/MyDrive"

cleanup() {
  if [[ -n "${TMP_DIR:-}" && -d "$TMP_DIR" ]]; then
    rm -rf "$TMP_DIR"
  fi
}
trap cleanup EXIT

run_visible() {
  if command -v script >/dev/null 2>&1; then
    local command_line
    printf -v command_line '%q ' "$@"
    script -q -e -c "$command_line" /dev/null
  else
    "$@"
  fi
}

pause() {
  echo
  read -r -p "Tekan Enter untuk kembali ke menu..." _
}

require_commands() {
  local missing=() name
  for name in colab python tar base64; do
    command -v "$name" >/dev/null 2>&1 || missing+=("$name")
  done
  if (("${#missing[@]}" > 0)); then
    echo "[ERROR] Perintah belum tersedia: ${missing[*]}"
    echo "[INFO] Pasang dan autentikasi Google Colab CLI terlebih dahulu."
    echo "[INFO] Contoh pemeriksaan: colab --help"
    exit 1
  fi
}

header() {
  clear 2>/dev/null || true
  echo "============================================================"
  echo "                 GOOGLE COLAB MANAGER"
  echo "============================================================"
  echo "Session aktif: $SESSION_NAME"
  echo "Project      : $PROJECT_ROOT"
  echo "============================================================"
}

session_exists() {
  colab status -s "$SESSION_NAME" >/dev/null 2>&1
}

ensure_session() {
  if session_exists; then
    echo "[OK] Session '$SESSION_NAME' tersedia."
    return 0
  fi
  echo "[INFO] Session '$SESSION_NAME' belum tersedia."
  read -r -p "Buat session baru sekarang? [Y/n]: " answer
  case "${answer,,}" in
    n|no) return 1 ;;
  esac
  run_visible colab new -s "$SESSION_NAME"
}

check_drive() {
  if [[ -n "${TMP_DIR:-}" && -d "$TMP_DIR" ]]; then rm -rf "$TMP_DIR"; fi
  TMP_DIR="$(mktemp -d "${TMPDIR:-$PREFIX/tmp}/colab-manager.XXXXXX")"
  local check_file="$TMP_DIR/check_drive.py"
  local output_file="$TMP_DIR/output.txt"
  cat > "$check_file" <<'PY'
import os
path = "/content/drive"
print("DRIVE_MOUNTED=" + ("1" if os.path.ismount(path) else "0"), flush=True)
print("DRIVE_MYDRIVE=" + ("1" if os.path.isdir(path + "/MyDrive") else "0"), flush=True)
PY
  if ! colab exec -s "$SESSION_NAME" -f "$check_file" >"$output_file" 2>&1; then
    cat "$output_file"
    return 2
  fi
  cat "$output_file"
  grep -q "DRIVE_MOUNTED=1" "$output_file" && grep -q "DRIVE_MYDRIVE=1" "$output_file"
}

mount_drive() {
  ensure_session || return 1
  echo "[INFO] Memeriksa Google Drive pada runtime..."
  if check_drive; then
    echo "[OK] Google Drive sudah ter-mount. Tidak perlu mount ulang."
    return 0
  else
    local status=$?
    if ((status == 2)); then
      echo "[ERROR] Gagal memeriksa Google Drive."
      return 1
    fi
  fi

  echo "[INFO] Google Drive belum ter-mount."
  echo "[INFO] Ikuti instruksi/link autentikasi yang ditampilkan."
  run_visible colab drivemount -s "$SESSION_NAME"

  echo "[INFO] Memverifikasi hasil mount..."
  if check_drive; then
    echo "[OK] Google Drive berhasil ter-mount."
  else
    echo "[ERROR] Google Drive belum terverifikasi."
    return 1
  fi
}

create_session() {
  if session_exists; then
    echo "[OK] Session '$SESSION_NAME' sudah tersedia."
  else
    run_visible colab new -s "$SESSION_NAME"
  fi
}

show_status() {
  if session_exists; then
    echo "[OK] Session '$SESSION_NAME' terdeteksi."
    colab status -s "$SESSION_NAME" || true
  else
    echo "[INFO] Session '$SESSION_NAME' tidak ditemukan atau tidak aktif."
  fi
}

execute_file() {
  ensure_session || return 1
  local file_path="${1:-}"
  if (($# > 0)); then shift; fi
  local -a file_args=("$@")
  if [[ -z "$file_path" ]]; then
    echo
    read -r -p "Path file Python/Shell di Termux: " file_path
  fi
  [[ -n "$file_path" ]] || { echo "[ERROR] Path tidak boleh kosong."; return 1; }
  file_path="${file_path/#\~/$HOME}"
  [[ -f "$file_path" ]] || { echo "[ERROR] File tidak ditemukan: $file_path"; return 1; }
  case "${file_path##*.}" in py|sh) ;; *) echo "[ERROR] Hanya file .py dan .sh yang didukung."; return 1 ;; esac

  # Otomatis cek/mount Drive, paketkan folder proyek, lalu jalankan file remote.
  mount_drive || return 1
  [[ -n "${TMP_DIR:-}" && -d "$TMP_DIR" ]] && rm -rf "$TMP_DIR"
  TMP_DIR="$(mktemp -d "${TMPDIR:-$PREFIX/tmp}/colab-manager-run.XXXXXX")"
  local archive="$TMP_DIR/project.tar.gz" runner="$TMP_DIR/remote_runner.py" encoded="$TMP_DIR/project.b64"
  local size_mb
  echo "[INFO] Mengemas script dan file pendukung..."
  local target_relative="$TMP_DIR/target-relative.txt"
  python - "$file_path" "$archive" "$target_relative" <<'PY'
import os, sys, tarfile
from pathlib import Path
source = Path(sys.argv[1]).resolve()
archive = Path(sys.argv[2])
target_file = Path(sys.argv[3])
root = source.parent
for candidate in source.parents:
    if (candidate / "pubspec.yaml").is_file() and (candidate / "android").is_dir():
        root = candidate
        break
    if (candidate / ".git").exists():
        root = candidate
        break
relative = source.relative_to(root).as_posix()
target_file.write_text(f"{root.name}/{relative}", encoding="utf-8")
skip_dirs = {
    ".git", ".venv", "venv", "__pycache__", ".cache", ".pytest_cache",
    ".mypy_cache", ".ruff_cache", "node_modules", "site-packages",
    "outputs", "output", "downloads", "models", "weights", "checkpoints",
    ".dart_tool", ".idea", ".gradle", "build", "dist"
}
skip_names = {"local.properties", "key.properties"}
skip_suffixes = {
    ".pyc", ".pyo", ".mp4", ".mkv", ".webm", ".mov", ".avi",
    ".pt", ".pth", ".ckpt", ".safetensors", ".onnx", ".engine",
    ".jks", ".keystore"
}
with tarfile.open(archive, "w:gz") as tar:
    for current, dirs, files in os.walk(root):
        dirs[:] = sorted(d for d in dirs if d not in skip_dirs and not d.startswith(".colab-manager"))
        for name in sorted(files):
            path = Path(current) / name
            if name in skip_names or path.suffix.lower() in skip_suffixes or path.is_symlink():
                continue
            try:
                if path.stat().st_size > 100 * 1024 * 1024:
                    print(f"[SKIP] File besar: {path.relative_to(root)}")
                    continue
            except OSError:
                continue
            tar.add(path, arcname=str(Path(root.name) / path.relative_to(root)), recursive=False)
expected = f"{root.name}/{relative}"
with tarfile.open(archive, "r:gz") as tar:
    if expected not in tar.getnames():
        raise SystemExit(f"File utama tidak masuk arsip: {expected}")
print(f"[INFO] Root proyek: {root}")
print(f"[INFO] File target: {relative}")
print(f"[OK] Paket proyek dibuat: {archive.stat().st_size} bytes")
PY
  size_mb="$(python -c 'import os,sys; print((os.path.getsize(sys.argv[1])+1048575)//1048576)' "$archive")"
  if ((size_mb > MAX_ARCHIVE_MB)); then
    echo "[ERROR] Paket proyek $size_mb MB melebihi batas $MAX_ARCHIVE_MB MB."
    echo "[INFO] Naikkan COLAB_MAX_UPLOAD_MB atau pindahkan model/video besar ke Google Drive."
    return 1
  fi
  base64 "$archive" | tr -d '\n' > "$encoded"
  python - "$encoded" "$runner" "$target_relative" "${file_path##*.}" "${file_args[@]}" <<'PY'
import json, sys
payload = open(sys.argv[1], encoding="ascii").read()
relative = open(sys.argv[3], encoding="utf-8").read().strip()
if not relative or relative.startswith("/") or ".." in relative.split("/"):
    raise SystemExit(f"Invalid remote target path: {relative!r}")
extension = sys.argv[4]
script_args = sys.argv[5:]
with open(sys.argv[2], "w", encoding="utf-8") as f:
    f.write("import base64, io, os, runpy, subprocess, sys, tarfile\n")
    f.write("PAYLOAD = " + repr(payload) + "\n")
    f.write("ROOT = '/content/colab-manager-jobs'\n")
    f.write("SCRIPT_ARGS = " + repr(script_args) + "\n")
    f.write("os.makedirs(ROOT, exist_ok=True)\n")
    f.write("archive = tarfile.open(fileobj=io.BytesIO(base64.b64decode(PAYLOAD)), mode='r:gz')\n")
    f.write("members = archive.getmembers()\n")
    f.write("for member in members:\n")
    f.write("    if os.path.isabs(member.name) or '..' in member.name.split('/') or member.issym() or member.islnk(): raise RuntimeError('Unsafe archive member: ' + member.name)\n")
    f.write("archive.extractall(ROOT, members=members, filter='data')\n")
    f.write("target = os.path.abspath(os.path.join(ROOT, " + repr(relative) + "))\n")
    f.write("if not os.path.isfile(target): raise FileNotFoundError(target)\n")
    f.write("os.chdir(os.path.dirname(target))\n")
    f.write("sys.path.insert(0, os.path.dirname(target))\n")
    f.write("print('[REMOTE] File target:', target, flush=True)\n")
    f.write("print('[REMOTE] Folder kerja:', os.getcwd(), flush=True)\n")
    if extension == "py":
        f.write("sys.argv = [target] + SCRIPT_ARGS\n")
        f.write("runpy.run_path(target, run_name='__main__')\n")
    else:
        f.write("print('[REMOTE] Menjalankan Bash script sebagai subprocess (kernel tetap hidup)...', flush=True)\n")
        f.write("process = subprocess.Popen(['bash', target] + SCRIPT_ARGS, env=os.environ.copy(), stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, bufsize=1)\\n")
        f.write("for output_line in process.stdout: print(output_line, end='', flush=True)\\n")
        f.write("return_code = process.wait()\\n")
        f.write("print('[REMOTE] Bash exit code:', return_code, flush=True)\\n")
        f.write("if return_code != 0: raise SystemExit(return_code)\\n")
PY
  echo "[INFO] Mengirim paket ($size_mb MB), lalu menjalankan sebagai file sungguhan..."
  run_visible colab exec -s "$SESSION_NAME" -f "$runner" --timeout 0
}


debug_execution() {
  ensure_session || return 1
  local fixture_dir
  fixture_dir="$(mktemp -d "${TMPDIR:-$PREFIX/tmp}/colab-manager-debug.XXXXXX")"
  mkdir -p "$fixture_dir/config"
  cat > "$fixture_dir/config/default.json" <<'JSON'
{"debug_fixture": true, "purpose": "verify real remote file execution"}
JSON
  cat > "$fixture_dir/debug_probe.py" <<'PY'
import json
from pathlib import Path
import sys

script_path = Path(__file__).resolve()
config_path = script_path.parent / "config" / "default.json"
assert script_path.is_file(), f"__file__ is invalid: {__file__!r}"
assert config_path.is_file(), f"Missing sibling config: {config_path}"
config = json.loads(config_path.read_text(encoding="utf-8"))
assert config.get("debug_fixture") is True, config
print("DEBUG_PYTHON_VERSION=" + sys.version.split()[0], flush=True)
print("DEBUG_FILE=" + str(script_path), flush=True)
print("DEBUG_CONFIG=OK", flush=True)
print("DEBUG_CWD=" + str(Path.cwd()), flush=True)
print("COLAB_MANAGER_DEBUG=PASS", flush=True)
PY
  echo "[INFO] Menjalankan probe sementara. Tidak ada script pengguna yang dijalankan."
  local result=0
  if execute_file "$fixture_dir/debug_probe.py"; then
    echo "[OK] Uji eksekusi file remote berhasil."
  else
    result=$?
    echo "[ERROR] Uji eksekusi gagal (exit $result)."
  fi
  rm -rf "$fixture_dir"
  return "$result"
}

change_session() {
  echo
  read -r -p "Nama session baru: " new_name
  [[ -n "$new_name" ]] || { echo "[ERROR] Nama session kosong."; return 1; }
  SESSION_NAME="$new_name"
  echo "[OK] Session yang dipilih: $SESSION_NAME"
}

stop_session() {
  if ! session_exists; then
    echo "[INFO] Session tidak aktif/tidak ditemukan."
    return 0
  fi
  echo "[PERINGATAN] Menghentikan runtime dapat memutus semua proses yang berjalan."
  read -r -p "Yakin menghentikan '$SESSION_NAME'? [y/N]: " answer
  case "${answer,,}" in
    y|yes) run_visible colab stop -s "$SESSION_NAME" ;;
    *) echo "[INFO] Dibatalkan." ;;
  esac
}

show_help() {
  colab --help
  echo
  colab status --help 2>/dev/null || true
  echo
  colab exec --help 2>/dev/null || true
}

main() {
  require_commands
  if (($# > 0)); then
    execute_file "$@"
    return $?
  fi
  while true; do
    header
    cat <<'MENU'
  1. Periksa status session
  2. Buat session Colab
  3. Periksa / mount Google Drive
  4. Jalankan file Python atau Shell di Colab
  5. Ganti nama session aktif
  6. Hentikan session
  7. Bantuan perintah Colab
  8. Debug / uji eksekusi (tanpa menjalankan file pengguna)
  0. Keluar
MENU
    echo
    read -r -p "Pilih menu [0-8]: " choice
    echo
    case "$choice" in
      1) show_status || true; pause ;;
      2) create_session || true; pause ;;
      3) mount_drive || true; pause ;;
      4) execute_file || true; pause ;;
      5) change_session || true; pause ;;
      6) stop_session || true; pause ;;
      7) show_help || true; pause ;;
      8) debug_execution || true; pause ;;
      0) echo "[INFO] Keluar."; break ;;
      *) echo "[ERROR] Pilihan tidak valid."; pause ;;
    esac
  done
}

main "$@"
