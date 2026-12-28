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

# Google Sign-In Android OAuth validation depends on the exact SHA-1 of the
# APK signing certificate. Both Android projects share the original keystore
# created by google-colab-manager; never silently generate a different key.
if [[ "$MODE" == "debug" ]]; then
  ANDROID_USER_HOME="${ANDROID_USER_HOME:-$HOME/.android}"
  LOCAL_DEBUG_KEYSTORE="$ANDROID_USER_HOME/debug.keystore"
  CANONICAL_DEBUG_KEYSTORE="/content/drive/MyDrive/colab-projects/google-colab-manager/keys/debug.keystore"
  MIRROR_KEYSTORE_DIR="/content/drive/MyDrive/colab-projects/google-colab-mobile/keystore"
  MIRROR_DEBUG_KEYSTORE="$MIRROR_KEYSTORE_DIR/debug.keystore"
  EXPECTED_DEBUG_SHA1="D4:61:2F:51:53:85:01:80:93:93:2D:AB:2F:CE:F5:95:FB:F3:59:6B"

  if [[ ! -d "/content/drive/MyDrive" ]]; then
    echo "[ERROR] Google Drive belum ter-mount. Build dihentikan agar tidak memakai/membuat keystore berbeda." >&2
    exit 1
  fi
  if [[ ! -f "$CANONICAL_DEBUG_KEYSTORE" ]]; then
    echo "[ERROR] Keystore utama tidak ditemukan: $CANONICAL_DEBUG_KEYSTORE" >&2
    echo "        Tidak ada keystore baru yang dibuat. Periksa folder google-colab-manager/keys di Drive." >&2
    exit 1
  fi

  mkdir -p "$ANDROID_USER_HOME" "$MIRROR_KEYSTORE_DIR"
  install -m 600 "$CANONICAL_DEBUG_KEYSTORE" "$LOCAL_DEBUG_KEYSTORE"
  install -m 600 "$CANONICAL_DEBUG_KEYSTORE" "$MIRROR_DEBUG_KEYSTORE"
  echo "[INFO] Menggunakan keystore utama dari google-colab-manager."

  DEBUG_CERT_INFO="$(keytool -list -v -keystore "$LOCAL_DEBUG_KEYSTORE" \
    -storepass android -alias androiddebugkey 2>&1)"
  if ! grep -Fq "SHA1: $EXPECTED_DEBUG_SHA1" <<< "$DEBUG_CERT_INFO"; then
    echo "[ERROR] SHA-1 keystore utama tidak sesuai dengan sertifikat Android OAuth yang sudah didaftarkan." >&2
    grep -E 'SHA1:|SHA256:' <<< "$DEBUG_CERT_INFO" >&2 || true
    exit 1
  fi

  echo "[INFO] Debug signing certificate fingerprints:"
  grep -E 'SHA1:|SHA256:' <<< "$DEBUG_CERT_INFO"
  echo "[INFO] SHA-1 cocok dengan Android OAuth client."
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
