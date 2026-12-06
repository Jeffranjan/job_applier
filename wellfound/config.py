"""
wellfound/config.py
Configuration for the Wellfound Job Application Automator.
Reads from the shared .env at the project root.
"""

import os
from pathlib import Path
from dotenv import dotenv_values

# Read the shared root .env WITHOUT copying it into os.environ: os.environ must only ever hold real
# shell overrides, otherwise the default person's values would override a named profile's.
_ROOT = Path(__file__).resolve().parent.parent
_FILE_ENV = {k: (v or "") for k, v in dotenv_values(_ROOT / ".env").items()} if (_ROOT / ".env").is_file() else {}


def _getenv(key: str, default: str = "") -> str:
    """Shell env > root .env > default (root .env = the default profile's settings)."""
    if key in os.environ:
        return os.environ[key]
    val = _FILE_ENV.get(key)
    return default if val is None else val


def _bool(key: str, default: bool = True) -> bool:
    return _getenv(key, str(default)).strip().lower() in ("true", "1", "yes")

def _int(key: str, default: int = 0) -> int:
    try:
        return int(_getenv(key, str(default)))
    except ValueError:
        return default

def _list(key: str, default: str = "") -> list[str]:
    raw = _getenv(key, default).strip()
    return [x.strip() for x in raw.split(",") if x.strip()] if raw else []


