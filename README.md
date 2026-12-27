# Google Colab Manager

Standalone Android application for managing Google Colab accounts, runtimes, Google Drive workflows, and remote tasks.

> **Development status:** Early implementation. Native Google identity, official Colab runtime REST operations, Jupyter kernel execution, and an idempotent Drive mount flow have been implemented in code. Real-account and device verification, OAuth project configuration, and a verified APK build are still pending.

## Features in this branch

- Flutter Material 3 interface with system/light/dark themes.
- Local SQLite storage for account metadata and task history.
- Google Sign-In integration requesting the Colab API scope.
- Official Colab v1beta API client for listing runtimes, listing eligible runtime specs, creating runtimes (including long-running operation polling), retrieving runtimes, and deleting runtimes.
- Local Python/Shell file selection, persistent task history, remote execution, and streamed output.
- Interactive Jupyter stdin prompts for scripts and Drive authorization.
- Idempotent Google Drive mount check on the selected runtime, configurable auto-mount before tasks, and a remote file browser for listing, folders, uploads, downloads, and deletion.
- OAuth credentials remain managed by the Google Sign-In SDK; app tokens are not written to SQLite or logs.

## Requirements

- Flutter 3.32 or newer (Dart 3.8+).
- Android SDK and Java 17.
- A Google Cloud project with the Colab API enabled.
- Android OAuth client registration and a Web application OAuth client ID.

## Google OAuth setup

1. In Google Cloud Console, enable the **Colab API** for the project.
2. Configure the OAuth consent screen, add the Colab scope `https://www.googleapis.com/auth/colaboratory`, and add test users while the app is in testing.
3. Get the debug signing SHA-1 with `keytool -list -v -alias androiddebugkey -keystore ~/.android/debug.keystore -storepass android -keypass android`.
4. Create an Android OAuth client for package `com.bulanramadhan.googlecolabmanager` using the signing certificate SHA-1.
5. Create or configure a Web application OAuth client. The Google Sign-In Android SDK requires this Web client ID as `serverClientId` when no `google-services.json` is used.
6. Supply the Web client ID at build time; never put a client secret in the app:

```bash
flutter run --dart-define=GOOGLE_SERVER_CLIENT_ID=YOUR_WEB_CLIENT_ID
```

Or run the repeatable build script on a Linux/Colab environment with Flutter and Android SDK installed:

```bash
GOOGLE_SERVER_CLIENT_ID=YOUR_WEB_CLIENT_ID bash scripts/build_android.sh debug
# Signed release (requires android/key.properties):
GOOGLE_SERVER_CLIENT_ID=YOUR_WEB_CLIENT_ID bash scripts/build_android.sh release
```

The script runs dependency resolution, static analysis, tests, builds the APK, and copies it to `dist/`. It creates missing Gradle wrapper files from a temporary Flutter scaffold without replacing the checked-in Android app configuration. No GitHub Actions workflow is required.

For a release build, use the same define with `flutter build apk --release`. The Android OAuth registration must include the actual release signing SHA-1 as well as the debug SHA-1 used during development.

Create a private upload keystore and copy `android/key.properties.example` to `android/key.properties`. Fill in the local keystore path and passwords; both the properties file and keystore are ignored by Git. Never commit signing credentials.

The app requests `https://www.googleapis.com/auth/colaboratory` for Colab runtime operations. Google may require OAuth verification before broad public distribution.

## Build

```bash
flutter pub get
flutter analyze
flutter test
flutter run --dart-define=GOOGLE_SERVER_CLIENT_ID=YOUR_WEB_CLIENT_ID
```

Android platform scaffold is checked in. If Flutter reports missing wrapper/platform metadata, regenerate the Android platform files using the Flutter SDK and review the diff before committing.

## API references

- [Colab API reference](https://developers.google.com/colab/api/reference/rest)
- [Runtime resource](https://developers.google.com/colab/api/reference/rest/v1beta/runtimes)
- [Google Sign-In Flutter package](https://pub.dev/packages/google_sign_in)

Runtime execution uses the Jupyter server connection information returned by the Colab API. Runtime proxy credentials are short-lived and must be refreshed; they must never be logged or committed.

## Branch policy

Development continues on feature branches. `main` remains the stable release branch and is updated only after implementation, security review, device testing, and release verification.
