"""
tools/export_cookies.py
─────────────────────────────────────────────────────────────
BACKUP LOGIN METHOD — Use this if the main pipeline login needs manual help.

How to use:
  1. Run this script:
        python tools/export_cookies.py
  2. Login to LinkedIn in the Playwright Chrome window that opens
  3. Wait for the tool to confirm the feed. Enter requests a recheck.
  4. Cookies are saved under the selected profile's session directory.
  5. Run the main pipeline with the same profile.
─────────────────────────────────────────────────────────────
"""

import argparse
import os
import sys

sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from config import Config


def export_via_playwright() -> bool:
    """
    Open Playwright with persistent Chrome profile, login once,
    and capture cookies into the active profile's session directory.
    """
    from playwright.sync_api import sync_playwright
    from scraper.session_manager import _build_persistent_context, manual_login

    try:
        with sync_playwright() as playwright:
            context, page = _build_persistent_context(playwright, headless=False)
            try:
                manual_login(page, context)
            finally:
                context.close()
        profile_flag = f" --profile {Config.PROFILE_NAME}" if Config.PROFILE_NAME != "default" else ""
        print(f"Now run: python main.py{profile_flag}")
        return True

    except Exception as e:
        print(f"❌ Error: {e}")
        return False


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="LinkedIn Cookie Export Tool")
    parser.add_argument("--profile", type=str, default=None, help="Profile name (e.g., devops)")
    args = parser.parse_args()
    if args.profile:
        Config.load(args.profile)

    print("=" * 55)
    print(f"  LinkedIn Cookie Export Tool (profile: {Config.PROFILE_NAME})")
    print("  Backup login method for job_applier")
    print("=" * 55)

    success = export_via_playwright()
    if not success:
        print("\n❌ Export failed. Please try running main.py directly.")
        sys.exit(1)
