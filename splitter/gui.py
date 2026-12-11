#!/usr/bin/env python3
"""
Main entry point for the Splitter GUI application.

Usage:
    python -m splitter.gui
"""

import sys
from pathlib import Path

from dotenv import load_dotenv

from common.logging_setup import configure_logging

project_root = Path(__file__).parent.parent


def main():
    """Launch the Tkinter GUI application."""
    try:
        load_dotenv()
        configure_logging(project_root / "log" / "tk_splitter_ai.log")
        # Import and run the main Tkinter app
        from splitter.ui.main import main as tkinter_main
        
        # Run the application
        tkinter_main()
        
    except ImportError as e:
        print(f"Error importing application: {e}")
        print("\nPlease make sure all dependencies are installed:")
        print("  pip install -r requirements.txt")
        sys.exit(1)
    except Exception as e:
        print(f"Error starting application: {e}")
        import traceback
        traceback.print_exc()
        sys.exit(1)


if __name__ == "__main__":
    main()
