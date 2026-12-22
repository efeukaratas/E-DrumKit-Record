"""Entry point for Nitro Max Kayıt Stüdyosu."""

from __future__ import annotations

import ctypes
import sys
import tkinter as tk
from tkinter import messagebox


def _enable_windows_dpi_awareness() -> None:
    if sys.platform != "win32":
        return
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except Exception:
        try:
            ctypes.windll.user32.SetProcessDPIAware()
        except Exception:
            pass


def main() -> None:
    _enable_windows_dpi_awareness()
    root = tk.Tk()
    try:
        import numpy  # noqa: F401
    except Exception as exc:
        root.withdraw()
        messagebox.showerror(
            "Eksik Paket",
            "Gerekli Python paketleri yüklü değil (numpy bulunamadı).\n\n"
            "Lütfen 'baslat.bat' dosyasını çalıştırın veya terminalde şu komutu girin:\n"
            "pip install -r requirements.txt\n\n"
            f"Detay: {exc}",
        )
        root.destroy()
        return

    from app_ui import NitroMaxApp

    NitroMaxApp(root)
    root.mainloop()


if __name__ == "__main__":
    main()
