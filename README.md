# Google Colab Manager

Standalone Android application for managing Google Colab accounts, runtimes, Google Drive workflows, and remote tasks.

> **Development status:** Core implementation is committed on `feature/android-app-foundation`. Google Cloud OAuth setup has been configured by the project owner. Flutter analysis, automated tests, real-account verification, Android build, and device verification are still pending; this is not yet a release APK.

## Features in this branch

- Flutter Material 3 interface with system/light/dark themes.
- Local SQLite storage for account metadata and task history.
- Google Sign-In integration requesting the Colab API scope, with multiple saved account identities and per-operation account selection.
- Account switching no longer calls global Google `signOut()`. Previously authenticated account handles are reused while the app process is alive; after process restart, Google Sign-In restores the available lightweight identity and the native account chooser is used only when the user explicitly activates another saved account.
- Session creation and listing use the currently selected Google identity. The app does not store OAuth access or refresh tokens.
- Official Colab v1beta API client for listing runtimes, listing eligible runtime specs, creating runtimes (including long-running operation polling), retrieving runtimes, and deleting runtimes.
- Local Python/Shell file selection, persistent task history, remote execution, and streamed output.
- Interactive Jupyter stdin prompts for scripts and Drive authorization.
- Idempotent Google Drive mount check on the selected runtime, configurable auto-mount before tasks, and a remote file browser for listing, folders, uploads, downloads, and deletion.
- OAuth credentials remain managed by the Google Sign-In SDK; app tokens are not written to SQLite or logs.

## Multi-account behavior

Accounts are stored as non-secret metadata in SQLite. The Google Sign-In SDK owns authentication and authorization; the app caches returned account handles in memory so switching between accounts during the same app run does not sign out the other accounts. The Sessions screen includes an explicit account selector. A saved account is not treated as an active OAuth session until Google Sign-In has restored or authenticated that identity.

Google Sign-In's lightweight restore behavior may restore only one identity after an Android process restart. If another saved account is selected after restart, the app invokes the native Google account chooser and verifies the selected account ID before sending Colab API requests. This is account selection, not a request to re-enter the Google password when the device already has that Google account signed in. OAuth tokens are never persisted by this app.

## Requirements

- Flutter 3.32 or newer (Dart 3.8+).
- Android SDK and Java 17.
- Google Cloud project with the Colab API enabled.
- Android OAuth client registration and a Web application OAuth client ID.

## Google OAuth setup

Configured Google Cloud project: `fourth-fact-515800-c7`.

- Android package: `com.bulanramadhan.googlecolabmanager`.
- Android OAuth client: `Colab Manager Android`, which must contain the SHA-1 printed by `scripts/build_android.sh` for the persistent Drive-backed debug keystore. The build script now creates/restores that keystore at `keystore/debug.keystore` on Google Drive, so fresh Colab VMs use the same signing identity.
- Web OAuth client: `Colab Manager Web`.
- Colab API: enabled.
- OAuth audience: External / Testing, with the owner's Google account added as a test user.
- Colab scope: `https://www.googleapis.com/auth/colaboratory`.
- Web OAuth Client ID is a public identifier and is configured as the build script default. No client secret is stored in this repository.

The Web client ID can be overridden for another Google Cloud project using `GOOGLE_SERVER_CLIENT_ID`. For Android Google Sign-In, the Android OAuth client must match both package name `com.bulanramadhan.googlecolabmanager` and the SHA-1 printed during the build. If account selection returns `GoogleSignInExceptionCode.canceled` immediately after choosing an account, verify this Android client registration and confirm the Web client ID belongs to the same Google Cloud project. The plugin may report configuration errors as cancellation. Do not register the Web client ID as an Android client or vice versa.

## Build on Google Colab

Use a Google Colab Linux runtime. The build script automatically provisions Flutter 3.32.8, Java 17 (if missing), Android command-line tools, Android platform 35, and build-tools 35.0.0 when Flutter is not already installed. Clone this feature branch, then run:

```bash
git clone --branch feature/android-app-foundation https://github.com/bulanramadhan/google-colab-mobile.git
cd google-colab-mobile
bash scripts/build_android.sh debug
# Alternative implementation in Python:
python3 scripts/build_android.py debug
```

The Termux companion stages the complete repository root when the selected file belongs to a Git/Flutter project, so either build script can run remotely while preserving the expected project layout. `build_android.py` is a native Python implementation of the same build workflow; it does not simply call `build_android.sh`. The build script uses the configured Web OAuth Client ID by default. It provisions the missing Colab toolchain, resolves dependencies, runs static analysis and tests, builds the debug APK, copies it to `dist/`, and prints its SHA-256 checksum. It creates missing Gradle wrapper files from a temporary Flutter scaffold without replacing the checked-in Android app configuration. No GitHub Actions workflow is required.

For an alternative OAuth project, set the public Web client ID explicitly:

