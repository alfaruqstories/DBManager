#!/usr/bin/env python3
"""
Legacy Streamlit entry point kept only to stop accidental use.

The supported application runtime is the desktop app launched from `main.py`.
"""

import sys


_MESSAGE = """\
The old Streamlit prototype has been retired.

It is no longer a supported entry point because it used a separate legacy
storage path under ~/DBManagerData.

Run the desktop app instead:
  python3 main.py
"""


def main() -> int:
    sys.stderr.write(_MESSAGE)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
