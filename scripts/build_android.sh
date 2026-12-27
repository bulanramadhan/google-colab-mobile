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
# APK signing certificate. Colab VMs are disposable, so persist the debug
# keystore on mounted Drive and restore it before every debug build.
if [[ "$MODE" == "debug" ]]; then
  ANDROID_USER_HOME="${ANDROID_USER_HOME:-$HOME/.android}"
  LOCAL_DEBUG_KEYSTORE="$ANDROID_USER_HOME/debug.keystore"
  DRIVE_KEYSTORE_DIR="/content/drive/MyDrive/colab-projects/google-colab-mobile/keystore"
  DRIVE_DEBUG_KEYSTORE="$DRIVE_KEYSTORE_DIR/debug.keystore"
  mkdir -p "$ANDROID_USER_HOME"

  if [[ -d "/content/drive/MyDrive" ]]; then
    mkdir -p "$DRIVE_KEYSTORE_DIR"
    if [[ -f "$DRIVE_DEBUG_KEYSTORE" ]]; then
      install -m 600 "$DRIVE_DEBUG_KEYSTORE" "$LOCAL_DEBUG_KEYSTORE"
      echo "[INFO] Restored persistent debug signing key from Google Drive."
    elif [[ -f "$LOCAL_DEBUG_KEYSTORE" ]]; then
      install -m 600 "$LOCAL_DEBUG_KEYSTORE" "$DRIVE_DEBUG_KEYSTORE"
      echo "[INFO] Backed up existing debug signing key to Google Drive."
    else
      keytool -genkeypair -v \
        -keystore "$LOCAL_DEBUG_KEYSTORE" \
        -storepass android -alias androiddebugkey -keypass android \
        -dname "CN=Android Debug,O=Android,C=US" \
        -keyalg RSA -keysize 2048 -validity 10000 >/dev/null 2>&1
      install -m 600 "$LOCAL_DEBUG_KEYSTORE" "$DRIVE_DEBUG_KEYSTORE"
      echo "[INFO] Created and persisted a stable debug signing key on Google Drive."
    fi
  else
    echo "[WARN] Google Drive is not mounted. Debug signing key may change on a fresh Colab VM."
  fi

  echo "[INFO] Debug signing certificate fingerprints:"
  keytool -list -v -keystore "$LOCAL_DEBUG_KEYSTORE" \
    -storepass android -alias androiddebugkey 2>/dev/null \
    | grep -E 'SHA1:|SHA256:'
  echo "[INFO] Register the SHA-1 above in Google Cloud > OAuth client ID (Android),"
  echo "       with package name com.bulanramadhan.googlecolabmanager."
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

# The Termux launcher mounts Drive before remote execution. Copy the APK there
# so it remains accessible after the Colab runtime is reset.
DRIVE_ARTIFACT_DIR="${COLAB_ARTIFACT_DIR:-/content/drive/MyDrive/colab-projects/google-colab-mobile/builds}"
if [[ -d "/content/drive/MyDrive" ]]; then
  mkdir -p "$DRIVE_ARTIFACT_DIR"
  cp "$OUTPUT" "$DRIVE_ARTIFACT_DIR/"
  cp "$OUTPUT.sha256" "$DRIVE_ARTIFACT_DIR/"
  echo "[SUCCESS] Drive backup:"
  echo "$DRIVE_ARTIFACT_DIR/$(basename "$OUTPUT")"
else
  echo "[WARN] Google Drive tidak ter-mount; APK hanya tersedia di dist/ runtime."
fi
