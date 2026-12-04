"""
config.py - Central & multi-profile configuration loader.
Loads shared infrastructure keys from root .env and optional per-user overrides
from profiles/<name>/profile.env (via --profile <name> or PROFILE env var).
"""

import os
from dotenv import dotenv_values

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
ROOT_ENV_PATH = os.path.join(BASE_DIR, ".env")
PROFILES_DIR = os.path.join(BASE_DIR, "profiles")

# Snapshot shell-exported env vars before reading .env files so shell overrides still win
_INITIAL_SHELL_ENV = dict(os.environ)


def list_available_profiles() -> list[str]:
    """Return profile names found under profiles/ (excluding _template)."""
    if not os.path.isdir(PROFILES_DIR):
        return []
    profiles = []
    for entry in sorted(os.listdir(PROFILES_DIR)):
        if entry.startswith("_"):
            continue
        env_file = os.path.join(PROFILES_DIR, entry, "profile.env")
        if os.path.isfile(env_file):
            profiles.append(entry)
    return profiles


class Config:
    # Date filter map for LinkedIn URL param
    SCRAPE_DAYS_TO_LINKEDIN_FILTER: dict = {
        7: "past-week",
        14: "past-2-weeks",
        30: "past-month",
    }

    PROFILE_NAME: str = "default"
    LINKEDIN_SEARCH_QUERIES: list[str] = []
    LINKEDIN_HASHTAGS: list[str] = []
    LINKEDIN_SCRAPE_DAYS: int = 7
    MAX_POSTS_PER_SEARCH: int = 50
    SCROLL_PAUSE_TIME: float = 3.0
    HEADLESS: bool = False

    YOUR_NAME: str = "Candidate"
    YOUR_ROLE: str = "Software / Tech Professional"
    YOUR_SKILLS: str = ""
    YOUR_EXPERIENCE: str = "2 years"
    YOUR_EDUCATION: str = ""
    YOUR_LOCATION: str = ""
    YOUR_VALUE_PROPOSITION: str = ""
    YOUR_NOTICE_PERIOD: str = ""

    # ─── SCREENING / JOB-FORM ANSWERS (Naukri & other apply forms) ───
    YOUR_ALTERNATE_MOBILE: str = ""
    YOUR_ALTERNATE_EMAIL: str = ""
    CURRENT_CTC: str = ""
    EXPECTED_CTC: str = ""
    NOTICE_PERIOD: str = ""
    HIGHEST_QUALIFICATION: str = ""
    CURRENT_COMPANY: str = ""
    GRADUATION_YEAR: str = ""
    CURRENT_LOCATION: str = ""
    OFFERS_IN_HAND: str = "0"
    RELEVANT_EXPERIENCE: str = ""
    HAS_PF: bool = True
    WILLING_TO_RELOCATE: bool = True
    OTHER_SKILL_YEARS: str = "1"

    _ENV: dict = {}
    MAX_TARGET_EXPERIENCE: float = 3.0
    TARGET_ROLE_KEYWORDS: list[str] = []
    EXCLUDE_TITLE_KEYWORDS: list[str] = []
    PROFILE_ACRONYMS: list[str] = []
    YOUR_MOBILE: str = ""
    YOUR_LINKEDIN: str = ""
    YOUR_GITHUB: str = ""
    YOUR_PORTFOLIO: str = ""
    RESUME_PATH: str = "assets/resume.pdf"

    AI_PROVIDER: str = "bedrock"
    AI_FALLBACK_PROVIDER: str = "gemini"
    AWS_BEDROCK_REGION: str = "us-east-1"
    AWS_BEARER_TOKEN_BEDROCK: str = ""
    BEDROCK_MODEL_ID: str = "us.amazon.nova-lite-v1:0"
    GEMINI_API_KEY: str = ""
    GEMINI_MODEL: str = "gemini-2.5-flash"
    GEMINI_BACKUP_MODEL: str = ""
    GEMINI_DRAFT_MAX_OUTPUT_TOKENS: int = 0
    GROK_API_KEY: str = ""
    GROK_MODEL: str = "grok-2-latest"
    GROK_BASE_URL: str = "https://api.x.ai/v1"
    OLLAMA_BASE_URL: str = "http://localhost:11434"
    OLLAMA_MODEL: str = "gemma"

    SMTP_HOST: str = "smtp.gmail.com"
    SMTP_PORT: int = 587
    SMTP_EMAIL: str = ""
    SMTP_PASSWORD: str = ""
    EMAIL_SUBJECT_PREFIX: str = "Application for"

    MONGO_URI: str = "mongodb://localhost:27017"
    MONGO_DB: str = "linkedin_scraper"
    MONGO_POSTS_COLLECTION: str = "scraped_posts"
    MONGO_EMAILS_COLLECTION: str = "extracted_emails"
    MONGO_SENT_COLLECTION: str = "sent_emails"
    MONGO_RESPONSES_COLLECTION: str = "email_responses"

    EMAIL_COOLDOWN_DAYS: int = 15
    MAX_EMAILS_PER_DAY: int = 30
    DELAY_BETWEEN_EMAILS: int = 60
    SKIP_PERSONAL_EMAILS: bool = False
    SCRAPE_MODE: bool = True
    DRY_RUN: bool = False

    # ─── KUBERNETES-ONLY MODE (--kubernetes / --k8s) ────────
    KUBERNETES_MODE: bool = False
    KUBERNETES_SEARCH_QUERIES: list[str] = []
    KUBERNETES_KEYWORDS: list[str] = []

    @classmethod
    def load(cls, profile: str | None = None):
        """Load configuration from root .env and optional profiles/<profile>/profile.env."""
        requested = (profile or _INITIAL_SHELL_ENV.get("PROFILE") or "default").strip().lower()
        root_vals = {k: (v or "") for k, v in dotenv_values(ROOT_ENV_PATH).items()} if os.path.isfile(ROOT_ENV_PATH) else {}

        profile_vals: dict[str, str] = {}
        if requested and requested != "default":
            profile_env_path = os.path.join(PROFILES_DIR, requested, "profile.env")
            if not os.path.isfile(profile_env_path):
                avail = ", ".join(list_available_profiles()) or "(none)"
                raise ValueError(
                    f"[CONFIG ERROR] Profile '{requested}' not found at: {profile_env_path}\n"
                    f"Available profiles: {avail}"
                )
            profile_vals = {k: (v or "") for k, v in dotenv_values(profile_env_path).items()}

        env = {**root_vals, **profile_vals, **_INITIAL_SHELL_ENV}
        cls._ENV = env

        def get(key: str, default: str = "") -> str:
            val = env.get(key)
            return default if val is None else str(val)

        def get_personal(key: str, default: str = "") -> str:
            """For named profiles, never leak another person's info from root .env."""
            if requested != "default":
                if key in _INITIAL_SHELL_ENV:
                    return str(_INITIAL_SHELL_ENV[key])
                val = profile_vals.get(key)
                return default if val is None else str(val)
            return get(key, default)

        cls.PROFILE_NAME = requested or "default"

        # ─── LINKEDIN SEARCH QUERIES ────────────────────────
        raw_queries = get_personal("LINKEDIN_SEARCH_QUERIES") or get_personal(
            "LINKEDIN_HASHTAGS",
            '#devops #hiring,#sre #hiring,#cloudengineer #hiring,hiring "DevOps Engineer" email',
        )
        cls.LINKEDIN_SEARCH_QUERIES = [q.strip() for q in raw_queries.split(",") if q.strip()]
        cls.LINKEDIN_HASHTAGS = cls.LINKEDIN_SEARCH_QUERIES
        cls.LINKEDIN_SCRAPE_DAYS = int(get("LINKEDIN_SCRAPE_DAYS", "7") or "7")
        cls.MAX_POSTS_PER_SEARCH = int(get("MAX_POSTS_PER_SEARCH", "50") or "50")
        cls.SCROLL_PAUSE_TIME = float(get("SCROLL_PAUSE_TIME", "3") or "3")
        cls.HEADLESS = get("HEADLESS", "false").lower() == "true"

        # ─── CANDIDATE PROFILE ──────────────────────────────
        cls.YOUR_NAME = get_personal("YOUR_NAME", "Candidate").strip()
        cls.YOUR_ROLE = get_personal("YOUR_ROLE", "Professional").strip()
        cls.YOUR_SKILLS = get_personal("YOUR_SKILLS", "").strip()
        cls.YOUR_EXPERIENCE = get_personal("YOUR_EXPERIENCE", "2 years").strip()
        cls.YOUR_EDUCATION = get_personal("YOUR_EDUCATION", "").strip()
        cls.YOUR_LOCATION = get_personal("YOUR_LOCATION", "").strip()
        cls.YOUR_VALUE_PROPOSITION = get_personal("YOUR_VALUE_PROPOSITION", "").strip()
        cls.YOUR_NOTICE_PERIOD = get_personal("YOUR_NOTICE_PERIOD", "").strip()

        # ─── SCREENING / JOB-FORM ANSWERS ───────────────────
        cls.YOUR_ALTERNATE_MOBILE = get_personal("YOUR_ALTERNATE_MOBILE", "").strip()
        cls.YOUR_ALTERNATE_EMAIL = get_personal("YOUR_ALTERNATE_EMAIL", "").strip()
        cls.CURRENT_CTC = get_personal("CURRENT_CTC", "").strip()
        cls.EXPECTED_CTC = get_personal("EXPECTED_CTC", "").strip()
        cls.NOTICE_PERIOD = (get_personal("NOTICE_PERIOD", "") or cls.YOUR_NOTICE_PERIOD).strip()
        cls.HIGHEST_QUALIFICATION = (get_personal("HIGHEST_QUALIFICATION", "") or cls.YOUR_EDUCATION).strip()
        cls.GRADUATION_YEAR = get_personal("GRADUATION_YEAR", "").strip()
        cls.CURRENT_COMPANY = get_personal("CURRENT_COMPANY", "").strip()
        cls.CURRENT_LOCATION = (get_personal("CURRENT_LOCATION", "") or cls.YOUR_LOCATION).strip()
        cls.OFFERS_IN_HAND = get_personal("OFFERS_IN_HAND", "0").strip() or "0"
        cls.RELEVANT_EXPERIENCE = (get_personal("RELEVANT_EXPERIENCE", "") or cls.YOUR_EXPERIENCE).strip()
        cls.HAS_PF = get_personal("HAS_PF", "true").strip().lower() in ("true", "1", "yes")
        cls.WILLING_TO_RELOCATE = get_personal("WILLING_TO_RELOCATE", "true").strip().lower() in ("true", "1", "yes")
        cls.OTHER_SKILL_YEARS = get_personal("OTHER_SKILL_YEARS", "1").strip() or "1"
        cls.MAX_TARGET_EXPERIENCE = float(get_personal("MAX_TARGET_EXPERIENCE", "3") or "3")

        raw_keywords = get_personal(
            "TARGET_ROLE_KEYWORDS",
            "devops,sre,cloud engineer,kubernetes,aws,terraform,docker",
        )
        cls.TARGET_ROLE_KEYWORDS = [
            kw.strip().rstrip(".,;").lower()
            for kw in raw_keywords.split(",")
            if kw.strip().rstrip(".,;")
        ]

        raw_excludes = get_personal(
            "EXCLUDE_TITLE_KEYWORDS",
            "director,vp,vice president,principal,staff engineer,head of,lead architect,associate director,chief",
        )
        cls.EXCLUDE_TITLE_KEYWORDS = [
            kw.strip().lower() for kw in raw_excludes.split(",") if kw.strip()
        ]

        raw_acronyms = get_personal("PROFILE_ACRONYMS", "")
        cls.PROFILE_ACRONYMS = [
            a.strip().upper() for a in raw_acronyms.split(",") if a.strip()
        ]

        cls.YOUR_MOBILE = get_personal("YOUR_MOBILE", "").strip()
        cls.YOUR_LINKEDIN = get_personal("YOUR_LINKEDIN", "").strip()
        cls.YOUR_GITHUB = get_personal("YOUR_GITHUB", "").strip()
        cls.YOUR_PORTFOLIO = get_personal("YOUR_PORTFOLIO", "").strip()
        cls.RESUME_PATH = get_personal("RESUME_PATH", "assets/resume.pdf").strip()

        # ─── AI PROVIDER & FALLBACK ─────────────────────────
        cls.AI_PROVIDER = get("AI_PROVIDER", "bedrock").strip().lower()
        cls.AI_FALLBACK_PROVIDER = get("AI_FALLBACK_PROVIDER", "gemini").strip().lower()
        cls.AWS_BEDROCK_REGION = (
            get("AWS_BEDROCK_REGION") or get("AWS_REGION") or get("AWS_DEFAULT_REGION") or "us-east-1"
        ).strip()
        cls.AWS_BEARER_TOKEN_BEDROCK = (
            get("AWS_BEARER_TOKEN_BEDROCK") or get("BEDROCK_API_KEY") or ""
        ).strip()
        cls.BEDROCK_MODEL_ID = get("BEDROCK_MODEL_ID", "us.amazon.nova-lite-v1:0").strip()

        cls.GEMINI_API_KEY = (get("GEMINI_API_KEY") or get("GOOGLE_API_KEY") or "").strip()
        cls.GEMINI_MODEL = get("GEMINI_MODEL", "gemini-2.5-flash").strip()
        cls.GEMINI_BACKUP_MODEL = get("GEMINI_BACKUP_MODEL").strip()
        cls.GEMINI_DRAFT_MAX_OUTPUT_TOKENS = int(get("GEMINI_DRAFT_MAX_OUTPUT_TOKENS", "0") or "0")

        raw_grok_key = (get("GROK_API_KEY") or get("GROQ_API_KEY") or get("XAI_API_KEY") or "").strip()
        cls.GROK_API_KEY = raw_grok_key
        if raw_grok_key.startswith("gsk_"):
            cls.GROK_BASE_URL = get("GROK_BASE_URL", "https://api.groq.com/openai/v1").rstrip("/")
            if "api.x.ai" in cls.GROK_BASE_URL:
                cls.GROK_BASE_URL = "https://api.groq.com/openai/v1"
            cls.GROK_MODEL = get("GROK_MODEL", "openai/gpt-oss-120b").strip()
            if cls.GROK_MODEL.startswith("grok-"):
                cls.GROK_MODEL = "openai/gpt-oss-120b"
        else:
            cls.GROK_BASE_URL = get("GROK_BASE_URL", "https://api.x.ai/v1").rstrip("/")
            cls.GROK_MODEL = get("GROK_MODEL", "grok-2-latest").strip()

        cls.OLLAMA_BASE_URL = get("OLLAMA_BASE_URL", "http://localhost:11434").strip()
        cls.OLLAMA_MODEL = get("OLLAMA_MODEL", "gemma").strip()

        # ─── SMTP ───────────────────────────────────────────
        cls.SMTP_HOST = get_personal("SMTP_HOST", "smtp.gmail.com").strip()
        cls.SMTP_PORT = int(get_personal("SMTP_PORT", "587") or "587")
        cls.SMTP_EMAIL = get_personal("SMTP_EMAIL", "").strip()
        raw_smtp_pw = get_personal("SMTP_PASSWORD", "").strip()
        cls.SMTP_PASSWORD = raw_smtp_pw.replace(" ", "") if "gmail" in cls.SMTP_HOST.lower() else raw_smtp_pw
        cls.EMAIL_SUBJECT_PREFIX = get_personal("EMAIL_SUBJECT_PREFIX", "Application for").strip()

        # ─── MONGODB (Isolated per profile by default) ─────
        cls.MONGO_URI = get("MONGO_URI", "mongodb://localhost:27017").strip()
        default_db = "linkedin_scraper" if cls.PROFILE_NAME == "default" else f"job_applier_{cls.PROFILE_NAME}"
        if "MONGO_DB" in profile_vals and profile_vals["MONGO_DB"].strip():
            cls.MONGO_DB = profile_vals["MONGO_DB"].strip()
        elif cls.PROFILE_NAME == "default":
            cls.MONGO_DB = get("MONGO_DB", default_db).strip()
        else:
            cls.MONGO_DB = default_db

        cls.MONGO_POSTS_COLLECTION = get("MONGO_POSTS_COLLECTION", "scraped_posts").strip()
        cls.MONGO_EMAILS_COLLECTION = get("MONGO_EMAILS_COLLECTION", "extracted_emails").strip()
        cls.MONGO_SENT_COLLECTION = get("MONGO_SENT_COLLECTION", "sent_emails").strip()
        cls.MONGO_RESPONSES_COLLECTION = get("MONGO_RESPONSES_COLLECTION", "email_responses").strip()

        # ─── FILTERS & SAFETY ───────────────────────────────
        cls.EMAIL_COOLDOWN_DAYS = int(get("EMAIL_COOLDOWN_DAYS", "15") or "15")
        cls.MAX_EMAILS_PER_DAY = int(get("MAX_EMAILS_PER_DAY", "30") or "30")
        cls.DELAY_BETWEEN_EMAILS = int(get("DELAY_BETWEEN_EMAILS", "60") or "60")
        cls.SKIP_PERSONAL_EMAILS = get("SKIP_PERSONAL_EMAILS", "false").lower() == "true"

        # ─── PIPELINE MODE ──────────────────────────────────
        cls.SCRAPE_MODE = get("SCRAPE_MODE", "true").lower() == "true"
        cls.DRY_RUN = get("DRY_RUN", "false").lower() == "true"

        # ─── KUBERNETES-ONLY MODE ───────────────────────────
        raw_k8s_queries = get_personal(
            "KUBERNETES_SEARCH_QUERIES",
            # Exact role titles + hiring intent + a contact channel (email/resume) = high-precision posts
            'hiring "Kubernetes Engineer" email,hiring "Kubernetes Administrator" email,'
            'hiring "Kubernetes Admin" "share your resume",hiring "DevOps Engineer" "Kubernetes" email,'
            'hiring "SRE" "Kubernetes" email,hiring "Platform Engineer" "Kubernetes" email,'
            'hiring "Cloud Engineer" "Kubernetes" email,hiring "OpenShift Administrator" email,'
            'hiring "EKS" "Kubernetes" "send resume",hiring "AKS" "Kubernetes" email,'
            'hiring "GKE" "Kubernetes" email,hiring "Kubernetes" "Helm" "Terraform" email,'
            # Immediate-joiner demand (fast-moving openings)
            '"immediate joiner" "Kubernetes" hiring,"immediate joiners" "DevOps" "Kubernetes",'
            '"immediate joining" "Kubernetes" email,"Kubernetes" "notice period" hiring email,'
            # Hashtag discovery (filtered strictly afterwards by role + K8s keywords)
            '#kubernetes #hiring,#k8s #hiring,#cka #hiring,#openshift #hiring,#cloudnative #hiring',
        )
        cls.KUBERNETES_SEARCH_QUERIES = [q.strip() for q in raw_k8s_queries.split(",") if q.strip()]
        raw_k8s_keywords = get_personal(
            "KUBERNETES_KEYWORDS",
            "kubernetes,k8s,k3s,kubectl,eks,aks,gke,openshift,rancher,"
            "helm chart,helm charts,cka,ckad,cks,istio,argocd,argo cd,kustomize",
        )
        cls.KUBERNETES_KEYWORDS = [
            kw.strip().rstrip(".,;").lower() for kw in raw_k8s_keywords.split(",") if kw.strip().rstrip(".,;")
        ]
        cls.KUBERNETES_MODE = False

    @classmethod
    def enable_kubernetes_mode(cls):
        """Restrict scraping queries and relevance keywords to Kubernetes roles only."""
        cls.KUBERNETES_MODE = True
        if cls.KUBERNETES_SEARCH_QUERIES:
            cls.LINKEDIN_SEARCH_QUERIES = list(cls.KUBERNETES_SEARCH_QUERIES)
            cls.LINKEDIN_HASHTAGS = cls.LINKEDIN_SEARCH_QUERIES
        if cls.KUBERNETES_KEYWORDS:
            cls.TARGET_ROLE_KEYWORDS = list(cls.KUBERNETES_KEYWORDS)

    @classmethod
    def setting(cls, key: str, default: str = "") -> str:
        """Read any raw setting (root .env < profile.env < shell env) for the active profile."""
        val = cls._ENV.get(key)
        return default if val is None or str(val).strip() == "" else str(val).strip()

    @classmethod
    def screening_profile(cls) -> dict:
        """
        Candidate facts used to answer job-application screening forms (Naukri etc.).
        Built only from the active profile — never from hardcoded personal defaults.
        """
        import re as _re

        def _num(text: str, default: str = "") -> str:
            m = _re.search(r"\d+(?:\.\d+)?", text or "")
            return m.group(0) if m else default

        notice = cls.NOTICE_PERIOD or ""
        n_low = notice.lower()
        if _num(notice):
            days = float(_num(notice)) * (30 if "month" in n_low else 1)
            notice_days = str(int(days))
        elif "immediate" in n_low:
            notice_days = "0"
        else:
            notice_days = ""
        immediate = notice_days == "0"

        name_parts = cls.YOUR_NAME.split()
        skills_list = [s.strip() for s in _re.split(r",|\(|\)", cls.YOUR_SKILLS) if s.strip()]
        # Role words (e.g. "DevOps", "Cloud", "Platform", "MLOps") count as core skills too,
        # plus optional CORE_SKILLS for anything not literally in YOUR_SKILLS.
        generic = {"engineer", "engineering", "developer", "specialist", "and", "the", "of", "with", "senior", "junior"}
        role_words = [w for w in _re.split(r"[^A-Za-z0-9+#.]+", cls.YOUR_ROLE) if len(w) >= 2 and w.lower() not in generic]
        extra = [s.strip() for s in cls.setting("CORE_SKILLS", "").split(",") if s.strip()]
        skills_list = list(dict.fromkeys(skills_list + role_words + extra))
        return {
            "name": cls.YOUR_NAME,
            "first_name": name_parts[0] if name_parts else "",
            "last_name": name_parts[-1] if len(name_parts) > 1 else "",
            "email": cls.SMTP_EMAIL,
            "alternate_email": cls.YOUR_ALTERNATE_EMAIL,
            "mobile": cls.YOUR_MOBILE,
            "phone": cls.YOUR_MOBILE,
            "mobile_10": _re.sub(r"\D", "", cls.YOUR_MOBILE)[-10:],
            "alternate_mobile": cls.YOUR_ALTERNATE_MOBILE,
            "alternate_phone": cls.YOUR_ALTERNATE_MOBILE,
            "role": cls.YOUR_ROLE,
            "skills": cls.YOUR_SKILLS,
            "skills_list": skills_list,
            "value_proposition": cls.YOUR_VALUE_PROPOSITION,
            "exp": cls.YOUR_EXPERIENCE,
            "experience": cls.YOUR_EXPERIENCE,
            "exp_years": _num(cls.YOUR_EXPERIENCE, "0"),
            "relevant_exp": cls.RELEVANT_EXPERIENCE,
            "relevant_exp_years": _num(cls.RELEVANT_EXPERIENCE, _num(cls.YOUR_EXPERIENCE, "0")),
            "other_skill_years": cls.OTHER_SKILL_YEARS,
            "linkedin": cls.YOUR_LINKEDIN,
            "github": cls.YOUR_GITHUB,
            "portfolio": cls.YOUR_PORTFOLIO,
            "current_ctc": cls.CURRENT_CTC,
            "current_ctc_num": _num(cls.CURRENT_CTC),
            "expected_ctc": cls.EXPECTED_CTC,
            "expected_ctc_num": _num(cls.EXPECTED_CTC),
            "notice_period": notice,
            "notice_days": notice_days,
            "immediate_joiner": immediate,
            "highest_qualification": cls.HIGHEST_QUALIFICATION,
            "current_company": cls.CURRENT_COMPANY,
            "graduation_year": cls.GRADUATION_YEAR,
            "current_location": cls.CURRENT_LOCATION,
            "location": cls.CURRENT_LOCATION,
            "offers_in_hand": cls.OFFERS_IN_HAND,
            "has_pf": cls.HAS_PF,
            "willing_to_relocate": cls.WILLING_TO_RELOCATE,
        }

    @classmethod
    def missing_screening_fields(cls) -> list[str]:
        """Screening facts that must be set before auto-applying on job portals."""
        required = {
            "YOUR_NAME": cls.YOUR_NAME if cls.YOUR_NAME != "Candidate" else "",
            "YOUR_MOBILE": cls.YOUR_MOBILE,
            "SMTP_EMAIL": cls.SMTP_EMAIL,
            "CURRENT_CTC": cls.CURRENT_CTC,
            "EXPECTED_CTC": cls.EXPECTED_CTC,
            "NOTICE_PERIOD": cls.NOTICE_PERIOD,
            "HIGHEST_QUALIFICATION": cls.HIGHEST_QUALIFICATION,
            "CURRENT_LOCATION": cls.CURRENT_LOCATION,
        }
        return [k for k, v in required.items() if not str(v or "").strip()]

    @classmethod
    def active_notice_period(cls) -> str:
        """Availability text (e.g. 'Immediate joiner') — only used when --kubernetes is passed."""
        return cls.YOUR_NOTICE_PERIOD if cls.KUBERNETES_MODE else ""

    @classmethod
    def get_session_dir(cls) -> str:
        """Return isolated session directory for the active profile."""
        base_session = os.path.join(BASE_DIR, "session")
        if cls.PROFILE_NAME and cls.PROFILE_NAME != "default":
            return os.path.join(base_session, cls.PROFILE_NAME)
        return base_session

    @classmethod
    def get_cookie_file(cls) -> str:
        return os.path.join(cls.get_session_dir(), "cookies.json")

    @classmethod
    def get_chrome_profile_dir(cls) -> str:
        """
        Persistent browser profile for LinkedIn. LINKEDIN_CHROME_PROFILE_DIR overrides the base
        (used in Docker so Linux Chromium never writes into the host's Windows Chrome profile).
        """
        override = os.environ.get("LINKEDIN_CHROME_PROFILE_DIR", "").strip()
        if override:
            return os.path.join(override, cls.PROFILE_NAME or "default")
        return os.path.join(cls.get_session_dir(), "chrome_profile")

    @staticmethod
    def is_non_interactive() -> bool:
        """True in Docker/CI/cron: never wait for a manual browser login or keyboard input."""
        return os.environ.get("NON_INTERACTIVE", "").strip().lower() in ("1", "true", "yes")

    @classmethod
    def get_linkedin_date_filter(cls) -> str:
        return cls.SCRAPE_DAYS_TO_LINKEDIN_FILTER.get(
            cls.LINKEDIN_SCRAPE_DAYS, "past-week"
        )

    @classmethod
    def validate(cls, check_smtp: bool = True, check_resume: bool = True):
        """Validate required configs are set."""
        errors = []
        if cls.AI_PROVIDER not in ("bedrock", "gemini", "grok", "ollama"):
            errors.append(f"Unsupported AI_PROVIDER '{cls.AI_PROVIDER}' (expected 'bedrock', 'gemini', 'grok', or 'ollama')")
        if cls.GEMINI_DRAFT_MAX_OUTPUT_TOKENS < 0:
            errors.append("GEMINI_DRAFT_MAX_OUTPUT_TOKENS must be zero or positive")
        if cls.AI_FALLBACK_PROVIDER not in ("", "none", "bedrock", "gemini", "grok", "ollama"):
            errors.append(
                f"Unsupported AI_FALLBACK_PROVIDER '{cls.AI_FALLBACK_PROVIDER}' "
                "(expected 'bedrock', 'gemini', 'grok', 'ollama', or 'none')"
            )
        if check_smtp:
            if not cls.SMTP_EMAIL:
                errors.append("SMTP_EMAIL is required in profile/env config")
            if not cls.SMTP_PASSWORD:
                errors.append("SMTP_PASSWORD is required in profile/env config (Gmail App Password)")
        if check_resume:
            if not cls.YOUR_MOBILE:
                errors.append("YOUR_MOBILE is required in profile/env config (shown in every email signature)")
            if not os.path.exists(cls.RESUME_PATH):
                errors.append(f"Resume not found at: {cls.RESUME_PATH}")
            elif os.path.getsize(cls.RESUME_PATH) == 0:
                errors.append(f"Resume file is empty (0 bytes) at: {cls.RESUME_PATH} — replace with a valid PDF")
        if errors:
            raise ValueError("\n".join(["[CONFIG ERROR]"] + errors))
        return True

    @classmethod
    def display(cls, scrape_only: bool = False):
        """Print current config (masks passwords/keys)."""
        print("=" * 50)
        print("📋 CURRENT CONFIGURATION")
        print("=" * 50)
        if scrape_only:
            mode_label = "🔍 SCRAPE-ONLY (LinkedIn ➜ Extract ➜ MongoDB)"
        elif cls.SCRAPE_MODE:
            mode_label = "🟢 FULL PIPELINE (Scrape + Email)"
        else:
            mode_label = "🟡 EMAIL-ONLY MODE (MongoDB Backlog)"
        print(f"  Active Profile   : {cls.PROFILE_NAME}")
        print(f"  Pipeline Mode    : {mode_label}")
        if cls.KUBERNETES_MODE:
            print("  Role Focus       : ☸️  KUBERNETES ONLY (--kubernetes)")
        print(f"  Scrape Days      : {cls.LINKEDIN_SCRAPE_DAYS}")
        print(f"  Search Queries   : {len(cls.LINKEDIN_HASHTAGS)} configured")
        print(f"  AI Provider      : {cls.AI_PROVIDER}")
        if cls.AI_PROVIDER == "bedrock":
            key_state = "✅ Configured" if cls.AWS_BEARER_TOKEN_BEDROCK else "⚠️ Not set"
            print(f"  Bedrock Region   : {cls.AWS_BEDROCK_REGION}")
            print(f"  Bedrock Model    : {cls.BEDROCK_MODEL_ID}")
            print(f"  Bedrock API Key  : {key_state}")
        elif cls.AI_PROVIDER == "gemini":
            g_state = "✅ Configured" if cls.GEMINI_API_KEY else "⚠️ Not set"
            print(f"  Gemini Model     : {cls.GEMINI_MODEL}")
            print(f"  Gemini API Key   : {g_state}")
        elif cls.AI_PROVIDER == "grok":
            x_state = "✅ Configured" if cls.GROK_API_KEY else "⚠️ Not set"
            print(f"  Grok Model       : {cls.GROK_MODEL}")
            print(f"  Grok API Key     : {x_state}")
        else:
            print(f"  Ollama Model     : {cls.OLLAMA_MODEL}")

        fallback = cls.AI_FALLBACK_PROVIDER if cls.AI_FALLBACK_PROVIDER not in ("", "none") else "none (templates only)"
        print(f"  Fallback AI      : {fallback}")
        if cls.AI_FALLBACK_PROVIDER == "gemini" and cls.AI_PROVIDER != "gemini":
            g_state = "✅ Configured" if cls.GEMINI_API_KEY else "⚠️ Not set"
            print(f"  Gemini Model     : {cls.GEMINI_MODEL}")
            print(f"  Gemini API Key   : {g_state}")
        elif cls.AI_FALLBACK_PROVIDER == "grok" and cls.AI_PROVIDER != "grok":
            x_state = "✅ Configured" if cls.GROK_API_KEY else "⚠️ Not set"
            print(f"  Grok Model       : {cls.GROK_MODEL}")
            print(f"  Grok API Key     : {x_state}")
        if cls.GROK_API_KEY and cls.AI_PROVIDER != "grok" and cls.AI_FALLBACK_PROVIDER != "grok":
            print(f"  Safety Fallback  : Grok ({cls.GROK_MODEL}) active behind Gemini")
        print(f"  SMTP Email       : {cls.SMTP_EMAIL}")
        print(f"  MongoDB DB       : {cls.MONGO_DB}")
        print(f"  Session Dir      : {cls.get_session_dir()}")
        print(f"  Candidate        : {cls.YOUR_NAME} ({cls.YOUR_ROLE})")
        print(f"  Target Max Exp   : <= {cls.MAX_TARGET_EXPERIENCE} years")
        print(f"  Role Keywords    : {', '.join(cls.TARGET_ROLE_KEYWORDS[:5])}...")
        print(f"  Your Mobile      : {cls.YOUR_MOBILE}")
        if cls.YOUR_LOCATION:
            print(f"  Location         : {cls.YOUR_LOCATION}")
        if cls.YOUR_LINKEDIN:
            print(f"  Your LinkedIn    : {cls.YOUR_LINKEDIN}")
        if cls.YOUR_GITHUB:
            print(f"  Your GitHub      : {cls.YOUR_GITHUB}")
        if cls.YOUR_PORTFOLIO:
            print(f"  Your Portfolio   : {cls.YOUR_PORTFOLIO}")
        print(f"  Cooldown Days    : {cls.EMAIL_COOLDOWN_DAYS}")
        print(f"  Max Emails/Day   : {cls.MAX_EMAILS_PER_DAY}")
        print(f"  Skip Personal    : {cls.SKIP_PERSONAL_EMAILS}")
        print(f"  Dry Run          : {cls.DRY_RUN}")
        print(f"  Resume           : {cls.RESUME_PATH}")
        print("=" * 50)


# Load default configuration on import so module-level access remains seamless
Config.load()
