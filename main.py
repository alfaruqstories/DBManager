#!/usr/bin/env python3
"""
main.py — PyWebView entry point for DB Manager.
Run with: python3 main.py
"""

import os
import sys

# ---------------------------------------------------------------------------
# Ensure project root is on the path (handles both dev and PyInstaller bundle)
# ---------------------------------------------------------------------------

def resource_path(relative: str) -> str:
    """
    Return absolute path to a resource.
    Works for both:
      - Development: relative to this file
      - PyInstaller one-file bundle: relative to sys._MEIPASS
    """
    if hasattr(sys, "_MEIPASS"):
        base = sys._MEIPASS  # type: ignore[attr-defined]
    else:
        base = os.path.dirname(os.path.abspath(__file__))
    return os.path.join(base, relative)


# Add project root so `db`, `storage`, `utils`, `api` are importable
_ROOT = os.path.dirname(os.path.abspath(__file__))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

# ---------------------------------------------------------------------------
# Imports (after path is set)
# ---------------------------------------------------------------------------

import webview  # type: ignore
from api import API
from version import APP_VERSION
import tray


def main():
    api = API()

    frontend_path = resource_path(os.path.join("frontend", "index.html"))

    window = webview.create_window(
        title="DB Manager",
        url=frontend_path,
        js_api=api,
        width=1280,
        height=800,
        min_size=(900, 600),
        resizable=True,
    )

    webview.start(
        func=tray.started,
        args=(window, APP_VERSION),
        debug=("--debug" in sys.argv),
    )


if __name__ == "__main__":
    main()
