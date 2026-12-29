# CORE-04 — File and storage abstraction

Status: **In Progress — shared provider contract and bounded local adapter implemented; remote/platform adapters remain open**
Branch: `feature/core-file-storage`
Depends on: CORE-01..CORE-03 foundations and SEC-09 file-handling requirements.

## Delivered

- Shared `StorageProvider` Protocol for listing, reading, writing, directory creation, and deletion.
- Immutable `StorageEntry` metadata and explicit file/directory kinds.
- `LocalFileStorage` adapter rooted at a trusted platform-provided directory.
- Relative POSIX-style keys only; reject absolute paths, traversal, Windows drive prefixes, backslashes, NUL bytes, and observed symlinks.
- Bounded read/write sizes and atomic replacement using a same-directory temporary file plus `os.replace`.
- Directory deletion is non-recursive; non-empty directories are rejected.
- Storage entries expose root-relative paths, not host absolute paths.

## Provider mapping

- Android and Desktop local workspace: instantiate LocalFileStorage with a platform-approved app-private root.
- Colab Local: instantiate the same adapter with a user-authorized runtime workspace root after execution-consent and path-policy checks.
- Google Drive: implement a separate remote provider using Google Drive API identifiers and scoped authorization; never treat Drive IDs as local filesystem paths.
- Other remote providers must implement StorageProvider without bypassing shared service authorization or audit policy.

This milestone does not implement Google Drive, Colab runtime, Android SAF, or Desktop-native file pickers.

## Security boundaries

- LocalFileStorage is not an OS sandbox. The root must be chosen by a trusted adapter and protected from hostile concurrent filesystem mutation.
- It rejects observed symlinks and checks resolved paths, but this portable implementation does not claim race-free openat/dirfd isolation against a hostile local process.
- File content is not automatically logged, checkpointed, or sent to AI.
- StorageProvider is not authorization. Service methods must enforce SEC-03 and SEC-09 before reads/writes/deletes.
- Recursive deletion, archive extraction, file transfer, resumable streaming, and remote-provider credentials are out of scope.

## Verification

- 6 file-storage tests and combined 29 CORE tests passed in an isolated Python 3.13.5 workspace using branch source contents mirrored from GitHub.
- Tests cover path traversal, Windows path syntax, symlink escape, bounded I/O, atomic replacement, and non-recursive deletion.
- Editable package installation succeeded and Python compileall passed for the expanded branch in the isolated workspace.
- Static analysis/type checking, Python 3.10 matrix, Android SAF, Colab Local, and Google Drive adapter compatibility remain open.
