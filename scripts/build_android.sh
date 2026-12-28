#!/usr/bin/env bash
set -Eeuo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
MODE="${1:-debug}"
# Public OAuth Web client ID. Override only when building against another
# Google Cloud project; this value is not a client secret.
GOOGLE_SERVER_CLIENT_ID="${GOOGLE_SERVER_CLIENT_ID:-447491041204-7rjftjddm6ej2t5apcuat5neh8n93ooa.apps.googleusercontent.com}"

case "$MODE" in
  debug|release) ;;
  *)
    echo "Usage: $0 [debug|release]" >&2
    exit 2
    ;;
esac

cd "$ROOT"

if ! command -v flutter >/dev/null 2>&1; then
  echo "[INFO] Flutter belum tersedia. Menyiapkan toolchain Colab..."
  # This script is primarily intended for a fresh Google Colab Linux runtime.
  # Existing local Flutter installations are left untouched.
  if [[ -f "$ROOT/scripts/setup_colab_android.sh" ]]; then
    # shellcheck source=scripts/setup_colab_android.sh
    source "$ROOT/scripts/setup_colab_android.sh"
  fi
fi

if ! command -v flutter >/dev/null 2>&1; then
  echo "[ERROR] Flutter SDK tetap tidak tersedia setelah bootstrap." >&2
  exit 1
fi

if [[ -z "$GOOGLE_SERVER_CLIENT_ID" ]]; then
  echo "[ERROR] Google OAuth Web client ID is missing." >&2
  exit 1
fi

if [[ "$MODE" == "release" && ! -f android/key.properties ]]; then
  echo "[ERROR] Release build requires android/key.properties. Copy android/key.properties.example and configure your private keystore." >&2
  exit 1
fi

# Create a dedicated, persistent debug keystore for this app. The key is
# generated once in Drive and reused for every subsequent debug build.
if [[ "$MODE" == "debug" ]]; then
  ANDROID_USER_HOME="${ANDROID_USER_HOME:-$HOME/.android}"
  LOCAL_DEBUG_KEYSTORE="$ANDROID_USER_HOME/debug.keystore"
  DRIVE_KEYSTORE_DIR="/content/drive/MyDrive/colab-projects/google-colab-mobile/keystore"
  DRIVE_DEBUG_KEYSTORE="$DRIVE_KEYSTORE_DIR/debug.keystore"

  if [[ ! -d "/content/drive/MyDrive" ]]; then
    echo "[ERROR] Google Drive belum ter-mount; keystore harus disimpan permanen di Drive." >&2
    exit 1
  fi
  mkdir -p "$ANDROID_USER_HOME" "$DRIVE_KEYSTORE_DIR"

  KEYSTORE_VERSION_MARKER="$DRIVE_KEYSTORE_DIR/.googlecolabmanager-debug-keystore-v1"
  if [[ -f "$DRIVE_DEBUG_KEYSTORE" ]]; then
    # Never rotate an existing signing identity just because a marker is absent.
    echo "[INFO] Keystore sudah ada; memakai keystore yang sama tanpa membuat yang baru."
  elif [[ -f "$KEYSTORE_VERSION_MARKER" ]]; then
    echo "[ERROR] Marker keystore ditemukan tetapi file debug.keystore hilang." >&2
    echo "[ERROR] Build dihentikan agar signing identity tidak berubah diam-diam." >&2
    exit 1
  else
    echo "[INFO] Belum ada keystore; membuat keystore pertama kali..."
    TEMP_KEYSTORE="$DRIVE_KEYSTORE_DIR/debug.keystore.new"
    rm -f "$TEMP_KEYSTORE"
    keytool -genkeypair -v \
      -keystore "$TEMP_KEYSTORE" \
      -storepass android \
      -alias androiddebugkey \
      -keypass android \
      -keyalg RSA -keysize 2048 -validity 10000 \
      -dname "CN=GoogleColabManager, OU=Android, O=bulanramadhan, L=Unknown, ST=Unknown, C=ID"
    mv -f "$TEMP_KEYSTORE" "$DRIVE_DEBUG_KEYSTORE"
  fi

  install -m 600 "$DRIVE_DEBUG_KEYSTORE" "$LOCAL_DEBUG_KEYSTORE"
  DEBUG_CERT_INFO="$(keytool -list -v -keystore "$LOCAL_DEBUG_KEYSTORE" \
    -storepass android -alias androiddebugkey 2>&1)"
  if ! grep -q "SHA1:" <<< "$DEBUG_CERT_INFO"; then
    echo "[ERROR] Keystore yang tersimpan tidak dapat diverifikasi." >&2
    echo "$DEBUG_CERT_INFO" >&2
    exit 1
  fi
  # Write the marker only after the existing/generated key has been verified.
  if [[ ! -f "$KEYSTORE_VERSION_MARKER" ]]; then
    printf 'GoogleColabManager debug keystore v1\\n' > "$KEYSTORE_VERSION_MARKER"
  fi
  echo "[INFO] Keystore utama berhasil diverifikasi sebelum build."
