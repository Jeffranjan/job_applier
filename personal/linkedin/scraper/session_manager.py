"""
personal/linkedin/scraper/session_manager.py
Cookie-based LinkedIn authentication with FULL human-like behavior.
Maximum stealth — LinkedIn cannot distinguish from real user.
"""

import json
import os
import random
import sys
import time
from urllib.parse import urlsplit

from playwright.sync_api import BrowserContext, Page, sync_playwright
from playwright.sync_api import Error as PlaywrightError
from playwright.sync_api import TimeoutError as PlaywrightTimeoutError

from engine.core.config import Config  # Used for HEADLESS setting
from engine.core.log import get_logger

log = get_logger(__name__)


# ── Realistic Chrome versions to rotate (only used as fallback UA) ──────────
CHROME_VERSIONS = [
    "131.0.0.0", "132.0.0.0", "133.0.0.0",
    "134.0.0.0", "135.0.0.0", "136.0.0.0",
]

# ── Realistic screen resolutions ──────────────────────────────────────────────
VIEWPORTS = [
    {"width": 1366, "height": 768},
    {"width": 1440, "height": 900},
    {"width": 1536, "height": 864},
    {"width": 1280, "height": 800},
    {"width": 1920, "height": 1080},
]


def get_random_user_agent() -> str:
    """Return a randomized but realistic Chrome user agent string"""
    version = random.choice(CHROME_VERSIONS)
    return (
        f"Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        f"AppleWebKit/537.36 (KHTML, like Gecko) "
        f"Chrome/{version} Safari/537.36"
    )


def get_random_viewport() -> dict:
    """Return a random realistic viewport"""
    return random.choice(VIEWPORTS)


# ── Minimal JS patch injected into every page ────────────────────────────────
# Real Chrome already provides authentic plugins, WebGL, CPU/RAM, and languages.
# Overriding WebGL/plugins with synthetic values triggers LinkedIn bot checks.
STEALTH_JS = """
Object.defineProperty(navigator, 'webdriver', {
    get: () => undefined,
    configurable: true
});
"""


def ensure_session_dir():
    os.makedirs(Config.get_session_dir(), exist_ok=True)


def save_cookies(context: BrowserContext):
    """Save browser cookies to profile-scoped cookie file"""
    ensure_session_dir()
    cookie_file = Config.get_cookie_file()
    cookies = [
        cookie for cookie in context.cookies()
        if _is_linkedin_host(cookie.get("domain", "").lstrip(".").lower())
    ]
    with open(cookie_file, "w", encoding="utf-8") as f:
        json.dump(cookies, f, indent=2)
    log.info(f"[Session] ✅ Cookies saved → {cookie_file}")


def load_cookies(context: BrowserContext) -> bool:
    """Load cookies from profile-scoped file. Returns True if loaded."""
    cookie_file = Config.get_cookie_file()
    if not os.path.exists(cookie_file):
        return False
    try:
        with open(cookie_file, encoding="utf-8") as f:
            cookies = json.load(f)
        if not isinstance(cookies, list) or not cookies:
            return False
        context.add_cookies(cookies)
        log.info(f"[Session] ✅ Cookies loaded from saved session ({Config.PROFILE_NAME})")
        return True
    except Exception as e:
        log.warning(f"[Session] ⚠️  Failed to load saved cookies ({e}) — removing stale file")
        try:
            os.remove(cookie_file)
        except OSError:
            pass
        return False


def _human_pause(min_s: float = 1.0, max_s: float = 3.0):
    """Random pause to mimic human thinking time"""
    time.sleep(random.uniform(min_s, max_s))


def resilient_goto(page: Page, url: str, timeout_ms: int = 45000, retries: int = 2) -> bool:
    """
    Navigate safely without failing on slow SPA analytics/assets.
    Uses wait_until='commit' to resolve server redirects quickly, then softly waits
    for DOMContentLoaded with retries on transient timeouts.
    """
    for attempt in range(1, retries + 1):
        try:
            page.goto(url, timeout=timeout_ms, wait_until="commit")
            try:
                page.wait_for_load_state("domcontentloaded", timeout=20000)
            except PlaywrightTimeoutError:
                pass
            return True
        except PlaywrightTimeoutError:
            log.warning(f"[Session] ⚠️  Navigation timeout ({timeout_ms // 1000}s) on attempt {attempt}/{retries}: {url[:60]}")
            if attempt < retries:
                time.sleep(2)
        except Exception as e:
            log.warning(f"[Session] ⚠️  Navigation error for {url[:60]}: {e}")
            return False
    return False


