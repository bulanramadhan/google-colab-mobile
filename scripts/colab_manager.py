#!/usr/bin/env python3
"""Retired legacy Termux/Google Colab CLI wrapper.

The former implementation used the Colab CLI, including `colab exec`.
That workflow is unsupported and has been removed. Use the native Google
Colab notebook/runtime workflow for authorized project operations.
"""
from __future__ import annotations

import sys


def main() -> int:
    print(
        "[ERROR] scripts/colab_manager.py is retired and unsupported. "
        "Do not use the Colab CLI or colab exec wrapper workflow.",
        file=sys.stderr,
    )
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
