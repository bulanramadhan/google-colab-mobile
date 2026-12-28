"""
Colab remote execution with Android GUI input.

Run this file using "Execute on Colab" from Projects.
Python runs in the selected Colab runtime. Each input() call is
answered through an Android dialog; print() output streams back
from the Colab runtime into the app.
"""

from datetime import datetime, timezone
import platform
import sys


def ask_non_empty(prompt: str) -> str:
    while True:
        value = input(prompt).strip()
        if value:
            return value
        print("[Colab] Input tidak boleh kosong. Coba lagi.")


print("=" * 56)
print("REMOTE COLAB + ANDROID GUI INPUT TEST")
print("=" * 56)
print("[Colab] Python version :", sys.version.split()[0])
print("[Colab] Platform       :", platform.platform())
print("[Colab] Mulai meminta input dari aplikasi Android...")

name = ask_non_empty("Nama Anda: ")
city = ask_non_empty("Kota tempat tinggal: ")

while True:
    raw_age = input("Umur Anda (angka): ").strip()
    try:
        age = int(raw_age)
        if age < 0:
            raise ValueError
        break
    except ValueError:
        print("[Colab] Umur harus berupa bilangan bulat >= 0.")

topic = input("Topik yang ingin dipelajari (opsional): ").strip()

print()
print("[Colab] Semua input sudah diterima.")
print("-" * 56)
print("HASIL YANG DIHITUNG DI COLAB")
print(f"Nama                 : {name}")
print(f"Kota                 : {city}")
print(f"Umur tahun depan     : {age + 1}")
print(f"Topik                : {topic or '(tidak diisi)'}")
print(f"Waktu eksekusi UTC   : {datetime.now(timezone.utc).isoformat()}")
print(f"Runtime              : {platform.node() or 'Colab'}")
print("-" * 56)
print("SUCCESS: input berasal dari Android, proses dan output dari Colab.")
