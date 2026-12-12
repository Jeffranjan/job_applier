"""
scripts/linkedin_login.py
─────────────────────────────────────────────────────────────
BACKUP LOGIN METHOD — Use this if the main pipeline login needs manual help.

How to use:
  1. Run this script:
        python scripts/linkedin_login.py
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
from engine.core.config import Config
from engine.core.log import get_logger

log = get_logger(__name__)


def export_via_playwright() -> bool:
    """
    Open Playwright with persistent Chrome profile, login once,
    and capture cookies into the active profile's session directory.
    """
    from playwright.sync_api import sync_playwright

    from personal.linkedin.scraper.session_manager import _build_persistent_context, manual_login

    try:
        with sync_playwright() as playwright:
            context, page = _build_persistent_context(playwright, headless=False)
            try:
                manual_login(page, context)
            finally:
                context.close()
        profile_flag = f" --profile {Config.PROFILE_NAME}" if Config.PROFILE_NAME != "default" else ""
        log.info(f"Now run: python main.py{profile_flag}")
        return True

    except Exception as e:
        log.info(f"❌ Error: {e}")
        return False


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="LinkedIn Cookie Export Tool")
    parser.add_argument("--profile", type=str, default=None, help="Profile name (e.g., devops)")
    args = parser.parse_args()
    if args.profile:
        Config.load(args.profile)
    from engine.core.run_lock import hold_run_lock
    hold_run_lock("linkedin", Config.PROFILE_NAME)     # its Chrome profile can't be open in a running LinkedIn run

    log.info("=" * 55)
    log.info(f"  LinkedIn Cookie Export Tool (profile: {Config.PROFILE_NAME})")
    log.info("  Backup login method for job_applier")
    log.info("=" * 55)

    success = export_via_playwright()
    if not success:
        log.info("\n❌ Export failed. Please try running main.py directly.")
        sys.exit(1)
