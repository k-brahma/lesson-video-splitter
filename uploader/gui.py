#!/usr/bin/env python3
"""
Main entry point for the Uploader GUI application.

Usage:
    python -m uploader.gui
"""

from pathlib import Path
import tkinter as tk

from dotenv import load_dotenv

from common.logging_setup import configure_logging
from uploader.ui.main import ImprovedUploaderApp as UploaderApp

project_root = Path(__file__).parent.parent


def main():
    """Launch the Tkinter GUI application."""
    load_dotenv()
    configure_logging(project_root / "uploader" / "log" / "upload.log")
    root = tk.Tk()
    app = UploaderApp(root)
    root.mainloop()


if __name__ == "__main__":
    main()
