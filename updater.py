"""
updater.py — Background update checker for DB Manager.

Checks the GitHub Releases API for a newer version.
Returns structured result so the caller (api.py or tray.py) can decide
how to surface the update (tray menu item, frontend banner, etc.).
"""

import json
import urllib.request
import urllib.error
from version import APP_VERSION, GITHUB_RELEASES_API


def _parse_version(v: str) -> tuple:
    """Parse 'v1.2.3' or '1.2.3' into (1, 2, 3)."""
    try:
        return tuple(int(x) for x in v.lstrip("v").split("."))
    except (ValueError, AttributeError):
        return (0, 0, 0)


def check_for_updates() -> dict:
    """
    Fetch the latest GitHub release and compare with APP_VERSION.

    Returns:
        {
            "has_update": bool,
            "current":    "1.0.0",
            "latest":     "1.1.0" | None,
            "url":        "https://github.com/.../releases/tag/v1.1.0" | None,
            "error":      str | None,
        }
    """
    result = {
        "has_update": False,
        "current": APP_VERSION,
        "latest": None,
        "url": None,
        "error": None,
    }

    if not GITHUB_RELEASES_API:
        result["error"] = "No update endpoint configured"
        return result

    try:
        req = urllib.request.Request(
            GITHUB_RELEASES_API,
            headers={"User-Agent": f"DBManager/{APP_VERSION}"},
        )
        with urllib.request.urlopen(req, timeout=8) as resp:
            data = json.loads(resp.read().decode())

        latest_tag = data.get("tag_name", "")
        html_url = data.get("html_url", "")

        result["latest"] = latest_tag.lstrip("v")
        result["url"] = html_url
        result["has_update"] = (
            _parse_version(latest_tag) > _parse_version(APP_VERSION)
        )

    except urllib.error.URLError as e:
        result["error"] = f"Network error: {e.reason}"
    except json.JSONDecodeError:
        result["error"] = "Malformed response from update server"
    except Exception as e:
        result["error"] = str(e)

    return result