def _build_persistent_context(playwright, headless: bool = False):
    """
    Launch a persistent Chrome profile in session/<profile>/chrome_profile.
    Preserves localStorage, IndexedDB, service workers, and device tokens
    across runs so LinkedIn does not treat each run as a new device.
    """
    ensure_session_dir()
    profile_dir = Config.get_chrome_profile_dir()
    os.makedirs(profile_dir, exist_ok=True)

    common_args = [
        "--disable-blink-features=AutomationControlled",
        "--disable-infobars",
        "--no-sandbox",
        "--disable-dev-shm-usage",
    ]
    if not headless:
        common_args.append("--start-maximized")

    launch_kwargs = {
        "user_data_dir": profile_dir,
        "headless": headless,
        "args": common_args,
        "locale": "en-US",
        "timezone_id": "Asia/Kolkata",
        "color_scheme": "light",
    }
    if headless:
        # Never expose 'HeadlessChrome' in User-Agent when running headless
        launch_kwargs["viewport"] = {"width": 1440, "height": 900}
        launch_kwargs["user_agent"] = get_random_user_agent()
    else:
        launch_kwargs["no_viewport"] = True

    try:
        context = playwright.chromium.launch_persistent_context(
            channel="chrome",
            **launch_kwargs,
        )
        log.info(f"[Session] Using persistent real Chrome profile (headless={headless})")
    except Exception:
        context = playwright.chromium.launch_persistent_context(**launch_kwargs)
        log.info(f"[Session] Using persistent Chromium profile (headless={headless})")

    context.set_default_navigation_timeout(45000)
    context.set_default_timeout(30000)
    context.add_init_script(STEALTH_JS)
    page = context.pages[0] if context.pages else context.new_page()
    return context, page


def _build_login_context(playwright):
    """Backward-compatible helper opening visible persistent login context."""
    context, _page = _build_persistent_context(playwright, headless=False)
    return context, context


def _build_scrape_context(playwright, headless: bool | None = None):
    """Backward-compatible helper opening persistent scrape context."""
    use_headless = Config.HEADLESS if headless is None else headless
    context, _page = _build_persistent_context(playwright, headless=use_headless)
    return context, context


def _enter_pressed() -> bool:
    """Poll the interactive console without blocking Playwright."""
    if not sys.stdin.isatty():
        return False
    if os.name == "nt":
        import msvcrt

        return msvcrt.kbhit() and msvcrt.getwch() in ("\r", "\n")
    import select

    return bool(select.select([sys.stdin], [], [], 0)[0]) and not sys.stdin.readline().strip()


def _live_url(page: Page) -> str:
    try:
        return page.evaluate("window.location.href") or page.url
    except PlaywrightError:
        return page.url


def _is_linkedin_host(hostname: str) -> bool:
    return hostname == "linkedin.com" or hostname.endswith(".linkedin.com")


def _linkedin_path(url: str) -> str:
    parsed = urlsplit(url)
    if parsed.scheme == "https" and _is_linkedin_host(parsed.hostname or ""):
        return parsed.path
    return ""


def manual_login(page: Page, context: BrowserContext) -> Page:
    """Open LinkedIn login and return the tab where authentication is confirmed."""
    log.info("\n" + "=" * 60)
    log.info("🔐  FIRST TIME SETUP — MANUAL LOGIN REQUIRED")
    log.info("=" * 60)
    log.info("  ⚠️  A NEW browser window has opened (separate from your Chrome)")
    log.info("  ⚠️  Switch to THAT window and login there")
    log.info("")
    log.info("  Steps in the Playwright browser:")
    log.info("    1. Enter your LinkedIn email & password")
    log.info("    2. Click 'Sign in'")
    log.info("    3. Complete CAPTCHA / OTP / verification if asked")
    log.info("    4. WAIT until you see your LinkedIn FEED")
    log.info("")
    log.info("  This terminal will auto-detect when you are logged in.")
    log.info("=" * 60 + "\n")

    resilient_goto(page, "https://www.linkedin.com/login", timeout_ms=45000)
    _human_pause(1, 2)

    # ── Inject a BIG RED BANNER so user knows this is the right window ─
    try:
        page.evaluate("""
            const banner = document.createElement('div');
            banner.id = 'playwright-banner';
            banner.style.cssText = `
                position: fixed;
                top: 0; left: 0;
                width: 100%;
                background: #cc0000;
                color: white;
                font-size: 18px;
                font-weight: bold;
                text-align: center;
                padding: 14px;
                z-index: 999999;
                letter-spacing: 0.5px;
                box-shadow: 0 3px 10px rgba(0,0,0,0.4);
            `;
            banner.textContent = '⚠️  LOGIN HERE — This is the AUTOMATED BROWSER (not your regular Chrome)  ⚠️';
            document.body.prepend(banner);
            document.body.style.marginTop = '55px';
        """)
    except Exception:
        pass

    # Bring the Playwright browser to front
    try:
        page.bring_to_front()
    except Exception:
        pass

    log.info("[Session] Checking every 2 seconds. Press Enter for a recheck after you reach the feed.")

    observed_li_at = {
        cookie["value"] for cookie in context.cookies("https://www.linkedin.com")
        if cookie.get("name") == "li_at" and cookie.get("value")
    }
    deadline = time.monotonic() + 300
    verification_notice = False
    while time.monotonic() < deadline:
        pages = [(tab, _live_url(tab)) for tab in context.pages if not tab.is_closed()]
        if not pages:
            break
        feed_page = next((tab for tab, url in pages if _is_on_feed(url)), None)
        if feed_page is not None:
            save_cookies(context)
            log.info("[Session] Login detected and session saved.")
            return feed_page

        linkedin_tabs = [(tab, path) for tab, url in pages if (path := _linkedin_path(url))]
        verifying = any(path.startswith(("/checkpoint", "/challenge", "/onboarding")) for _, path in linkedin_tabs)
        if verifying and not verification_notice:
            log.info("[Session] Complete LinkedIn verification in the browser. Login checks will continue.")
        verification_notice = verifying

        current_li_at = {
            cookie["value"] for cookie in context.cookies("https://www.linkedin.com")
            if cookie.get("name") == "li_at" and cookie.get("value")
        }
        if not verifying and (_enter_pressed() or current_li_at - observed_li_at):
            observed_li_at = current_li_at
            candidate_page = linkedin_tabs[0][0] if linkedin_tabs else pages[0][0]
            resilient_goto(candidate_page, "https://www.linkedin.com/feed/", timeout_ms=30000)
            if _is_on_feed(_live_url(candidate_page)):
                save_cookies(context)
                log.info("[Session] Login detected and session saved.")
                return candidate_page
        time.sleep(2)

    raise RuntimeError("LinkedIn login could not be confirmed. Re-run session setup and wait for the feed.")


