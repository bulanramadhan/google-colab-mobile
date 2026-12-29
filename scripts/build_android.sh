#!/usr/bin/env bash
set -Eeuo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
MODE="${1:-debug}"
# Public OAuth Web client ID. Override only when building against another
# Google Cloud project; this value is not a client secret.
GOOGLE_SERVER_CLIENT_ID="${GOOGLE_SERVER_CLIENT_ID:-447491041204-7rjftjddm6ej2t5apcuat5neh8n93ooa.apps.googleusercontent.com}"
EXPECTED_ANDROID_SHA1="D4:61:2F:51:53:85:01:80:93:93:2D:AB:2F:CE:F5:95:FB:F3:59:6B"
NORMALIZED_EXPECTED_SHA1="$(tr -d ':' <<< "$EXPECTED_ANDROID_SHA1" | tr '[:lower:]' '[:upper:]')"
NORMALIZED_KEY_SHA1=""
EXPECTED_GRADLE_WRAPPER_JAR_SHA256="2db75c40782f5e8ba1fc278a5574bab070adccb2d21ca5a6e5ed840888448046"
EXPECTED_GRADLE_DISTRIBUTION_SHA256="2ab88d6de2c23e6adae7363ae6e29cbdd2a709e992929b48b6530fd0c7133bd6"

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

# Reuse only the existing canonical debug keystore; never generate a replacement.
if [[ "$MODE" == "debug" ]]; then
  ANDROID_USER_HOME="${ANDROID_USER_HOME:-$HOME/.android}"
  LOCAL_DEBUG_KEYSTORE="$ANDROID_USER_HOME/debug.keystore"
  DRIVE_KEYSTORE_DIR="/content/drive/MyDrive/colab-projects/google-colab-manager/keys"
  DRIVE_DEBUG_KEYSTORE="$DRIVE_KEYSTORE_DIR/debug.keystore"

  if [[ ! -d "/content/drive/MyDrive" ]]; then
    echo "[ERROR] Google Drive belum ter-mount; keystore harus disimpan permanen di Drive." >&2
    exit 1
  fi
  if [[ ! -f "$DRIVE_DEBUG_KEYSTORE" ]]; then
    echo "[ERROR] Existing canonical debug keystore tidak ditemukan: $DRIVE_DEBUG_KEYSTORE" >&2
    echo "[ERROR] Build dihentikan. Keystore baru tidak akan dibuat atau didaftarkan." >&2
    exit 1
  fi

  mkdir -p "$ANDROID_USER_HOME"
  install -m 600 "$DRIVE_DEBUG_KEYSTORE" "$LOCAL_DEBUG_KEYSTORE"
  DEBUG_CERT_INFO="$(keytool -list -v -keystore "$LOCAL_DEBUG_KEYSTORE" \
    -storepass android -alias androiddebugkey 2>&1)"
  KEYSTORE_SHA1="$(awk -F': ' '/SHA1:/{print toupper($2); exit}' <<< "$DEBUG_CERT_INFO")"
  KEYSTORE_SHA256="$(awk -F': ' '/SHA256:/{print toupper($2); exit}' <<< "$DEBUG_CERT_INFO")"
  NORMALIZED_KEY_SHA1="$(tr -d ':' <<< "$KEYSTORE_SHA1" | tr '[:lower:]' '[:upper:]')"
  NORMALIZED_EXPECTED_SHA1="$(tr -d ':' <<< "$EXPECTED_ANDROID_SHA1" | tr '[:lower:]' '[:upper:]')"
  if [[ -z "$KEYSTORE_SHA1" || "$NORMALIZED_KEY_SHA1" != "$NORMALIZED_EXPECTED_SHA1" ]]; then
    echo "[ERROR] SHA-1 keystore tidak cocok dengan signing identity Google OAuth yang sudah terdaftar." >&2
    echo "[ERROR] Expected=$EXPECTED_ANDROID_SHA1 Actual=$KEYSTORE_SHA1" >&2
    echo "[ERROR] Build dihentikan; jangan membuat atau mendaftarkan identitas pengganti." >&2
    exit 1
  fi
  echo "[SUCCESS] Existing canonical keystore matches the registered Android OAuth SHA-1."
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