class WellfoundConfig:
    # ── Wellfound Credentials ────────────────────────────────────
    EMAIL    = _getenv("WELLFOUND_EMAIL", "")
    PASSWORD = _getenv("WELLFOUND_PASSWORD", "")

    # ── Job Search Settings ──────────────────────────────────────
    # Role slugs from wellfound.com/role/<slug>
    DEFAULT_ROLE_SLUGS = (
        "devops-engineer,site-reliability-engineer,cloud-engineer,"
        "infrastructure-engineer,platform-engineer,devsecops-engineer,"
        "systems-engineer,release-engineer,cloud-architect,"
        "software-engineer,backend-engineer,full-stack-engineer,"
        "python-developer,golang-developer,distributed-systems-engineer,"
        "api-engineer,ai-engineer,generative-ai-engineer,"
        "ai-infrastructure-engineer,mlops-engineer,llm-engineer,"
        "machine-learning-engineer,applied-ai-engineer,data-engineer"
    )
    ROLE_SLUGS: list[str] = _list("WELLFOUND_ROLE_SLUGS", DEFAULT_ROLE_SLUGS)
    # Location slug: "worldwide", "remote", or specific country/city e.g. "india"
    LOCATION_SLUG: str = _getenv("WELLFOUND_LOCATION", "worldwide")

    # ── Filters ──────────────────────────────────────────────────
    MAX_TARGET_EXPERIENCE: float = float(_getenv("MAX_TARGET_EXPERIENCE", "3"))
    TARGET_ROLE_KEYWORDS: list[str] = _list(
        "TARGET_ROLE_KEYWORDS",
        "devops,sre,site reliability,cloud engineer,platform engineer,"
        "infrastructure engineer,devsecops,kubernetes,docker,terraform,"
        "ansible,ci/cd,prometheus,grafana,aws,gcp,azure,linux,bash,"
        "software engineer,backend engineer,full stack,python developer,"
        "golang,microservices,fastapi,rest api,redis,postgresql,"
        "generative ai,genai,llm,ai engineer,ai infrastructure,"
        "mlops,llmops,machine learning,langchain,rag,vector database"
    )

    # Job TITLE must contain one of these (whole words). Empty → derived from ROLE_SLUGS.
    TITLE_KEYWORDS: list[str] = _list("WF_TITLE_KEYWORDS", "")
    # Titles containing these are never applied to (added to the built-in seniority / non-engineering list)
    EXCLUDE_TITLE_KEYWORDS: list[str] = _list("WF_EXCLUDE_TITLE_KEYWORDS", "") or _list("EXCLUDE_TITLE_KEYWORDS", "")

    # ── Pipeline Mode ────────────────────────────────────────────
    # true  = Full: scrape → filter → auto-apply + email → send
    # false = Backlog mode: skip scraping → apply to saved jobs in MongoDB → AI email
    SCRAPE_MODE: bool = _bool("WF_SCRAPE_MODE", True)

    # ── Auto-Apply Settings ──────────────────────────────────────
    # Whether to click the Apply button on Wellfound natively
    AUTO_APPLY: bool = _bool("WF_AUTO_APPLY", True)
    # Short intro note sent with native Wellfound applications
    APPLY_NOTE_MAX_WORDS: int = _int("WF_APPLY_NOTE_MAX_WORDS", 80)

    # ── Email (for jobs that expose recruiter email in description) ──
    SMTP_HOST    = _getenv("SMTP_HOST", "smtp.gmail.com")
    SMTP_PORT    = _int("SMTP_PORT", 587)
    SMTP_EMAIL   = _getenv("SMTP_EMAIL", "")
    SMTP_PASSWORD= _getenv("SMTP_PASSWORD", "")

    # ── Candidate Profile & Identity ─────────────────────────────
    PROFILE_NAME: str = "default"
    YOUR_NAME      = _getenv("YOUR_NAME", "Candidate")
    YOUR_ROLE      = _getenv("YOUR_ROLE", "AI/ML Engineer")
    YOUR_SKILLS    = _getenv("YOUR_SKILLS", "Python, ML, Deep Learning")
    YOUR_EXPERIENCE= _getenv("YOUR_EXPERIENCE", "2.5+ years")
    YOUR_EDUCATION = _getenv("YOUR_EDUCATION", "")
    YOUR_LOCATION  = _getenv("YOUR_LOCATION", "")
    YOUR_VALUE_PROPOSITION = _getenv("YOUR_VALUE_PROPOSITION", "")
    YOUR_MOBILE    = _getenv("YOUR_MOBILE", "")
    YOUR_LINKEDIN  = _getenv("YOUR_LINKEDIN", "")
    YOUR_GITHUB    = _getenv("YOUR_GITHUB", "")
    YOUR_PORTFOLIO = _getenv("YOUR_PORTFOLIO", "")
    RESUME_PATH    = _getenv("RESUME_PATH", "assets/resume.pdf")

    # ── AI Providers (Bedrock / Gemini / Grok / Ollama) ──────────
    AI_PROVIDER     = _getenv("AI_PROVIDER", "bedrock").strip().lower()
    AI_FALLBACK_PROVIDER = _getenv("AI_FALLBACK_PROVIDER", "gemini").strip().lower()
    GEMINI_API_KEY  = _getenv("GEMINI_API_KEY", "")
    GEMINI_MODEL    = _getenv("GEMINI_MODEL", "gemini-2.5-flash")
    _raw_grok_key   = (_getenv("GROK_API_KEY", "") or _getenv("GROQ_API_KEY", "") or _getenv("XAI_API_KEY", "")).strip()
    GROK_API_KEY    = _raw_grok_key
    if _raw_grok_key.startswith("gsk_"):
        GROK_BASE_URL = _getenv("GROK_BASE_URL", "https://api.groq.com/openai/v1").rstrip("/")
        if "api.x.ai" in GROK_BASE_URL:
            GROK_BASE_URL = "https://api.groq.com/openai/v1"
        GROK_MODEL    = _getenv("GROK_MODEL", "openai/gpt-oss-120b").strip()
        if GROK_MODEL.startswith("grok-"):
            GROK_MODEL = "openai/gpt-oss-120b"
    else:
        GROK_MODEL      = _getenv("GROK_MODEL", "grok-2-latest").strip()
        GROK_BASE_URL   = _getenv("GROK_BASE_URL", "https://api.x.ai/v1").rstrip("/")
    OLLAMA_BASE_URL = _getenv("OLLAMA_BASE_URL", "http://localhost:11434")
    OLLAMA_MODEL    = _getenv("OLLAMA_MODEL", "gemma3:12b")

    # ── MongoDB ──────────────────────────────────────────────────
    MONGO_URI = _getenv("MONGO_URI", "mongodb://localhost:27017")
    MONGO_DB  = _getenv("MONGO_DB", "linkedin_scraper")  # shared DB
    # Wellfound uses separate collections
    WF_JOBS_COLLECTION    = "wf_scraped_jobs"
    WF_APPLIED_COLLECTION = "wf_applied_jobs"
    WF_EMAILS_COLLECTION  = "wf_extracted_emails"
    WF_SENT_COLLECTION    = "wf_sent_emails"

    # ── Safety Limits ────────────────────────────────────────────
    MAX_APPLIES_PER_DAY: int = _int("WF_MAX_APPLIES_PER_DAY", 40)
    APPLY_COOLDOWN_DAYS: int = _int("WF_APPLY_COOLDOWN_DAYS", 30)
    EMAIL_COOLDOWN_DAYS: int = _int("EMAIL_COOLDOWN_DAYS", 15)
    MAX_EMAILS_PER_DAY : int = _int("MAX_EMAILS_PER_DAY", 30)
    DELAY_BETWEEN_ACTIONS: int = _int("WF_DELAY_BETWEEN_ACTIONS", 4)  # seconds

    # ── Browser ──────────────────────────────────────────────────
    HEADLESS: bool = _bool("HEADLESS", True)

    @classmethod
    def load_profile(cls, profile_name: str | None = None):
        """Optionally load candidate profile overrides from profiles/<name>/profile.env."""
        if not profile_name or profile_name.strip() in ("", "default"):
            return
        prof_name = profile_name.strip().lower()
        import config as _root_config  # one source of truth for where profiles live
        prof_file = Path(_root_config.PROFILES_DIR) / prof_name / "profile.env"
        if not prof_file.is_file():
            print(f"[Config] ⚠️  Profile '{profile_name}' not found at {prof_file}")
            return
        vals = dotenv_values(prof_file)

        cls.PROFILE_NAME = prof_name
        # Identity, contact details, SMTP login, resume and DB come from the root loader, which never lets a
        # named profile inherit the default person's root .env values. A profile that omits e.g. YOUR_MOBILE
        # now gets an empty value — not someone else's number.
        from config import Config as _Base
        _Base.load(prof_name)
        for attr in ("YOUR_NAME", "YOUR_ROLE", "YOUR_SKILLS", "YOUR_EXPERIENCE", "YOUR_EDUCATION", "YOUR_LOCATION",
                     "YOUR_VALUE_PROPOSITION", "YOUR_MOBILE", "YOUR_LINKEDIN", "YOUR_GITHUB", "YOUR_PORTFOLIO",
                     "RESUME_PATH", "SMTP_HOST", "SMTP_PORT", "SMTP_EMAIL", "SMTP_PASSWORD", "MONGO_DB",
                     "TARGET_ROLE_KEYWORDS", "MAX_TARGET_EXPERIENCE"):
            if hasattr(_Base, attr):
                setattr(cls, attr, getattr(_Base, attr))
        ps = _Base.profile_setting
        cls.EMAIL = ps("WELLFOUND_EMAIL")
        cls.PASSWORD = ps("WELLFOUND_PASSWORD")
        cls.LOCATION_SLUG = ps("WELLFOUND_LOCATION", "worldwide")
        slugs = ps("WELLFOUND_ROLE_SLUGS")
        if slugs:
            cls.ROLE_SLUGS = [x.strip() for x in slugs.split(",") if x.strip()]
        elif not _Base.is_devops_track() and _Base.role_phrases():
            # no slugs configured → Wellfound role pages from the profile's own titles ("data analyst" → data-analyst)
            cls.ROLE_SLUGS = [ph.replace(" ", "-") for ph in _Base.role_phrases()]
        else:
            # built-in list — never the default person's root .env slugs
            cls.ROLE_SLUGS = [x.strip() for x in cls.DEFAULT_ROLE_SLUGS.split(",") if x.strip()]
        cls.TITLE_KEYWORDS = [x.strip() for x in ps("WF_TITLE_KEYWORDS").split(",") if x.strip()]
        cls.EXCLUDE_TITLE_KEYWORDS = [x.strip() for x in
                                      (ps("WF_EXCLUDE_TITLE_KEYWORDS") or ps("EXCLUDE_TITLE_KEYWORDS")).split(",") if x.strip()]
        if vals.get("WF_JOBS_COLLECTION"):
            cls.WF_JOBS_COLLECTION = str(vals["WF_JOBS_COLLECTION"]).strip()
        if vals.get("WF_APPLIED_COLLECTION"):
            cls.WF_APPLIED_COLLECTION = str(vals["WF_APPLIED_COLLECTION"]).strip()
        if vals.get("WF_EMAILS_COLLECTION"):
            cls.WF_EMAILS_COLLECTION = str(vals["WF_EMAILS_COLLECTION"]).strip()
        if vals.get("WF_SENT_COLLECTION"):
            cls.WF_SENT_COLLECTION = str(vals["WF_SENT_COLLECTION"]).strip()
        if vals.get("WF_MAX_APPLIES_PER_DAY"):
            try:
                cls.MAX_APPLIES_PER_DAY = int(vals["WF_MAX_APPLIES_PER_DAY"])
            except ValueError:
                pass
        if vals.get("WF_APPLY_NOTE_MAX_WORDS"):
            try:
                cls.APPLY_NOTE_MAX_WORDS = int(vals["WF_APPLY_NOTE_MAX_WORDS"])
            except ValueError:
                pass
        if vals.get("WF_DELAY_BETWEEN_ACTIONS"):
            try:
                cls.DELAY_BETWEEN_ACTIONS = int(vals["WF_DELAY_BETWEEN_ACTIONS"])
            except ValueError:
                pass

        print(f"[Config] 👤 Loaded candidate profile: '{cls.PROFILE_NAME}' ({cls.YOUR_NAME} | {cls.YOUR_ROLE})")
        print(f"[Config] 🎯 Wellfound roles ({len(cls.ROLE_SLUGS)}): {', '.join(cls.ROLE_SLUGS[:4])}...")
        print(f"[Config] 🗄️ Database: {cls.MONGO_DB} | Resume: {cls.RESUME_PATH}")

    @classmethod
    def display(cls, apply_only: bool = False, scrape_only: bool = False, limit: int | None = None, dry_run: bool = False):
        if scrape_only:
            mode = "🔍 SCRAPE-ONLY (Scrape Wellfound ➜ Save to MongoDB)"
        elif apply_only:
            mode = "⚡ APPLY-ONLY (Skip Scrape ➜ Apply Directly to Unapplied DB Jobs)"
        elif cls.SCRAPE_MODE:
            mode = "🟢 FULL PIPELINE (Scrape + Apply + Email)"
        else:
            mode = "🟡 BACKLOG MODE (Skip Scrape ➜ Apply to DB Jobs + Email)"

        max_app = limit if limit is not None else cls.MAX_APPLIES_PER_DAY
        print("=" * 55)
        print("📋 WELLFOUND CONFIGURATION")
        print("=" * 55)
        print(f"  Pipeline Mode    : {mode}")
        if dry_run:
            print("  Dry Run Mode     : 🧪 YES (Simulate applications without submitting)")
        print(f"  Profile          : {cls.PROFILE_NAME}")
        print(f"  Candidate        : {cls.YOUR_NAME} ({cls.YOUR_ROLE})")
        print(f"  Role Slugs       : {cls.ROLE_SLUGS[:3]}... ({len(cls.ROLE_SLUGS)} total)")
        print(f"  Location         : {cls.LOCATION_SLUG}")
        print(f"  Auto Apply       : {'✅ Yes' if cls.AUTO_APPLY else '❌ No'}")
        print(f"  Max Applies/Run  : {max_app}")
        print(f"  Apply Cooldown   : {cls.APPLY_COOLDOWN_DAYS} days")
        print(f"  Target Max Exp   : <= {cls.MAX_TARGET_EXPERIENCE} years")
        print(f"  Database         : {cls.MONGO_DB}")
        print(f"  MongoDB URI      : {cls.MONGO_URI}")
        print(f"  Resume           : {cls.RESUME_PATH}")
        print("=" * 55)

    @classmethod
    def validate(cls, scrape_mode: bool | None = None, check_smtp: bool = True, check_auth: bool = True) -> bool:
        errors = []
        if check_auth:
            if not cls.EMAIL:
                errors.append("WELLFOUND_EMAIL is required in .env")
            if not cls.PASSWORD:
                errors.append("WELLFOUND_PASSWORD is required in .env")
        if check_smtp:
            if not cls.SMTP_EMAIL:
                errors.append("SMTP_EMAIL is required (or pass --no-email)")
            if not cls.SMTP_PASSWORD:
                errors.append("SMTP_PASSWORD is required (or pass --no-email)")
        if errors:
            print("\n[Config] ❌ Missing required settings:")
            for e in errors:
                print(f"   • {e}")
            return False
        return True
