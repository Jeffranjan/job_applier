"""
personal/wellfound/session/session_manager.py
Session management for Wellfound.
Handles cookie saving/loading and authentication.
"""

import json
import os
from pathlib import Path
from urllib.parse import urlsplit

from playwright.sync_api import sync_playwright
from playwright.sync_api import Error as PlaywrightError

from engine.core.log import get_logger
from engine.core.paths import data_path

log = get_logger(__name__)

# WELLFOUND_SESSION_DIR lets Docker keep cookies on a mounted volume (default: this folder)
SESSION_DIR = Path(os.environ.get("WELLFOUND_SESSION_DIR") or data_path("session", "wellfound"))
SESSION_FILE = SESSION_DIR / "wf_cookies.json"
LOGIN_URL = "https://wellfound.com/login"
JOBS_URL = "https://wellfound.com/jobs"

USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/124.0.0.0 Safari/537.36"
)


def get_session_file(profile: str = "default") -> Path:
    """Find the best matching cookie file for the active profile."""
    target = get_target_save_file(profile)
    if target.is_file():
        return target
    legacy_paths = [Path(data_path("wellfound", "session", target.name))]
    prof = (profile or "default").strip().lower()
    if prof not in ("default", ""):
        legacy_paths.append(Path(data_path("session", prof, "wf_cookies.json")))
    return next((path for path in legacy_paths if path.is_file()), target)


def get_target_save_file(profile: str = "default") -> Path:
    """Determine where to save newly acquired session cookies."""
    prof = (profile or "default").strip().lower()
    if prof not in ("default", ""):
        return SESSION_DIR / f"wf_cookies_{prof}.json"
    return SESSION_FILE


def launch_browser(playwright, *, headless: bool, args: list[str]):
    """Use installed Chrome for visible host sessions when available."""
    non_interactive = os.environ.get("NON_INTERACTIVE", "").strip().lower() in ("1", "true", "yes")
    if not headless and not non_interactive:
        try:
            return playwright.chromium.launch(channel="chrome", headless=False, args=args)
        except PlaywrightError:
            pass
    return playwright.chromium.launch(headless=headless, args=args)


def _is_jobs_url(url: str) -> bool:
    parsed = urlsplit(url)
    return (
        parsed.scheme == "https"
        and parsed.hostname in ("wellfound.com", "www.wellfound.com")
        and parsed.path.lstrip("/").split("/", 1)[0] == "jobs"
    )


def wait_for_jobs_tab(context, *, timeout_ms: int = 5_000):
    """Wait for any live tab to reach jobs, including SPA navigation after sign-in."""
    stable_page = None
    stable_polls = 0
    for _ in range(max(1, (timeout_ms + 249) // 250)):
        pages = [page for page in context.pages if not page.is_closed()]
        if not pages:
            return None
        jobs_page = None
        for page in pages:
            try:
                if _is_jobs_url(page.evaluate("window.location.href") or page.url):
                    jobs_page = page
                    break
            except PlaywrightError:
                continue
        if jobs_page is not None and jobs_page is stable_page:
            stable_polls += 1
            if stable_polls == 3:
                return jobs_page
        else:
            stable_page = jobs_page
            stable_polls = 0
        try:
            pages[0].wait_for_timeout(250)
        except PlaywrightError:
            continue
    return None


def get_authenticated_browser(email: str = "", password: str = "", headless: bool = True, profile: str = "default"):
    """
    Launches browser and authenticates with Wellfound.
    Supports profile-isolated session cookies (e.g. devops, analyst).
    Returns: (playwright, browser, context, page)
    """
    session_file = get_session_file(profile)
    save_file = get_target_save_file(profile)

    playwright = sync_playwright().start()

    browser = launch_browser(
        playwright,
        headless=headless,
        args=[
            "--disable-blink-features=AutomationControlled",
            "--no-sandbox",
        ],
    )

    context = browser.new_context(
        user_agent=USER_AGENT,
        viewport={"width": 1366, "height": 768},
        locale="en-US",
        timezone_id="Asia/Kolkata",
    )

    context.add_init_script("""
        Object.defineProperty(navigator, 'webdriver', { get: () => undefined });
        window.chrome = { runtime: {} };
    """)

    # 1. Try saved cookies
    if session_file.exists():
        try:
            cookies = json.loads(session_file.read_text(encoding="utf-8"))
            context.add_cookies(cookies)
            log.info(f"[Wellfound Session] Loaded {len(cookies)} saved cookies from {session_file.name} (profile: {profile})")
        except Exception as e:
            log.info(f"[Wellfound Session] ⚠️ Could not load cookies from {session_file.name}: {e}")

    page = context.new_page()

    # 2. Verify login by navigating to jobs page
    try:
        page.goto(JOBS_URL, wait_until="domcontentloaded", timeout=30000)
        authenticated_page = wait_for_jobs_tab(context)
        if authenticated_page is not None:
            log.info(f"[Wellfound Session] ✅ Authenticated via existing session ({session_file.name})!")
            return playwright, browser, context, authenticated_page
    except Exception as e:
        log.info(f"[Wellfound Session] ⚠️ Session check error: {e}")

    # 3. If not logged in and credentials provided, attempt automated login
    log.info(f"[Wellfound Session] ⚠️ Not logged in or session expired for profile '{profile}'.")
    if email and password:
        log.info(f"[Wellfound Session] Attempting login with {email}...")
        try:
            page.goto(LOGIN_URL, wait_until="domcontentloaded", timeout=30000)
            page.fill('input[type="email"], input[name="user[email]"], #user_email', email)
            page.fill('input[type="password"], input[name="user[password]"], #user_password', password)
            page.click('button[type="submit"], input[type="submit"]')
            authenticated_page = wait_for_jobs_tab(context, timeout_ms=10_000)
            if authenticated_page is not None:
                cookies = context.cookies()
                save_file.parent.mkdir(parents=True, exist_ok=True)
                save_file.write_text(json.dumps(cookies, indent=2), encoding="utf-8")
                log.info(f"[Wellfound Session] ✅ Logged in and saved {len(cookies)} cookies to {save_file.name}")
                return playwright, browser, context, authenticated_page
        except Exception as err:
            log.info(f"[Wellfound Session] Automated login attempt error: {err}")

    # If headless is True and not logged in, warn user to run save_session.py
    if headless:
        prof_flag = f" --profile {profile}" if profile != "default" else ""
        log.info(f"[Wellfound Session] ❌ Headless session not authenticated for profile '{profile}'.")
        log.info(f"[Wellfound Session] 💡 Tip: Run 'python scripts/wellfound_login.py{prof_flag}' in visible mode first.")

    return playwright, browser, context, page
