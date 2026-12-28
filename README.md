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

## Direct Python execution from Termux

Termux is the Python client only. It authenticates once with Google OAuth, then talks directly to the Colab REST API and the selected runtime's Jupyter WebSocket. It does **not** open a Colab notebook and does not use the Colab CLI, `colab exec`, shell wrappers, or GitHub Actions.

### 1. Install the Python client dependencies in Termux

```bash
pkg update
pkg install python
python -m pip install --upgrade pip
python -m pip install -r requirements-colab-remote.txt
```

### 2. Create a Desktop OAuth client once

In the configured Google Cloud project (`fourth-fact-515800-c7`):

1. Keep the Colab API enabled and the OAuth consent screen configured for the Google account you will use.
2. Create an OAuth Client ID with application type **Desktop app**. This is separate from the Android and Web clients used by the Flutter app.
3. Download its JSON file and place it in Termux at:
   `~/.config/google-colab-manager/client_secret.json`

You may use another path by setting `GCM_OAUTH_CLIENT_FILE`. Do not commit this JSON file. The Python client requests only the Colab scope `https://www.googleapis.com/auth/colaboratory`.

### 3. Authenticate once

```bash
python3 scripts/colab_remote.py login
```

A browser opens for Google consent and redirects back to the local Termux callback. The refresh token is stored in `~/.config/google-colab-manager/token.json` with owner-only permissions. Do not share or commit it. If the OAuth consent screen remains in Testing mode, Google may expire refresh tokens after seven days; publish the consent configuration or repeat login when Google requires it.

### 4. Run remote tasks from Termux

Select/create a runtime in the Colab app first, then:

```bash
python3 scripts/colab_remote.py status
python3 scripts/colab_remote.py run scripts/setup_colab_android.py
python3 scripts/colab_remote.py mount-drive
python3 scripts/colab_remote.py build debug
```

Run any local Python file remotely with `run path/to/task.py`, or execute a short statement with `exec "print('hello from Colab')"`. Use `--runtime RESOURCE_NAME` before the subcommand to target a particular runtime. Runtime execution and APK building happen on Colab's Linux VM; Termux does not install Flutter, Java, or the Android SDK locally.

The build command clones/updates this branch in `/content/google-colab-mobile`, provisions the runtime toolchain, and runs the existing Python build pipeline. Google Drive must be mounted before the build so APKs and signing artifacts can be backed up. The first Drive mount may ask for authorization inside the runtime; this step is distinct from the one-time OAuth login.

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


## Termux launcher

`scripts/open_colab.py` is the supported lightweight Termux entry point. It opens the repository's build notebook in Google Colab; it does not install Android toolchains locally or execute the build on the phone. The old `colab-manager.sh`/Colab Manager CLI workflow remains unsupported.

## Multi-account sessions and Drive manager

- Accounts is a management-only screen: add and remove Google accounts; there is no global active-user selector.
- Sessions lists Colab runtimes grouped by account. Choose an account only when creating a new runtime.
- Adding an account authorizes Colab and checks/mounts Drive on that account's existing runtimes. New runtimes also attempt an automatic Drive mount.
- Drive & Files combines three sources: Google Drive mounts (`/content/drive/MyDrive`) from every account/runtime, Colab Local (`/content`) for every active runtime, and a user-selected Android Local folder.
- Colab Local is the runtime's existing temporary disk and does not need a separate mount. Google Drive is checked/mounted before its browser opens.
- Copy a file in any source, open another source, and use Paste. File transfers use an in-memory clipboard; recursive folder copy and large streaming transfers are not implemented yet.
- Google Sign-In SDK account handles are process-scoped. After an app restart, Google may restore only one identity; other saved accounts may need to be reactivated through Google's native account chooser before their sessions and Drives can be queried.
- The app does not automatically create a Colab runtime just to mount Drive, because starting compute can consume account quota. Drive mounting is deferred until a runtime exists.
