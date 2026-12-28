#!/usr/bin/env python3
"""One-command Android build launcher for Termux.

Default: build a debug APK on the existing Google Colab runtime.
The actual remote execution remains delegated to scripts/colab_manager.py,
which uses the installed Colab CLI and colab exec.
"""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parent
MANAGER = ROOT / "scripts" / "colab_manager.py"
BUILD_SCRIPT = ROOT / "scripts" / "build_android.py"


def main() -> int:
    mode = sys.argv[1] if len(sys.argv) > 1 else "debug"
    if len(sys.argv) > 2 or mode not in {"debug", "release"}:
        print("Usage: python3 main.py [debug|release]", file=sys.stderr)
        return 2
    for path in (MANAGER, BUILD_SCRIPT):
        if not path.is_file():
            print(f"[ERROR] File proyek tidak ditemukan: {path}", file=sys.stderr)
            return 1

    command = [
        sys.executable,
        str(MANAGER),
        str(BUILD_SCRIPT),
        mode,
    ]
    print(f"[INFO] Memulai build Android {mode} melalui Google Colab...", flush=True)
    return subprocess.run(command, cwd=ROOT).returncode


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except KeyboardInterrupt:
        print("\n[INFO] Build dibatalkan.", file=sys.stderr)
        raise SystemExit(130)
