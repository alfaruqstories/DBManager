"""
tray.py — macOS menu bar (status bar) integration for DB Manager.

Adds a persistent NSStatusItem to the macOS menu bar so the app can:
  - Live in the menu bar even when its main window is closed
  - Be reopened from the tray
  - Surface update notifications without the main window

Requires: pyobjc-framework-Cocoa (available on any macOS Python install).

Usage (from main.py):
    webview.start(func=tray.started, args=(window,), ...)
"""

import os
import sys
import threading

import objc
from AppKit import (
    NSApplication,
    NSMenu,
    NSMenuItem,
    NSObject,
    NSStatusBar,
    NSVariableStatusItemLength,
    NSImage,
    NSSize,
)
from Foundation import NSProcessInfo


# ---------------------------------------------------------------------------
# Module-level state (set once; accessed from menu callbacks)
# ---------------------------------------------------------------------------
_window = None          # pywebview Window object
_status_item = None     # NSStatusItem (the tray icon)
_tray_actions = None    # NSObject that receives menu callbacks
_setup_obj = None       # Kept alive so GC doesn't collect it
_delegate = None        # Window delegate (kept alive)
_version = "1.0.0"
_update_info = None     # Latest {has_update, latest, url} from updater


# ---------------------------------------------------------------------------
# ObjC classes — must be NSObject subclasses for the ObjC runtime
# ---------------------------------------------------------------------------

class _TrayActions(NSObject):
    """Receives menu action callbacks on the main thread."""

    def openApp_(self, sender):
        if _window:
            _window.show()

    def quitApp_(self, sender):
        NSApplication.sharedApplication().terminate_(None)

    def checkUpdates_(self, sender):
        # Run in background so the menu doesn't freeze
        threading.Thread(target=_run_update_check, daemon=True).start()


class _TraySetup(NSObject):
    """
    Scheduled via performSelectorOnMainThread so all AppKit calls happen
    on the correct thread (the started() callback runs in a daemon thread).
    """

    def run_(self, _):
        global _status_item, _tray_actions
        _tray_actions = _TrayActions.alloc().init()

        sb = NSStatusBar.systemStatusBar()
        _status_item = sb.statusItemWithLength_(NSVariableStatusItemLength)

        _apply_icon()
        _build_menu()


class _WindowDelegate(NSObject):
    """
    NSWindowDelegate: intercepts the red-X close button.
    Returns NO so the window is only hidden, not destroyed —
    the app stays alive in the menu bar.
    """

    def windowShouldClose_(self, sender):
        sender.orderOut_(None)   # hide the window
        return False             # prevent actual close/destroy


# ---------------------------------------------------------------------------
# Icon helpers
# ---------------------------------------------------------------------------

def _apply_icon():
    """Set the status item icon. Uses SF Symbols on macOS 11+, else text."""
    img = _sf_symbol("cylinder.split.1x2", "DB Manager") or _bundled_icon()
    if img:
        img.setTemplate_(True)   # auto-adapts to light / dark menu bar
        _status_item.button().setImage_(img)
    else:
        _status_item.button().setTitle_("DB")


def _sf_symbol(name: str, description: str):
    """Load an SF Symbol image (macOS 11+). Returns None on older macOS."""
    try:
        img = NSImage.imageWithSystemSymbolName_accessibilityDescription_(
            name, description
        )
        return img
    except AttributeError:
        return None


def _bundled_icon():
    """Load a PNG icon from frontend/icons/tray.png if present."""
    base = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
    path = os.path.join(base, "frontend", "icons", "tray.png")
    if os.path.exists(path):
        img = NSImage.alloc().initWithContentsOfFile_(path)
        if img:
            img.setSize_(NSSize(18, 18))
            return img
    return None


# ---------------------------------------------------------------------------
# Menu helpers
# ---------------------------------------------------------------------------

def _build_menu(update_info=None):
    """Build (or rebuild) the tray menu. Called on the main thread."""
    menu = NSMenu.alloc().init()
    menu.setAutoenablesItems_(False)

    def _item(title, action, key="", enabled=True):
        it = NSMenuItem.alloc().initWithTitle_action_keyEquivalent_(
            title, action, key
        )
        it.setTarget_(_tray_actions)
        it.setEnabled_(enabled)
        return it

    menu.addItem_(_item("Open DB Manager", "openApp_"))
    menu.addItem_(NSMenuItem.separatorItem())

    # Version / update state
    if update_info and update_info.get("has_update"):
        latest = update_info.get("latest", "?")
        up_item = _item(f"Update to v{latest} available \u2192", "checkUpdates_")
        menu.addItem_(up_item)
    else:
        ver_item = NSMenuItem.alloc().initWithTitle_action_keyEquivalent_(
            f"DB Manager v{_version}", "", ""
        )
        ver_item.setEnabled_(False)
        menu.addItem_(ver_item)

        menu.addItem_(_item("Check for Updates", "checkUpdates_"))

    menu.addItem_(NSMenuItem.separatorItem())
    menu.addItem_(_item("Quit", "quitApp_", "q"))

    _status_item.setMenu_(menu)


# ---------------------------------------------------------------------------
# Update check (background thread → main thread for menu refresh)
# ---------------------------------------------------------------------------

class _MenuRefresh(NSObject):
    """Scheduled on main thread to rebuild the menu after an update check."""

    def run_(self, _):
        _build_menu(_update_info)


_refresh_obj = None


def _run_update_check():
    global _update_info, _refresh_obj
    try:
        from updater import check_for_updates
        _update_info = check_for_updates()

        if _status_item:
            _refresh_obj = _MenuRefresh.alloc().init()
            _refresh_obj.performSelectorOnMainThread_withObject_waitUntilDone_(
                "run:", None, False
            )
    except Exception:
        pass


# ---------------------------------------------------------------------------
# Window close interception
# ---------------------------------------------------------------------------

def _intercept_window_close(window):
    """
    Try to attach _WindowDelegate to the underlying NSWindow so clicking
    the red X hides the window rather than terminating the process.

    Accesses PyWebView internals — degrades gracefully if the structure changes.
    """
    global _delegate
    try:
        ns_win = None
        # PyWebView 4.x / 5.x cocoa backend stores NSWindow on _window._window
        inner = getattr(window, "_window", None)
        if inner is not None:
            for attr in ("window", "_window", "nswindow"):
                candidate = getattr(inner, attr, None)
                if candidate is not None:
                    ns_win = candidate
                    break
        if ns_win is None:
            return
        _delegate = _WindowDelegate.alloc().init()
        ns_win.setDelegate_(_delegate)
    except Exception:
        pass   # Graceful degradation


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

def started(window, version: str = "1.0.0"):
    """
    Entry point called from webview.start(func=..., args=...).

    Runs in a PyWebView daemon thread — schedules all AppKit work on the
    main thread via performSelectorOnMainThread.
    """
    global _window, _version, _setup_obj

    _window = window
    _version = version

    # Fix the process name shown in some macOS UI surfaces.
    # Full dock-name fix requires a .app bundle (PyInstaller handles this).
    try:
        NSProcessInfo.processInfo().setProcessName_("DB Manager")
    except Exception:
        pass

    # Create the status bar item on the main AppKit thread
    _setup_obj = _TraySetup.alloc().init()
    _setup_obj.performSelectorOnMainThread_withObject_waitUntilDone_(
        "run:", None, False
    )

    # Intercept window close -> hide
    _intercept_window_close(window)

    # Background update check on startup (non-blocking)
    threading.Thread(target=_run_update_check, daemon=True).start()
