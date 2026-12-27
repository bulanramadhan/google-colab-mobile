#!/data/data/com.termux/files/usr/bin/bash
set -Eeuo pipefail

# Google Colab Manager - Termux CLI
# This is an optional companion to the standalone Android application.

SESSION_NAME="${COLAB_SESSION_NAME:-google-colab-manager}"
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"
TMP_DIR=""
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
  for name in colab python; do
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
  echo
  read -r -p "Path file Python/Shell di Termux: " file_path
  [[ -n "$file_path" ]] || { echo "[ERROR] Path tidak boleh kosong."; return 1; }
  file_path="${file_path/#\~/$HOME}"
  [[ -f "$file_path" ]] || { echo "[ERROR] File tidak ditemukan: $file_path"; return 1; }
  echo "[INFO] Menjalankan $file_path pada session '$SESSION_NAME'."
  run_visible colab exec -s "$SESSION_NAME" -f "$file_path" --timeout 0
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
  0. Keluar
MENU
    echo
    read -r -p "Pilih menu [0-7]: " choice
    echo
    case "$choice" in
      1) show_status || true; pause ;;
      2) create_session || true; pause ;;
      3) mount_drive || true; pause ;;
      4) execute_file || true; pause ;;
      5) change_session || true; pause ;;
      6) stop_session || true; pause ;;
      7) show_help || true; pause ;;
      0) echo "[INFO] Keluar."; break ;;
      *) echo "[ERROR] Pilihan tidak valid."; pause ;;
    esac
  done
}

main "$@"
