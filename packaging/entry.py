"""Titik masuk aplikasi terpasang (PyInstaller): SYNORV VO Pipeline.exe [--lan] [--no-browser]."""
import multiprocessing
import sys

if __name__ == "__main__":
    multiprocessing.freeze_support()
    from app import ui

    try:
        code = ui.main()
    except Exception as e:  # noqa: BLE001 - tampilkan sebelum jendela konsol tertutup
        import traceback
        traceback.print_exc()
        print(f"\nGAGAL: {e}")
        input("Tekan Enter untuk menutup …")
        code = 1
    sys.exit(code)
