#!/usr/bin/env bash
# Provision a reproducible Flutter + Android SDK toolchain on a fresh Colab VM.
# Intended to be sourced by build_android.sh so exported paths reach Flutter.
set -Eeuo pipefail

COLAB_FLUTTER_VERSION="${COLAB_FLUTTER_VERSION:-3.32.8}"
ANDROID_HOME="${ANDROID_HOME:-${ANDROID_SDK_ROOT:-/content/android-sdk}}"
ANDROID_SDK_ROOT="$ANDROID_HOME"
FLUTTER_HOME="${FLUTTER_HOME:-/content/flutter}"

export ANDROID_HOME ANDROID_SDK_ROOT
mkdir -p "$ANDROID_HOME"

# Pin the build to JDK 17. Colab images may default to JDK 21, which
# can trigger Android Gradle JdkImageTransform failures on this toolchain.
JAVA17_HOME="/usr/lib/jvm/java-17-openjdk-amd64"
if [[ ! -x "$JAVA17_HOME/bin/java" ]]; then
  echo "[INFO] Installing OpenJDK 17 for a reproducible Android build..."
  if command -v apt-get >/dev/null 2>&1; then
    apt-get update -qq
    DEBIAN_FRONTEND=noninteractive apt-get install -y -qq openjdk-17-jdk
  else
    echo "[ERROR] OpenJDK 17 is required and apt-get is unavailable." >&2
    return 1
  fi
fi
if [[ ! -x "$JAVA17_HOME/bin/java" ]]; then
  echo "[ERROR] OpenJDK 17 installation did not provide $JAVA17_HOME/bin/java." >&2
  return 1
fi
export JAVA_HOME="$JAVA17_HOME"
export PATH="$JAVA_HOME/bin:$PATH"

if ! command -v flutter >/dev/null 2>&1; then
  if [[ ! -x "$FLUTTER_HOME/bin/flutter" ]]; then
    echo "[INFO] Downloading Flutter $COLAB_FLUTTER_VERSION..."
    TMP_TOOL_DIR="$(mktemp -d)"
    trap 'rm -rf "$TMP_TOOL_DIR"' RETURN
    ARCHIVE="$TMP_TOOL_DIR/flutter.tar.xz"
    curl -fL --retry 3 --retry-delay 2 \
      "https://storage.googleapis.com/flutter_infra_release/releases/stable/linux/flutter_linux_${COLAB_FLUTTER_VERSION}-stable.tar.xz" \
      -o "$ARCHIVE"
    tar -xJf "$ARCHIVE" -C /content
    rm -rf "$TMP_TOOL_DIR"
    trap - RETURN
  fi
  export PATH="$FLUTTER_HOME/bin:$PATH"
fi

# Colab may unpack Flutter under a directory whose owner differs from the
# notebook process. Git then refuses Flutter SDK commands with dubious
# ownership; trust only this explicitly configured SDK directory.
if command -v git >/dev/null 2>&1 && [[ -d "$FLUTTER_HOME" ]]; then
  FLUTTER_GIT_DIR="$(cd "$FLUTTER_HOME" && pwd -P)"
  git config --global --add safe.directory "$FLUTTER_GIT_DIR"
fi

SDKMANAGER="$ANDROID_HOME/cmdline-tools/latest/bin/sdkmanager"
if [[ ! -x "$SDKMANAGER" ]]; then
    echo "[INFO] Installing Android command-line tools..."
    TMP_SDK_DIR="$(mktemp -d)"
    trap 'rm -rf "$TMP_SDK_DIR"' RETURN
    curl -fL --retry 3 --retry-delay 2 \
      "https://dl.google.com/android/repository/commandlinetools-linux-11076708_latest.zip" \
      -o "$TMP_SDK_DIR/cmdline-tools.zip"
    mkdir -p "$ANDROID_HOME/cmdline-tools"
    unzip -q "$TMP_SDK_DIR/cmdline-tools.zip" -d "$TMP_SDK_DIR"
    rm -rf "$ANDROID_HOME/cmdline-tools/latest"
    mv "$TMP_SDK_DIR/cmdline-tools" "$ANDROID_HOME/cmdline-tools/latest"
    rm -rf "$TMP_SDK_DIR"
    trap - RETURN
fi
export PATH="$ANDROID_HOME/cmdline-tools/latest/bin:$PATH"

export PATH="$ANDROID_HOME/platform-tools:$ANDROID_HOME/cmdline-tools/latest/bin:$PATH"
echo "[INFO] Installing Android SDK platform/build tools..."
yes | sdkmanager --sdk_root="$ANDROID_HOME" --licenses >/dev/null || true
sdkmanager --sdk_root="$ANDROID_HOME" \
  "platform-tools" "platforms;android-35" "build-tools;35.0.0" "ndk;27.0.12077973"

flutter config --no-analytics --android-sdk "$ANDROID_HOME" >/dev/null
yes | flutter doctor --android-licenses >/dev/null || true

echo "[OK] Flutter and Android SDK environment is ready."
flutter --version
