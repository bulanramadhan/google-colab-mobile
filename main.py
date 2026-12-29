#!/usr/bin/env python3
"""Retired legacy launcher.

This entrypoint previously delegated Termux builds to the Colab CLI wrapper.
That workflow is no longer supported. Run authorized build steps directly
inside a native Google Colab notebook/runtime instead.
"""
from __future__ import annotations

import sys


def main() -> int:
    print(
        "[ERROR] main.py is retired and must not be used. "
        "The Termux/Colab CLI wrapper workflow is unsupported. "
        "Use the native Google Colab notebook/runtime workflow.",
        file=sys.stderr,
    )
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
