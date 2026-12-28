"""
GUI input() test for Google Colab Manager.

Run this file with "Execute locally" to test the Android input dialog.
The same file can also be run on Colab.
"""

from datetime import datetime


def ask_non_empty(prompt: str) -> str:
    while True:
        value = input(prompt).strip()
        if value:
            return value
        print("Input tidak boleh kosong. Silakan coba lagi.")


print("=" * 48)
print("       GUI INPUT HANDLER TEST")
print("=" * 48)

name = ask_non_empty("Masukkan nama Anda: ")
city = ask_non_empty("Dari kota mana Anda? ")

while True:
    age_text = input("Masukkan umur Anda (angka): ").strip()
    try:
        age = int(age_text)
        if age < 0:
            raise ValueError
        break
    except ValueError:
        print("Umur harus berupa angka 0 atau lebih. Coba lagi.")

favorite = input("Bahasa pemrograman favorit (boleh kosong): ").strip()
confirmation = input("Lanjutkan dan tampilkan hasil? (ya/tidak): ").strip().lower()

print()
print("-" * 48)
if confirmation in {"ya", "y", "yes"}:
    print(f"Halo, {name}!")
    print(f"Kota       : {city}")
    print(f"Umur       : {age}")
    print(f"Favorit    : {favorite or '(tidak diisi)'}")
    print(f"Dijalankan : {datetime.now().astimezone().isoformat(timespec='seconds')}")
    print("HASIL: GUI INPUT BERHASIL.")
else:
    print("Pengguna memilih tidak melanjutkan.")
    print("HASIL: INPUT DITERIMA, KONFIRMASI DIBATALKAN.")

print("-" * 48)