fi

# Generate only the Gradle wrapper files from a temporary Flutter scaffold.
# This avoids overwriting the app's checked-in Android configuration.
if [[ ! -f android/gradle/wrapper/gradle-wrapper.jar || ! -f android/gradlew ]]; then
  echo "[INFO] Generating Gradle wrapper from Flutter templates..."
  TMP_DIR="$(mktemp -d)"
  trap 'rm -rf "$TMP_DIR"' EXIT
  flutter create \
    --platforms=android \
    --org com.bulanramadhan \
    --project-name wrapper_seed \
    "$TMP_DIR/wrapper_seed" >/dev/null
  install -D -m 755 "$TMP_DIR/wrapper_seed/android/gradlew" android/gradlew
  install -D -m 644 "$TMP_DIR/wrapper_seed/android/gradle/wrapper/gradle-wrapper.jar" android/gradle/wrapper/gradle-wrapper.jar
  chmod +x android/gradlew
  rm -rf "$TMP_DIR"
  trap - EXIT
fi

echo "[INFO] Flutter version:"
flutter --version

echo "[INFO] Resolving Dart/Flutter dependencies..."
flutter pub get

echo "[INFO] Running static analysis..."
flutter analyze

echo "[INFO] Running tests..."
flutter test

echo "[INFO] Building $MODE APK..."
flutter build apk "--$MODE" \
  --dart-define="GOOGLE_SERVER_CLIENT_ID=$GOOGLE_SERVER_CLIENT_ID"

VERSION="$(awk '$1 == "version:" { print $2; exit }' pubspec.yaml)"
mkdir -p dist
OUTPUT="dist/GoogleColabManager-${VERSION}-${MODE}.apk"
cp "build/app/outputs/flutter-apk/app-${MODE}.apk" "$OUTPUT"

echo
echo "[SUCCESS] APK created:"
echo "$OUTPUT"
sha256sum "$OUTPUT" | tee "$OUTPUT.sha256"

# Verify the certificate embedded in the APK matches the persistent keystore.
if [[ "$MODE" == "debug" ]]; then
  KEYSTORE_SHA1="$(keytool -list -v -keystore "$LOCAL_DEBUG_KEYSTORE" -storepass android -alias androiddebugkey | awk -F': ' '/SHA1:/{print $2; exit}')"
  KEYSTORE_SHA256="$(keytool -list -v -keystore "$LOCAL_DEBUG_KEYSTORE" -storepass android -alias androiddebugkey | awk -F': ' '/SHA256:/{print $2; exit}')"
  APKSIGNER="$(find "${ANDROID_SDK_ROOT:-${ANDROID_HOME:-/content/android-sdk}}/build-tools" -type f -name apksigner 2>/dev/null | sort -V | tail -n 1)"
  if [[ -z "$APKSIGNER" ]]; then
    echo "[ERROR] apksigner tidak ditemukan; sertifikat APK tidak dapat diverifikasi." >&2
    exit 1
  fi
  APK_CERT_INFO="$("$APKSIGNER" verify --print-certs "$OUTPUT" 2>&1)"
  APK_SHA1="$(awk -F': ' '/certificate SHA-1 digest:/{print toupper($2); exit}' <<< "$APK_CERT_INFO")"
  NORMALIZED_KEY_SHA1="$(tr -d ':' <<< "$KEYSTORE_SHA1" | tr '[:lower:]' '[:upper:]')"
  if [[ -z "$APK_SHA1" || "$APK_SHA1" != "$NORMALIZED_KEY_SHA1" ]]; then
    echo "[ERROR] SHA-1 sertifikat APK tidak cocok dengan keystore." >&2
    echo "$APK_CERT_INFO" >&2
    exit 1
  fi
  echo "[SUCCESS] Verifikasi sertifikat APK: cocok dengan keystore."
