#!/usr/bin/env python3
"""Open the repository's build notebook in Google Colab from Termux.

This launcher only opens the hosted notebook. Toolchain setup and APK builds
run inside Google's Colab runtime, never inside Android/Termux.
"""
from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
import webbrowser
from urllib.parse import quote

BRANCH = "feature/android-app-foundation"
NOTEBOOK = "notebooks/colab_android_build.ipynb"
URL = (
    "https://colab.research.google.com/github/"
    "bulanramadhan/google-colab-mobile/blob/"
    + quote(BRANCH, safe="")
    + "/"
    + NOTEBOOK
)


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Buka notebook setup dan build Android di Google Colab."
    )
    parser.add_argument(
        "--print-url", action="store_true",
        help="Cetak URL saja tanpa membuka browser."
    )
    args = parser.parse_args()

    if sys.platform != "linux" or "ANDROID_ROOT" not in __import__("os").environ:
        print(
            "[INFO] Script ini ditujukan untuk Termux Android. "
            "Di perangkat lain, URL Colab tetap bisa dibuka manual."
        )
    print("[INFO] Membuka notebook Google Colab:")
    print(URL)
    if args.print_url:
        return 0

    opener = shutil.which("termux-open-url")
    if opener:
        subprocess.run([opener, URL], check=False)
        return 0
    if webbrowser.open(URL):
        return 0

    print("[ERROR] Browser tidak dapat dibuka otomatis. Salin URL di atas.")
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