def _is_on_feed(url: str) -> bool:
    path = _linkedin_path(url)
    return path.lstrip("/").split("/", 1)[0] in ("feed", "mynetwork", "home")


def get_authenticated_browser():
    """
    Main entry point.
    Returns (playwright, browser_handle, context, page) — logged in & persistent.

    Flow:
    - Open persistent Chrome profile (session/chrome_profile)
    - Check if session is already active on /feed/; if not, seed session/cookies.json
    - If cookies are expired or redirected to login, open visible browser for manual login
    """
    playwright = sync_playwright().start()
    active_context = None

    try:
        # ── STEP 1: Open persistent profile and verify session ──────
        context, page = _build_persistent_context(playwright, headless=Config.HEADLESS)
        active_context = context

        # Seed persistent profile with cookies.json before first request if li_at isn't present yet
        cookie_file = Config.get_cookie_file()
        existing_cookies = context.cookies("https://www.linkedin.com")
        has_li_at = any(c.get("name") == "li_at" for c in existing_cookies)
        if not has_li_at and os.path.exists(cookie_file):
            log.info("[Session] Seeding persistent profile from cookies.json...")
            load_cookies(context)

        loaded = resilient_goto(page, "https://www.linkedin.com/feed/", timeout_ms=45000)
        _human_pause(2, 4)

        if _is_on_feed(page.url):
            save_cookies(context)
            log.info("[Session] ✅ Session active via persistent Chrome profile!")
            return playwright, context, context, page

        # If headless timed out (not redirected to login), retry in visible mode
        if (not loaded or "linkedin.com" not in page.url) and Config.HEADLESS:
            log.warning("[Session] ⚠️  Headless feed check timed out — retrying in visible Chrome...")
            context.close()
            active_context = None
            context, page = _build_persistent_context(playwright, headless=False)
            active_context = context
            loaded = resilient_goto(page, "https://www.linkedin.com/feed/", timeout_ms=45000)
            _human_pause(2, 4)
            if _is_on_feed(page.url):
                save_cookies(context)
                log.info("[Session] ✅ Session restored in visible Chrome!")
                return playwright, context, context, page

        # Session genuinely expired / logged out
        if os.path.exists(cookie_file):
            log.warning(f"[Session] ⚠️  Saved session expired ({page.url[:60]}). Re-login required...")
            try:
                os.remove(cookie_file)
            except OSError:
                pass

        if Config.is_non_interactive():
            raise RuntimeError(
                "LinkedIn session expired and NON_INTERACTIVE=true (Docker/cron) — cannot log in here. "
                "On your PC run:  python scripts/linkedin_login.py"
                + (f" --profile {Config.PROFILE_NAME}" if Config.PROFILE_NAME != "default" else "")
                + "  then re-run the container (session/ is mounted)."
            )

        # Ensure visible window for manual login
        if Config.HEADLESS:
            context.close()
            active_context = None
            context, page = _build_persistent_context(playwright, headless=False)
            active_context = context

        page = manual_login(page, context)

        # If user prefers headless scraping, restart in headless mode with refreshed profile
        if Config.HEADLESS:
            context.close()
            active_context = None
            log.info("[Session] Switching back to headless scrape profile...")
            context, page = _build_persistent_context(playwright, headless=True)
            active_context = context
            resilient_goto(page, "https://www.linkedin.com/feed/", timeout_ms=45000)
            _human_pause(2, 3)

        log.info("[Session] ✅ Persistent scrape session ready!")
        return playwright, context, context, page
    except Exception:
        if active_context is not None:
            try:
                active_context.close()
            except Exception:
                pass
        try:
            playwright.stop()
        except Exception:
            pass
        raise
