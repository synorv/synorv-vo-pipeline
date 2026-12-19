"""Titik masuk aplikasi terpasang (PyInstaller): VO Pipeline.exe [--lan]."""
import multiprocessing
import sys

if __name__ == "__main__":
    multiprocessing.freeze_support()
    from app import desktop

    sys.exit(desktop.main())