GRADLE_WRAPPER_PROPERTIES="android/gradle/wrapper/gradle-wrapper.properties"
if ! grep -Fxq 'distributionUrl=https\\://services.gradle.org/distributions/gradle-8.10.2-all.zip' "$GRADLE_WRAPPER_PROPERTIES" \
  || ! grep -Fxq "distributionSha256Sum=$EXPECTED_GRADLE_DISTRIBUTION_SHA256" "$GRADLE_WRAPPER_PROPERTIES"; then
  echo "[ERROR] Gradle wrapper URL/checksum does not match the pinned baseline." >&2
  exit 1
fi
GRADLE_WRAPPER_JAR="android/gradle/wrapper/gradle-wrapper.jar"
if [[ ! -f "$GRADLE_WRAPPER_JAR" ]]; then
  echo "[ERROR] Gradle wrapper JAR tidak ditemukan: $GRADLE_WRAPPER_JAR" >&2
  exit 1
fi
ACTUAL_GRADLE_WRAPPER_JAR_SHA256="$(sha256sum "$GRADLE_WRAPPER_JAR" | awk '{print $1}')"
if [[ "$ACTUAL_GRADLE_WRAPPER_JAR_SHA256" != "$EXPECTED_GRADLE_WRAPPER_JAR_SHA256" ]]; then
  echo "[ERROR] Gradle wrapper JAR SHA-256 mismatch; refusing to execute it." >&2
  echo "[ERROR] Expected=$EXPECTED_GRADLE_WRAPPER_JAR_SHA256 Actual=$ACTUAL_GRADLE_WRAPPER_JAR_SHA256" >&2
  exit 1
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

BUILT_APK="build/app/outputs/flutter-apk/app-$MODE.apk"
if [[ ! -f "$BUILT_APK" ]]; then
  echo "[ERROR] APK hasil build tidak ditemukan: $BUILT_APK" >&2
  exit 1
fi

# Verify the final signer for both debug and release before publishing any APK.
APKSIGNER="$(find "${ANDROID_SDK_ROOT:-${ANDROID_HOME:-/content/android-sdk}}/build-tools" -type f -name apksigner 2>/dev/null | sort -V | tail -n 1)"
if [[ -z "$APKSIGNER" ]]; then
  echo "[ERROR] apksigner tidak ditemukan; sertifikat APK tidak dapat diverifikasi." >&2
  exit 1
fi
APK_CERT_INFO="$("$APKSIGNER" verify --print-certs "$BUILT_APK" 2>&1)"
APK_SHA1="$(awk -F': ' '/certificate SHA-1 digest:/{print toupper($2); exit}' <<< "$APK_CERT_INFO")"
if [[ -z "$APK_SHA1" || "$APK_SHA1" != "$NORMALIZED_EXPECTED_SHA1" ]]; then
  echo "[ERROR] APK signer tidak cocok dengan signing identity Google OAuth yang sudah terdaftar." >&2
  echo "[ERROR] Expected=$EXPECTED_ANDROID_SHA1 Actual=$APK_SHA1" >&2
  echo "$APK_CERT_INFO" >&2
  exit 1
fi
if [[ "$MODE" == "debug" && "$APK_SHA1" != "$NORMALIZED_KEY_SHA1" ]]; then
  echo "[ERROR] Sertifikat APK tidak cocok dengan keystore debug kanonis." >&2
  echo "$APK_CERT_INFO" >&2
  exit 1
fi
echo "[SUCCESS] APK signer matches the existing registered Android OAuth SHA-1."

VERSION="$(awk '$1 == "version:" { print $2; exit }' pubspec.yaml)"
mkdir -p dist
OUTPUT="dist/GoogleColabManager-${VERSION}-${MODE}.apk"
cp "$BUILT_APK" "$OUTPUT"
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

# Show the exact Android OAuth certificate fingerprint only after build and
# Drive artifact verification have completed successfully.
if [[ "$MODE" == "debug" ]]; then
  echo
  echo "============================================================"
  echo " EXISTING ANDROID OAUTH SIGNING IDENTITY VERIFIED"
  echo "============================================================"
  echo "Package name : com.bulanramadhan.googlecolabmanager"
  echo "SHA-1        : $KEYSTORE_SHA1"
  echo "SHA-256      : $KEYSTORE_SHA256"
  echo "Keystore     : $DRIVE_DEBUG_KEYSTORE"
  echo "Alias        : androiddebugkey"
  echo "Store pass   : android (debug key only)"
  echo "Key pass     : android (debug key only)"
  echo "============================================================"
  echo "[INFO] Existing Google Cloud Android OAuth registration is preserved; do not add or replace its SHA-1."
  echo "[INFO] Jangan gunakan debug keystore ini untuk rilis produksi."
fi
