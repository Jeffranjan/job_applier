"""
wellfound/tools/save_session.py
────────────────────────────────────────────────────────
ONE-TIME SETUP: Save your Wellfound login session.

Run this script ONCE before using the main pipeline.
It opens a real browser window so you can log in manually.
Cookies are saved automatically — future runs are headless.

Usage:
    python wellfound/tools/save_session.py --profile <name>
────────────────────────────────────────────────────────
"""

import json
import os
import sys
import argparse
from pathlib import Path
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from wellfound.session.session_manager import (
    JOBS_URL, LOGIN_URL, USER_AGENT, get_target_save_file, launch_browser, wait_for_jobs_tab,
)


def parse_args():
    parser = argparse.ArgumentParser(description="Save Wellfound manual login session cookies")
    parser.add_argument(
        "--profile",
        type=str,
        default=os.environ.get("PROFILE", "default"),
        help="Profile name (e.g. devops, analyst) to save isolated cookies for",
    )
    return parser.parse_args()


def main():
    args = parse_args()
    prof = (args.profile or "default").strip().lower()
    session_file = get_target_save_file(prof)

    print("=" * 55)
    print(f"  Wellfound — One-Time Session Saver (Profile: {prof})")
    print("=" * 55)
    print("\n  Cookies will be saved to:")
    print(f"  {session_file}\n")
    print("  Steps:")
    print("  1. A Chrome browser will open")
    print("  2. Log in to Wellfound manually")
    print("  3. Once you see the jobs page, come back here")
    print("  4. Press ENTER — cookies are saved automatically")
    print("\n" + "=" * 55)
    input("\n  Press ENTER to open the browser...")

    with sync_playwright() as p:
        browser = launch_browser(
            p,
            headless=False,
            args=[
                "--disable-blink-features=AutomationControlled",
                "--start-maximized",
                "--no-sandbox",
            ]
        )
        context = browser.new_context(
            user_agent=USER_AGENT,
            viewport={"width": 1366, "height": 768},
            locale="en-US",
            timezone_id="Asia/Kolkata",
        )
        # Hide webdriver flag
        context.add_init_script("""
            Object.defineProperty(navigator, 'webdriver', { get: () => undefined });
            window.chrome = { runtime: {} };
        """)

        page = context.new_page()
        page.goto(LOGIN_URL)

        print("\n  [Browser opened] — Log in to Wellfound now.")
        print("  After you see the jobs/feed page, press ENTER here.\n")
        input("  Press ENTER after you are logged in...")

        if wait_for_jobs_tab(context) is None:
            active_page = page if not page.is_closed() else context.new_page()
            active_page.goto(JOBS_URL, wait_until="domcontentloaded", timeout=30000)
            if wait_for_jobs_tab(context) is None:
                print("  Session verification failed. Run again after signing in.")
                browser.close()
                return

        # Save cookies
        cookies = context.cookies()
        session_file.parent.mkdir(parents=True, exist_ok=True)
        session_file.write_text(json.dumps(cookies, indent=2))

        print(f"\n  Saved {len(cookies)} cookies to: {session_file.name}")
        print("  Session verified! You are logged in.")
        print(f"  python wellfound/main.py --profile {prof}")

        browser.close()


if __name__ == "__main__":
    main()
