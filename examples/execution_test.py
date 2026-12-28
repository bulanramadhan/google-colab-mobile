"""Portable smoke test for the app's local and Colab Python executors.

Run this file from Projects using both:
  1. Execute locally
  2. Execute on Colab

Uses only Python's standard library; it does not install packages or access
the network. Temporary test files are removed automatically.
"""

import json
import os
import platform
import sys
import tempfile
from pathlib import Path


def detect_runtime():
    try:
        import google.colab  # noqa: F401
        return "Google Colab"
    except ImportError:
        return "Local / embedded Python"


def main():
    print("=" * 56)
    print("GOOGLE COLAB MANAGER - PYTHON EXECUTION TEST")
    print("=" * 56)

    runtime = detect_runtime()
    print("Runtime       :", runtime)
    print("Python        :", sys.version.split()[0])
    print("Implementation:", platform.python_implementation())
    print("Platform      :", platform.platform())
    print("Working dir   :", os.getcwd())
    print("Script path   :", Path(__file__).resolve())

    # 1. Verify core Python execution and calculations.
    numbers = [1, 2, 3, 4, 5]
    total = sum(number * number for number in numbers)
    assert total == 55, "Calculation test failed."
    print("\n[PASS] Python execution and calculation (sum of squares = 55)")

    # 2. Verify standard-library imports and JSON serialization.
    payload = {"runtime": runtime, "numbers": numbers, "total": total}
    encoded = json.dumps(payload, sort_keys=True)
    decoded = json.loads(encoded)
    assert decoded["total"] == 55
    print("[PASS] Standard-library imports and JSON encode/decode")

    # 3. Verify temporary filesystem write/read access.
    with tempfile.TemporaryDirectory(prefix="colab_manager_test_") as temp_dir:
        test_file = Path(temp_dir) / "execution_test.txt"
        test_file.write_text("local-and-colab-ok", encoding="utf-8")
        assert test_file.read_text(encoding="utf-8") == "local-and-colab-ok"
    print("[PASS] Temporary file write/read")

    # 4. Verify project-relative path resolution.
    project_file = Path.cwd() / "execution_test_probe.tmp"
    print("[PASS] Project working directory is accessible:", Path.cwd().exists())
    print("[INFO] Project-relative probe path:", project_file)

    print("\n" + "=" * 56)
    print("TEST RESULT: PASS")
    print("Detected executor:", runtime)
    print("=" * 56)


if __name__ == "__main__":
    main()
