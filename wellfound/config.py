"""
wellfound/config.py
Configuration for the Wellfound Job Application Automator.
Reads from the shared .env at the project root.
"""

import os
from pathlib import Path
from dotenv import load_dotenv

# Load shared root .env
_ROOT = Path(__file__).resolve().parent.parent
load_dotenv(_ROOT / ".env")

def _bool(key: str, default: bool = True) -> bool:
    return os.getenv(key, str(default)).strip().lower() in ("true", "1", "yes")

def _int(key: str, default: int = 0) -> int:
    try:
        return int(os.getenv(key, str(default)))
    except ValueError:
        return default

def _list(key: str, default: str = "") -> list[str]:
    raw = os.getenv(key, default).strip()
    return [x.strip() for x in raw.split(",") if x.strip()] if raw else []


class WellfoundConfig:
    # ── Wellfound Credentials ────────────────────────────────────
    EMAIL    = os.getenv("WELLFOUND_EMAIL", "")
    PASSWORD = os.getenv("WELLFOUND_PASSWORD", "")

    # ── Job Search Settings ──────────────────────────────────────
    # Role slugs from wellfound.com/role/<slug>
    ROLE_SLUGS: list[str] = _list(
        "WELLFOUND_ROLE_SLUGS",
        "devops-engineer,site-reliability-engineer,cloud-engineer,"
        "infrastructure-engineer,platform-engineer,devsecops-engineer,"
        "systems-engineer,release-engineer,cloud-architect,"
        "software-engineer,backend-engineer,full-stack-engineer,"
        "python-developer,golang-developer,distributed-systems-engineer,"
        "api-engineer,ai-engineer,generative-ai-engineer,"
        "ai-infrastructure-engineer,mlops-engineer,llm-engineer,"
        "machine-learning-engineer,applied-ai-engineer,data-engineer"
    )
    # Location slug: "worldwide", "remote", or specific country/city e.g. "india"
    LOCATION_SLUG: str = os.getenv("WELLFOUND_LOCATION", "worldwide")

    # ── Filters ──────────────────────────────────────────────────
    MAX_TARGET_EXPERIENCE: float = float(os.getenv("MAX_TARGET_EXPERIENCE", "3"))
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
    SMTP_HOST    = os.getenv("SMTP_HOST", "smtp.gmail.com")
    SMTP_PORT    = _int("SMTP_PORT", 587)
    SMTP_EMAIL   = os.getenv("SMTP_EMAIL", "")
    SMTP_PASSWORD= os.getenv("SMTP_PASSWORD", "")

    # ── Candidate Profile & Identity ─────────────────────────────
    PROFILE_NAME: str = "default"
    YOUR_NAME      = os.getenv("YOUR_NAME", "Candidate")
    YOUR_ROLE      = os.getenv("YOUR_ROLE", "AI/ML Engineer")
    YOUR_SKILLS    = os.getenv("YOUR_SKILLS", "Python, ML, Deep Learning")
    YOUR_EXPERIENCE= os.getenv("YOUR_EXPERIENCE", "2.5+ years")
    YOUR_EDUCATION = os.getenv("YOUR_EDUCATION", "")
    YOUR_LOCATION  = os.getenv("YOUR_LOCATION", "")
    YOUR_VALUE_PROPOSITION = os.getenv("YOUR_VALUE_PROPOSITION", "")
    YOUR_MOBILE    = os.getenv("YOUR_MOBILE", "")
    YOUR_LINKEDIN  = os.getenv("YOUR_LINKEDIN", "")
    YOUR_GITHUB    = os.getenv("YOUR_GITHUB", "")
    YOUR_PORTFOLIO = os.getenv("YOUR_PORTFOLIO", "")
    RESUME_PATH    = os.getenv("RESUME_PATH", "assets/resume.pdf")

    # ── AI Providers (Bedrock / Gemini / Grok / Ollama) ──────────
    AI_PROVIDER     = os.getenv("AI_PROVIDER", "bedrock").strip().lower()
    AI_FALLBACK_PROVIDER = os.getenv("AI_FALLBACK_PROVIDER", "gemini").strip().lower()
    GEMINI_API_KEY  = os.getenv("GEMINI_API_KEY", "")
    GEMINI_MODEL    = os.getenv("GEMINI_MODEL", "gemini-2.5-flash")
    _raw_grok_key   = (os.getenv("GROK_API_KEY", "") or os.getenv("GROQ_API_KEY", "") or os.getenv("XAI_API_KEY", "")).strip()
    GROK_API_KEY    = _raw_grok_key
    if _raw_grok_key.startswith("gsk_"):
        GROK_BASE_URL = os.getenv("GROK_BASE_URL", "https://api.groq.com/openai/v1").rstrip("/")
        if "api.x.ai" in GROK_BASE_URL:
            GROK_BASE_URL = "https://api.groq.com/openai/v1"
        GROK_MODEL    = os.getenv("GROK_MODEL", "openai/gpt-oss-120b").strip()
        if GROK_MODEL.startswith("grok-"):
            GROK_MODEL = "openai/gpt-oss-120b"
    else:
        GROK_MODEL      = os.getenv("GROK_MODEL", "grok-2-latest").strip()
        GROK_BASE_URL   = os.getenv("GROK_BASE_URL", "https://api.x.ai/v1").rstrip("/")
    OLLAMA_BASE_URL = os.getenv("OLLAMA_BASE_URL", "http://localhost:11434")
    OLLAMA_MODEL    = os.getenv("OLLAMA_MODEL", "gemma3:12b")

    # ── MongoDB ──────────────────────────────────────────────────
    MONGO_URI = os.getenv("MONGO_URI", "mongodb://localhost:27017")
    MONGO_DB  = os.getenv("MONGO_DB", "linkedin_scraper")  # shared DB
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
        prof_file = _ROOT / "profiles" / prof_name / "profile.env"
        if not prof_file.is_file():
            print(f"[Config] ⚠️  Profile '{profile_name}' not found at {prof_file}")
            return
        from dotenv import dotenv_values
        vals = dotenv_values(prof_file)

        cls.PROFILE_NAME = prof_name
        if vals.get("YOUR_NAME"):
            cls.YOUR_NAME = str(vals["YOUR_NAME"]).strip()
        if vals.get("YOUR_ROLE"):
            cls.YOUR_ROLE = str(vals["YOUR_ROLE"]).strip()
        if vals.get("YOUR_SKILLS"):
            cls.YOUR_SKILLS = str(vals["YOUR_SKILLS"]).strip()
        if vals.get("YOUR_EXPERIENCE"):
            cls.YOUR_EXPERIENCE = str(vals["YOUR_EXPERIENCE"]).strip()
        if vals.get("YOUR_EDUCATION"):
            cls.YOUR_EDUCATION = str(vals["YOUR_EDUCATION"]).strip()
        if vals.get("YOUR_LOCATION"):
            cls.YOUR_LOCATION = str(vals["YOUR_LOCATION"]).strip()
        if vals.get("YOUR_VALUE_PROPOSITION"):
            cls.YOUR_VALUE_PROPOSITION = str(vals["YOUR_VALUE_PROPOSITION"]).strip()
        if vals.get("YOUR_MOBILE"):
            cls.YOUR_MOBILE = str(vals["YOUR_MOBILE"]).strip()
        if vals.get("YOUR_LINKEDIN"):
            cls.YOUR_LINKEDIN = str(vals["YOUR_LINKEDIN"]).strip()
        if vals.get("YOUR_GITHUB"):
            cls.YOUR_GITHUB = str(vals["YOUR_GITHUB"]).strip()
        if vals.get("YOUR_PORTFOLIO"):
            cls.YOUR_PORTFOLIO = str(vals["YOUR_PORTFOLIO"]).strip()
        if vals.get("RESUME_PATH"):
            cls.RESUME_PATH = str(vals["RESUME_PATH"]).strip()
        if vals.get("SMTP_EMAIL"):
            cls.SMTP_EMAIL = str(vals["SMTP_EMAIL"]).strip()
        if vals.get("SMTP_PASSWORD"):
            cls.SMTP_PASSWORD = str(vals["SMTP_PASSWORD"]).strip()
        if vals.get("TARGET_ROLE_KEYWORDS"):
            cls.TARGET_ROLE_KEYWORDS = [x.strip() for x in str(vals["TARGET_ROLE_KEYWORDS"]).split(",") if x.strip()]
        if vals.get("MAX_TARGET_EXPERIENCE"):
            try:
                cls.MAX_TARGET_EXPERIENCE = float(vals["MAX_TARGET_EXPERIENCE"])
            except ValueError:
                pass

        # Wellfound-specific overrides
        if vals.get("WELLFOUND_EMAIL"):
            cls.EMAIL = str(vals["WELLFOUND_EMAIL"]).strip()
        if vals.get("WELLFOUND_PASSWORD"):
            cls.PASSWORD = str(vals["WELLFOUND_PASSWORD"]).strip()
        if vals.get("WELLFOUND_ROLE_SLUGS"):
            cls.ROLE_SLUGS = [x.strip() for x in str(vals["WELLFOUND_ROLE_SLUGS"]).split(",") if x.strip()]
        if vals.get("WF_TITLE_KEYWORDS"):
            cls.TITLE_KEYWORDS = [x.strip() for x in str(vals["WF_TITLE_KEYWORDS"]).split(",") if x.strip()]
        excl = vals.get("WF_EXCLUDE_TITLE_KEYWORDS") or vals.get("EXCLUDE_TITLE_KEYWORDS")
        if excl:
            cls.EXCLUDE_TITLE_KEYWORDS = [x.strip() for x in str(excl).split(",") if x.strip()]
        if vals.get("WELLFOUND_LOCATION"):
            cls.LOCATION_SLUG = str(vals["WELLFOUND_LOCATION"]).strip()
        if vals.get("MONGO_DB"):
            cls.MONGO_DB = str(vals["MONGO_DB"]).strip()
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
        if check_auth and not (cls.EMAIL and cls.PASSWORD):
            from wellfound.session.session_manager import get_session_file

            if not get_session_file(cls.PROFILE_NAME).is_file():
                errors.append(
                    "Run python wellfound/tools/save_session.py "
                    f"--profile {cls.PROFILE_NAME}, or configure WELLFOUND_EMAIL and WELLFOUND_PASSWORD"
                )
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