```bash
GOOGLE_SERVER_CLIENT_ID=YOUR_WEB_CLIENT_ID bash scripts/build_android.sh debug
# Python alternative:
GOOGLE_SERVER_CLIENT_ID=YOUR_WEB_CLIENT_ID python3 scripts/build_android.py debug
```

A signed release build additionally requires a private upload keystore and `android/key.properties`. Copy `android/key.properties.example` to that local file and fill in the keystore path and passwords. Both the properties file and keystore are ignored by Git; never commit signing credentials. Register the release signing SHA-1 in Google Cloud before testing release sign-in.

## Build locally

```bash
flutter pub get
flutter analyze
flutter test
flutter run --dart-define=GOOGLE_SERVER_CLIENT_ID=447491041204-7rjftjddm6ej2t5apcuat5neh8n93ooa.apps.googleusercontent.com
```

Android platform scaffold is checked in. If Flutter reports missing wrapper/platform metadata, regenerate the Android platform files using the Flutter SDK and review the diff before committing.

## API references

- [Colab API reference](https://developers.google.com/colab/api/reference/rest)
- [Runtime resource](https://developers.google.com/colab/api/reference/rest/v1beta/runtimes)
- [Google Sign-In Flutter package](https://pub.dev/packages/google_sign_in)

Runtime execution uses the Jupyter server connection information returned by the Colab API. Runtime proxy credentials are short-lived and must be refreshed; they must never be logged or committed.

## Branch policy

Development continues on feature branches. `main` remains the stable release branch and is updated only after implementation, security review, device testing, and release verification.


## Run from Termux (optional companion CLI)

The Android app remains standalone and does not depend on Termux. For users who prefer a terminal workflow, this branch also provides an interactive Termux launcher that follows the same practical pattern as a local shell wrapper around the Colab CLI.

Requirements in Termux:
- Python and the Google Colab CLI installed and authenticated.
- The `colab` command available in `PATH`.
- A working Colab CLI session/account.

Clone the feature branch and launch:

```bash
git clone --branch feature/android-app-foundation https://github.com/bulanramadhan/google-colab-mobile.git
cd google-colab-mobile
bash colab-manager.sh
```

The menu can check/create a named session, check and mount Google Drive only when it is not already mounted, package a selected script's project folder (including sibling configuration files), transfer it to the runtime, and execute it as a real remote file. Python scripts run with `__file__` and their project folder as the working directory; Shell scripts run with Bash. Caches, virtual environments, generated outputs, model folders, and large media/model binaries are excluded from the upload. The default upload limit is 32 MB and can be changed with `COLAB_MAX_UPLOAD_MB`. The menu can also switch the selected session name and stop a runtime after confirmation. The default session name is `google-colab-manager`; override it with `COLAB_SESSION_NAME`. Menu 8 runs a harmless temporary diagnostic project (including a sibling `config/default.json`) through the same transfer and execution path. It does not run the user's selected application script; success prints `COLAB_MANAGER_DEBUG=PASS`.

For example:

```bash
COLAB_SESSION_NAME=anime-enhance bash colab-manager.sh
```

To run a script directly without opening the menu (including arguments):

```bash
bash colab-manager.sh /data/data/com.termux/files/home/path/to/script.py
```

To build the Android debug APK from Termux through the Colab session:

```bash
bash colab-manager.sh scripts/build_android.sh debug
# Or run the Python implementation:
bash colab-manager.sh scripts/build_android.py debug
```

The launcher transfers the complete repository to Colab, preserves the target path and forwards `debug` to the remote build script. Both `build_android.sh` and `build_android.py` are supported; the APK is produced in the remote repository's `dist/` directory.

This CLI is an optional Termux companion, not a requirement for the Android APK. It deliberately uses the installed `colab` CLI instead of embedding or storing Google credentials itself. Runtime command availability follows the installed Colab CLI version; use menu 7 to inspect its help.


## Multi-account sessions and Drive manager

- Accounts is a management-only screen: add and remove Google accounts; there is no global active-user selector.
- Sessions lists Colab runtimes grouped by account. Choose an account only when creating a new runtime.
- Adding an account authorizes Colab and checks/mounts Drive on that account's existing runtimes. New runtimes also attempt an automatic Drive mount.
- Drive & Files combines three sources: Google Drive mounts (`/content/drive/MyDrive`) from every account/runtime, Colab Local (`/content`) for every active runtime, and a user-selected Android Local folder.
- Colab Local is the runtime's existing temporary disk and does not need a separate mount. Google Drive is checked/mounted before its browser opens.
- Copy a file in any source, open another source, and use Paste. File transfers use an in-memory clipboard; recursive folder copy and large streaming transfers are not implemented yet.
- Google Sign-In SDK account handles are process-scoped. After an app restart, Google may restore only one identity; other saved accounts may need to be reactivated through Google's native account chooser before their sessions and Drives can be queried.
- The app does not automatically create a Colab runtime just to mount Drive, because starting compute can consume account quota. Drive mounting is deferred until a runtime exists.