fi

# Copy the APK to Drive and verify the bytes actually persisted. Keep a
# timestamped snapshot as well, so users can distinguish a fresh build from
# an older file with the same versioned filename in Drive.
DRIVE_ARTIFACT_DIR="${COLAB_ARTIFACT_DIR:-/content/drive/MyDrive/colab-projects/google-colab-mobile/builds}"
if [[ -d "/content/drive/MyDrive" ]]; then
  mkdir -p "$DRIVE_ARTIFACT_DIR"
  APK_NAME="$(basename "$OUTPUT")"
  BUILD_STAMP="$(date -u +%Y%m%d-%H%M%S-UTC)"
  SNAPSHOT_NAME="${APK_NAME%.apk}-$BUILD_STAMP.apk"
  cp -f "$OUTPUT" "$DRIVE_ARTIFACT_DIR/$APK_NAME"
  cp -f "$OUTPUT.sha256" "$DRIVE_ARTIFACT_DIR/$APK_NAME.sha256"
  cp -f "$OUTPUT" "$DRIVE_ARTIFACT_DIR/$SNAPSHOT_NAME"
  sha256sum "$DRIVE_ARTIFACT_DIR/$APK_NAME" > "$DRIVE_ARTIFACT_DIR/$APK_NAME.sha256"
  sha256sum "$DRIVE_ARTIFACT_DIR/$SNAPSHOT_NAME" > "$DRIVE_ARTIFACT_DIR/$SNAPSHOT_NAME.sha256"

  LOCAL_SHA="$(sha256sum "$OUTPUT" | awk '{print $1}')"
  DRIVE_SHA="$(sha256sum "$DRIVE_ARTIFACT_DIR/$APK_NAME" | awk '{print $1}')"
  SNAPSHOT_SHA="$(sha256sum "$DRIVE_ARTIFACT_DIR/$SNAPSHOT_NAME" | awk '{print $1}')"
  if [[ "$LOCAL_SHA" != "$DRIVE_SHA" || "$LOCAL_SHA" != "$SNAPSHOT_SHA" ]]; then
    echo "[ERROR] Verifikasi salinan APK di Google Drive gagal." >&2
    echo "[ERROR] Lokal=$LOCAL_SHA Drive=$DRIVE_SHA Snapshot=$SNAPSHOT_SHA" >&2
    exit 1
  fi

  echo "[SUCCESS] APK Drive terverifikasi (SHA256 cocok):"
  echo "$DRIVE_ARTIFACT_DIR/$APK_NAME"
  echo "[SUCCESS] Salinan bertimestamp:"
  echo "$DRIVE_ARTIFACT_DIR/$SNAPSHOT_NAME"
  echo "[INFO] SHA256 Drive: $DRIVE_SHA"
  echo "[INFO] Waktu build UTC: $BUILD_STAMP"
else
  echo "[ERROR] Google Drive tidak ter-mount; APK hanya tersedia di dist/ runtime." >&2
  exit 1
fi

# Show the exact Android OAuth certificate fingerprint only after build and
# Drive artifact verification have completed successfully.
if [[ "$MODE" == "debug" ]]; then
  echo
  echo "============================================================"
  echo " GOOGLE CLOUD CONSOLE - ANDROID OAUTH CERTIFICATE"
  echo "============================================================"
  echo "Package name : com.bulanramadhan.googlecolabmanager"
  echo "SHA-1        : $KEYSTORE_SHA1"
  echo "SHA-256      : $KEYSTORE_SHA256"
  echo "Keystore     : $DRIVE_DEBUG_KEYSTORE"
  echo "Alias        : androiddebugkey"
  echo "Store pass   : android (debug key only)"
  echo "Key pass     : android (debug key only)"
  echo "============================================================"
  echo "[INFO] Masukkan Package name dan SHA-1 di Android OAuth Client."
  echo "[INFO] Jangan gunakan debug keystore ini untuk rilis produksi."
fi
