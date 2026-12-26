"""
engine/ai/relevance_filter.py
Filters posts based on job profile keywords and years of experience criteria.
Ensures we only apply to relevant roles matching candidate's level.
"""

import re

from engine.core.config import Config

# Regular expressions for detecting years of experience in post text
EXPERIENCE_PATTERNS = [
    # "2-4 years", "2 to 5 yrs", "1-3 Yrs"
    re.compile(r'(\d+)\s*(?:-|to)\s*(\d+)\s*(?:years?|yrs?|yr)\b', re.IGNORECASE),
    # "3+ years", "3 + yrs", "minimum 2 years", "min 3 yrs"
    re.compile(r'(?:min(?:imum)?\s*)?(\d+)\s*\+\s*(?:years?|yrs?|yr)\b', re.IGNORECASE),
    # "3 years of experience", "2 yrs exp", "3+ yoe"
    re.compile(r'(\d+)\s*(?:years?|yrs?|yr|yoe)\s*(?:of\s*)?(?:experience|exp)?\b', re.IGNORECASE),
    # "experience: 2-4 years"
    re.compile(r'(?:exp|experience)\s*[:\-]\s*(\d+)(?:\s*(?:-|to)\s*(\d+))?\s*(?:years?|yrs?)?', re.IGNORECASE),
]

# Fresher / entry-level pattern with word boundaries (avoids 'intern' matching 'internal')
FRESHER_REGEX = re.compile(
    r'\b(?:fresher|freshers|entry[\s\-]level|graduate|intern|internship|junior|0\s*(?:-|to)\s*[12]\s*(?:years?|yrs?|yr)?)\b',
    re.IGNORECASE,
)

# High-seniority titles when explicitly part of the hiring role (skip if targeting <= 4 years)
LEADERSHIP_HIRING_REGEX = re.compile(
    r'\b(?:hiring|looking\s+for|seeking|role|position|opening(?:s)?\s+for)\b'
    r'[\s:\-]*(?:a\s+|an\s+|for\s+|the\s+)?(?:senior\s+|sr\.?\s+|lead\s+)?'
    r'(director|vp|vice\s+president|principal|staff\s+engineer|head\s+of|lead\s+architect|associate\s+director)\b',
    re.IGNORECASE,
)

# Detect fellow job-seekers (#opentowork) vs actual hiring posts
JOB_SEEKER_REGEX = re.compile(
    r'(?:#opentowork\b|\bopen\s+to\s+work\b|\bactively\s+looking\s+for\b|'
    r'\bseeking\s+(?:a\s+role|opportunities|new\s+opportunities|job)\b|'
    r'\blooking\s+for\s+(?:a\s+job|my\s+next\s+role|new\s+opportunities)\b|'
    r'\bplease\s+refer\s+me\b|\bhere\s+is\s+my\s+resume\b|\bavailable\s+immediately\b)',
    re.IGNORECASE,
)

HIRING_SIGNAL_REGEX = re.compile(
    r'(?:\bwe(?:\'re|\s+are)\s+hiring\b|\bhiring\s+(?:for|a|an)\b|\blooking\s+for\s+(?:a|an)\b|'
    r'\b(?:send|share|drop|email|mail)\s+(?:your|updated)\s+(?:resume|cv)\b|'
    r'\bjoin\s+our\s+team\b|\bjob\s+opening\b|\bopen\s+position\b)',
    re.IGNORECASE,
)

# --kubernetes mode: the post must be hiring for an infra/platform role, not merely mention K8s
# as a "nice to have" on e.g. a Java/Frontend/QA opening.
K8S_ROLE_REGEX = re.compile(
    r'\b(?:devops|dev\s*sec\s*ops|sre|site\s+reliability|platform\s+(?:engineer|engineering|team)|'
    r'cloud\s+(?:engineer|ops|operations|infrastructure|native)|infrastructure\s+engineer|infra\s+engineer|'
    r'(?:kubernetes|k8s|openshift)\s+(?:engineer|admin|administrator|specialist|developer|expert|consultant|lead)|'
    r'mlops|systems?\s+engineer|release\s+engineer|reliability\s+engineer)\b',
    re.IGNORECASE,
)

_KEYWORD_CACHE: tuple[tuple[str, ...], list[tuple[str, re.Pattern, str]]] | None = None
_LEADERSHIP_CACHE: tuple[tuple[str, ...], re.Pattern | None] | None = None


def _get_leadership_regex() -> re.Pattern | None:
    """Compile exclusion regex dynamically from Config.EXCLUDE_TITLE_KEYWORDS."""
    global _LEADERSHIP_CACHE
    raw = tuple(k.strip().lower() for k in Config.EXCLUDE_TITLE_KEYWORDS if k.strip())
    if _LEADERSHIP_CACHE is not None and _LEADERSHIP_CACHE[0] == raw:
        return _LEADERSHIP_CACHE[1]
    if not raw:
        _LEADERSHIP_CACHE = (raw, None)
        return None
    joined = "|".join(re.escape(k) for k in raw)
    compiled = re.compile(
        r'\b(?:hiring|looking\s+for|seeking|role|position|opening(?:s)?\s+for)\b'
        r'[\s:\-]*(?:a\s+|an\s+|for\s+|the\s+)?(?:senior\s+|sr\.?\s+|lead\s+)?'
        rf'({joined})\b',
        re.IGNORECASE,
    )
    _LEADERSHIP_CACHE = (raw, compiled)
    return compiled


def _get_compiled_keywords() -> list[tuple[str, re.Pattern, str]]:
    """Compile and cache role keyword matchers for the active Config."""
    global _KEYWORD_CACHE
    raw = tuple(Config.TARGET_ROLE_KEYWORDS)
    if _KEYWORD_CACHE is not None and _KEYWORD_CACHE[0] == raw:
        return _KEYWORD_CACHE[1]

    compiled = []
    for kw in raw:
        kw_clean = kw.strip().rstrip(".,;").lower()
        if not kw_clean:
            continue
        kw_norm = re.sub(r"[/_\-&]+", " ", kw_clean).strip()
        kw_compact = re.sub(r"[\s/_\-&]+", "", kw_clean)
        pattern = re.compile(r"\b" + re.escape(kw_norm) + r"\b", re.IGNORECASE)
        compiled.append((kw_clean, pattern, kw_compact))

    _KEYWORD_CACHE = (raw, compiled)
    return compiled


# "up to 4 years", "max 3 yrs", "less than 2 years": a ceiling, not a requirement
UP_TO_YEARS_REGEX = re.compile(r"\b(?:up\s*to|upto|max(?:imum)?\.?|less\s+than|under|below|within)\s+(?:of\s+)?"
                               r"(\d+(?:\.\d+)?)\s*\+?\s*(?:years?|yrs?)", re.IGNORECASE)


def extract_required_experience(text: str) -> dict:
    """
    Extracts min and max years of experience mentioned in post text.
    Explicit numeric requirements take precedence over fresher keywords.
    Returns: {"min_years": float or None, "max_years": float or None, "is_fresher": bool}
    """
    found_mins = []
    found_maxs = [float(x) for x in UP_TO_YEARS_REGEX.findall(text or "") if 0 <= float(x) <= 20]
    text = UP_TO_YEARS_REGEX.sub(" ", text or "")            # a ceiling is never read as a minimum

    for pattern in EXPERIENCE_PATTERNS:
        matches = pattern.findall(text)
        for match in matches:
            if isinstance(match, tuple):
                # Group 1 = min, Group 2 = max (if present)
                val1 = match[0]
                val2 = match[1] if len(match) > 1 else ""

                if val1 and val1.isdigit():
                    num1 = float(val1)
                    # Filter out unreasonable years (e.g., 2024, 50, etc.)
                    if 0 <= num1 <= 20:
                        found_mins.append(num1)

                if val2 and val2.isdigit():
                    num2 = float(val2)
                    if 0 <= num2 <= 20:
                        found_maxs.append(num2)
            elif isinstance(match, str) and match.isdigit():
                num = float(match)
                if 0 <= num <= 20:
                    found_mins.append(num)

    min_val = min(found_mins) if found_mins else None
    max_val = max(found_maxs) if found_maxs else min_val

    is_fresher = False
    if FRESHER_REGEX.search(text):
        if min_val is None or min_val <= 1.0:
            return {"min_years": 0.0, "max_years": 1.0, "is_fresher": True}
        is_fresher = False

    return {
        "min_years": min_val,
        "max_years": max_val,
        "is_fresher": is_fresher,
    }


# ── Role guardrail: only your roles, or similar ones ─────────────
# A post's role title is "similar" to yours when it falls in a family your role belongs to, or a related one.
# Role words name the job ("sre", "backend"); tech words only hint at it ("python" → backend, "aws" → devops/cloud).
_ROLE_FAMILIES: dict[str, tuple[tuple[str, ...], tuple[str, ...]]] = {
    "devops": (("devops", "dev ops", "devsecops", "sre", "site reliability", "reliability", "platform", "infrastructure",
                "infra", "cloud", "systems", "system", "linux", "build", "release", "mlops", "observability",
                "kubernetes", "k8s", "devops cloud"),
               ("aws", "azure", "gcp", "docker", "terraform", "ansible", "jenkins", "ci cd", "openshift", "eks", "aks",
                "gke", "helm")),
    "backend": (("backend", "back end", "server side", "api"),
                ("python", "java", "golang", "go", "node", "nodejs", "node js", "django", "flask", "fastapi", "spring",
                 "ruby", "rails", "php", "laravel", "dotnet", "net", "c#", "rust", "scala")),
    "frontend": (("frontend", "front end", "ui", "web"),
                 ("react", "reactjs", "angular", "vue", "javascript", "typescript", "nextjs", "next js")),
    "fullstack": (("full stack", "fullstack", "mern", "mean"), ()),
    "mobile": (("mobile", "android", "ios", "flutter", "react native"), ("kotlin", "swift", "dart")),
    "data": (("data engineer", "data engineering", "etl", "big data", "analytics engineer", "data platform",
              "data pipeline"), ("spark", "airflow", "snowflake", "databricks", "hadoop", "kafka")),
    "ml": (("ml", "machine learning", "ai", "genai", "gen ai", "llm", "data scientist", "data science", "deep learning",
            "nlp", "computer vision", "applied scientist", "mlops"), ("pytorch", "tensorflow")),
    "qa": (("qa", "quality", "test", "testing", "tester", "sdet", "automation test"), ("selenium", "cypress")),
    "security": (("security", "cybersecurity", "cyber security", "appsec", "devsecops", "soc", "penetration",
                  "pentest", "infosec"), ()),
    "support": (("support", "customer success", "helpdesk", "help desk", "service desk", "customer service",
                 "customer operations"), ("zendesk", "freshdesk")),
    "analyst": (("business analyst", "data analyst", "bi", "business intelligence", "reporting analyst",
                 "product analyst"), ("power bi", "tableau")),
}
_RELATED_FAMILIES = {"fullstack": {"backend", "frontend"}, "backend": {"fullstack"}, "frontend": {"fullstack"},
                     "data": {"ml", "analyst"}, "ml": {"data"}, "analyst": {"data"}}
_GENERIC_SOFTWARE = ("software engineer", "software developer", "sde", "programmer", "software development engineer")
# Non-tech job functions: a title with one of these is off-target even if it names a tech word ("AWS Sales Executive"),
# unless your own role has it.
_FUNCTION_WORDS = ("sales", "marketing", "marketer", "hr", "human resources", "recruiter", "recruitment", "talent",
                   "business development", "bdm", "bde", "account executive", "account manager", "accountant",
                   "finance", "legal", "content", "copywriter", "writer", "seo", "social media", "graphic",
                   "telecaller", "telesales", "receptionist", "customer care")
_ROLE_NOUN = (r"(?:engineers?|developers?|devs?|architects?|administrators?|admins?|analysts?|scientists?|designers?|"
              r"managers?|executives?|specialists?|representatives?|associates?|consultants?|coordinators?|interns?|"
              r"recruiters?|marketers?|writers?|accountants?|officers?|technicians?|testers?|sdets?|sres?|leads?|"
              r"programmers?|sdes?)")
_TITLE_RE = re.compile(r"((?:[a-z0-9+#][a-z0-9+#./\-&]*\s+){0,3}" + _ROLE_NOUN + r")(?![a-z])", re.IGNORECASE)
_HIRING_ROLE_RE = re.compile(
    r"\b(?:we(?:'re| are)\s+hiring|hiring\s+for|hiring|looking\s+for|seeking|"
    r"open\s+role\s*:?|role\s*:|position\s*:|opening(?:s)?\s+for)"
    r"[\s:\-]+(?:a\s+|an\s+|for\s+|the\s+)?"
    r"(?:remote\s+|hybrid\s+|onsite\s+|junior\s+|jr\.?\s+|mid[\-\s]level\s+|senior\s+|sr\.?\s+|lead\s+)?"
    r"([a-z0-9][a-z0-9\s/\-\.&+#]{2,48}?)"
    r"(?=\s*(?:[\(\n\.,;!\|]|with\s+\d|(?-i:in\s+[A-Z])|\bat\b|\bto\b|\bwho\b|\bfor\b|$))",
    re.IGNORECASE,
)


def _words(text: str) -> str:
    return " " + re.sub(r"[^a-z0-9+#]+", " ", (text or "").lower()).strip() + " "


def _has(text_words: str, phrases) -> bool:
    return any(f" {p} " in text_words for p in phrases)


def _families(text: str, with_tech: bool = True, first_only: bool = False) -> set[str]:
    """The role families a text names. first_only: just the first (your "devsecops" keyword is DevOps, not also
    Security; your "mlops" is DevOps, not also ML), so your own list doesn't widen what counts as similar."""
    w = _words(text)
    fams = [fam for fam, (roles, techs) in _ROLE_FAMILIES.items()
            if _has(w, roles) or (with_tech and _has(w, techs))]
    return set(fams[:1] if first_only else fams)


def _role_titles(text: str) -> list[str]:
    """Every job title in the text ("DevOps Engineer", "Site Reliability Engineer", "SRE"), clause by clause."""
    out: list[str] = []
    for clause in re.split(r"[\n,;:()|!?]+|\.\s", text or ""):
        out += [m.group(1).strip() for m in _TITLE_RE.finditer(clause)]
    return out


def _profile_scope() -> tuple[list[str], set[str], set[str]]:
    """(your title phrases, your role families incl. related ones, your own title words)."""
    phrases = [p.lower() for p in Config.role_phrases()]
    extra = [s.strip().lower() for s in (Config.setting("SIMILAR_ROLES", "") or "").split(",") if s.strip()]
    keywords = [k.lower() for k in Config.TARGET_ROLE_KEYWORDS if k and k.strip()]
    fams = set().union(*(_families(p, first_only=True) for p in phrases),
                       *(_families(e) for e in extra),
                       *(_families(k, with_tech=False, first_only=True) for k in keywords))
    fams |= set().union(*(_RELATED_FAMILIES.get(f, set()) for f in list(fams)))
    titles = phrases + extra + [k for k in keywords if " " in k or _families(k, with_tech=False)]
    return titles, fams, Config.own_title_words() | {w for e in extra for w in e.split()}


def _title_fits(title: str, titles: list[str], fams: set[str], own_words: set[str], unknown_ok: bool = False) -> bool:
    w = _words(title)
    funcs = [f for f in _FUNCTION_WORDS if f" {f} " in w and not set(f.split()) <= own_words]
    if funcs:
        return False                                      # a sales / HR / content… title, whatever tech it names
    tf = _families(title)
    listed = [t for t in titles if t and _has(w, [re.sub(r"[^a-z0-9+#]+", " ", t).strip()])]
    if listed:                                            # your own title, or one you listed…
        generic = all(_has(_words(t), _GENERIC_SOFTWARE) for t in listed)
        return not (generic and tf and not tf & fams)     # …but "Software Engineer, Frontend" isn't DevOps
    if tf & fams:
        return True                                       # the same or a related role family
    if tf:
        return False                                      # a role family that isn't yours
    if _has(w, _GENERIC_SOFTWARE):
        return bool(fams & {"backend", "frontend", "fullstack", "mobile"}) or unknown_ok
    return unknown_ok                                     # no family named ("Founding Engineer"): your call


def _guardrail_on() -> bool:
    return (Config.setting("ROLE_GUARDRAIL", "true") or "true").strip().lower() not in ("false", "0", "no", "off")


def strict_titles_enabled() -> bool:
    return Config.profile_setting("STRICT_ROLE_TITLES", "false").lower() in ("true", "yes", "1", "on")


def _excluded_title(title: str) -> bool:
    words = _words(title)
    return any(_has(words, [_words(term).strip()]) for term in Config.EXCLUDE_TITLE_KEYWORDS)


_GENERIC_TITLE = re.compile(
    r"(?:(?:junior|jr|associate|entry level|mid level|remote|hiring|a|an|for|we|are|looking|seeking|"
    r"position|role|opening|job|title|join|our|team|as|needed|wanted) )*"
    r"(?:(?:software(?: development)?|application|product|founding) )?"
    r"(?:engineer|developer|programmer|sde)(?: (?:i|ii|1|2|junior|remote))?"
)
_WEB_ROLE = re.compile(
    r"\b(?:full ?stack|front ?end|back ?end|forward deployed|web(?: application)?|"
    r"react(?: js)?|next ?js|node ?js|mern(?: stack)?) (?:software )?(?:developer|engineer)\b"
)
_WEB_WORK = re.compile(
    r"\b(?:web (?:apps?|applications?|development|sites?|platforms?|interfaces?)|websites?|"
    r"full ?stack (?:development|applications?|web|engineering)|"
    r"(?:front ?end|back ?end) (?:development|engineering|services?|applications?|apis?|interfaces?|components?)|"
    r"forward deployed (?:engineering|development)|rest(?:ful)? apis?|"
    r"react (?:components?|interfaces?|dashboards?|apps?|applications?|ui)|"
    r"node ?js (?:services?|apis?|backends?|applications?))\b"
)
_WEB_STACK = re.compile(r"\b(?:react(?: js)?|reactjs|next ?js|node ?js|express ?js|typescript|javascript|mern|trpc)\b")
_OTHER_DOMAIN = re.compile(
    r"\b(?:mobile|android|ios|react native|flutter|embedded|firmware|iot|iiot|hardware|"
    r"devops|site reliability|qa|sdet|quality assurance|data science|machine learning|"
    r"data engineering|data scientist|data engineer|cybersecurity|game development|desktop applications?|"
    r"sales|recruitment|recruiter|marketing|customer support|technical support|ui ux designer)\b"
)
_TEAM_REFERENCE = re.compile(
    r"\b(?:work(?:ing)? with|collaborat(?:e|ing) with|support|manage|recruit|hire|test|coordinate with) "
    r"(?:our |the )?(?:\w+ ){0,3}(?:developers?|engineers?|designers?)\b"
)
_WEB_ACTION = re.compile(r"\b(?:build|building|develop|developing|implement|implementing|maintain|maintaining|"
                         r"design|designing|deliver|delivering|create|creating|ship|shipping|write|writing)\b")
_OPTIONAL_SKILL = re.compile(
    r"\b(?:plus|bonus|preferred|desirable|optional|advantage|nice to have|good to have|"
    r"added benefit|bonus points|a preference|a plus point)\b"
)


def _optional_profile_skill(words: str) -> bool:
    """A single preferred web skill can qualify a generic role when it is on the candidate's résumé."""
    if not _OPTIONAL_SKILL.search(words):
        return False
    skills = _words(Config.YOUR_SKILLS)
    for match in _WEB_STACK.finditer(words):
        term = match.group()
        if _has(skills, [term]) or (term.startswith("react") and _has(skills, ["react", "react js", "reactjs"])):
            return True
    return False


def _web_role_evidence(description: str) -> bool:
    """A generic title needs a role, web responsibilities, or a clear web stack in the job itself."""
    found = False
    for line in re.split(r"[\n;!?]+|\.\s+", description):
        words = _words(line)
        if _TEAM_REFERENCE.search(words):
            continue
        if _OTHER_DOMAIN.search(words) or (_TITLE_RE.search(line) and _excluded_title(line)):
            return False
        if _excluded_title(line) or _has(words, _FUNCTION_WORDS):
            continue
        if _WEB_ROLE.search(words) or _WEB_WORK.search(words) or re.search(
            r"\b(?:role|position|hiring|looking for|work as|focused on) (?:a |an )?"
            r"(?:full ?stack|front ?end|back ?end|forward deployed)\b", words
        ):
            found = True
        stack = {term.replace(" ", "") for term in _WEB_STACK.findall(words)}
        if len(stack) >= 2 or (stack and _WEB_ACTION.search(words)) or _optional_profile_skill(words):
            found = True
    return found


def matches_target_title(title: str, description: str = "") -> bool:
    """Give title exclusions priority and require evidence for otherwise generic software roles."""
    words = _words(title)
    if _excluded_title(title) or _has(words, _FUNCTION_WORDS):
        return False
    if any(_has(words, [_words(term).strip()]) for term in Config.TARGET_ROLE_KEYWORDS):
        return True
    generic = _WEB_STACK.sub("", words)
    if not _GENERIC_TITLE.fullmatch(" ".join(generic.split())):
        return False
    return _web_role_evidence(f"{title}\n{description}")


def role_title_check(title: str, extra_titles: list[str] | None = None, unknown_ok: bool = True,
                     description: str = "") -> tuple[bool, str]:
    """
    Is this job title one of your roles or a similar one? For boards with a real job title (Wellfound).
    Your roles: YOUR_ROLE, TARGET_ROLE_KEYWORDS, SIMILAR_ROLES and extra_titles (e.g. WF_TITLE_KEYWORDS); similar:
    the same or a related role family. A title naming no family ("Founding Engineer") passes when unknown_ok.
    """
    if strict_titles_enabled():
        if not matches_target_title(title, description):
            return False, "Title or description outside configured target roles"
        return True, "Matching role or web development responsibilities"
    if not _guardrail_on():
        return True, "role guardrail off (ROLE_GUARDRAIL=false)"
    titles, fams, own_words = _profile_scope()
    titles = titles + [t.strip().lower() for t in extra_titles or [] if t and t.strip()]
    if not titles and not fams:
        return True, "no roles in your profile to compare with"
    if _title_fits(title or "", titles, fams, own_words, unknown_ok=unknown_ok):
        return True, "your role or a similar one"
    return False, "not your role or a similar one (SIMILAR_ROLES adds roles, ROLE_GUARDRAIL=false turns this off)"


def _is_off_domain_role_title(post_text: str) -> str | None:
    """
    The role title a post hires for when it is outside your roles and similar ones, else None.
    Your roles: YOUR_ROLE's titles and TARGET_ROLE_KEYWORDS; similar: the same role family (DevOps ~ SRE ~ Platform ~
    Cloud ~ Infrastructure, Backend ~ Full Stack…) and SIMILAR_ROLES (comma-separated, profile.env).
    A post that names no role title, or names one that fits anywhere in it (a post hiring for several roles), passes.
    ROLE_GUARDRAIL=false turns it off.
    """
    if not _guardrail_on():
        return None
    titles, fams, own_words = _profile_scope()
    if not titles and not fams:
        return None
    hiring = []
    for m in _HIRING_ROLE_RE.finditer(post_text or ""):
        t = _TITLE_RE.search(m.group(1))                  # the title only, up to its role word
        if t:
            title = t.group(1).strip()
            if _has(_words(title), _GENERIC_SOFTWARE):
                title = m.group(1).strip()                # "Software Engineer - Infrastructure": the rest says which
            hiring.append(title)
    if not hiring:
        return None                                       # no role title named: the keyword check decides
    if any(_title_fits(t, titles, fams, own_words) for t in hiring + _role_titles(post_text)):
        return None
    return hiring[0]


def is_job_relevant(post_text: str) -> tuple[bool, str]:
    """
    Checks if post matches:
    1. Target role keywords (DevOps, SRE, Cloud, Kubernetes, Terraform, CI/CD, etc.)
    2. Seniority title compatibility
    3. Target years of experience (<= Config.MAX_TARGET_EXPERIENCE)

    Returns: (is_relevant: bool, reason: str)
    """
    if not post_text or not post_text.strip():
        return False, "Empty post text"

    # ── 0. Skip candidate #opentowork self-promotion posts ────
    if JOB_SEEKER_REGEX.search(post_text) and not HIRING_SIGNAL_REGEX.search(post_text):
        return False, "Post appears to be a job seeker rather than a hiring post"

    # ── 1. Check Profile / Role Keyword Relevance ─────────────
    # Normalize punctuation (e.g. 'CI/CD' -> 'ci cd', 'Blue-Green' -> 'blue green')
    normalized_text = re.sub(r"[/_\-&]+", " ", post_text.lower())
    compact_text = re.sub(r"[\s/_\-&]+", "", post_text.lower())

    matched_keywords = []
    for kw_clean, pattern, kw_compact in _get_compiled_keywords():
        if pattern.search(normalized_text) or (len(kw_compact) > 3 and kw_compact in compact_text):
            matched_keywords.append(kw_clean)

    strict = strict_titles_enabled()
    if not matched_keywords and not strict:
        return False, "No matching profile keywords found in post"

    if Config.KUBERNETES_MODE and not K8S_ROLE_REGEX.search(normalized_text):
        return False, "Mentions Kubernetes but not for a DevOps/SRE/Platform/Cloud/K8s role"

    # ── 1b. Strict Profile Domain / Role-Title Guardrail ──────
    if strict:
        # A skill in a description or a second, unrelated opening is insufficient for outreach.
        lines = [line for line in re.split(r"[\n;!?]+|\.\s+", post_text)
                 if not _TEAM_REFERENCE.search(_words(line))]
        titles = _role_titles("\n".join(lines))
        if not titles or not all(matches_target_title(title, post_text) for title in titles):
            return False, "Missing, mixed or off-target role titles"
        # Keep qualifiers such as "(Java)" after the role noun, which _role_titles trims.
        if any(_excluded_title(line) for line in lines if _TITLE_RE.search(line)):
            return False, "Excluded role or technology in title"
    off_domain = None if strict else _is_off_domain_role_title(post_text)
    if off_domain:
        return False, f"Off-domain role title ('{off_domain}') not in active profile roles"

    # ── 2. Check Leadership / Excluded Title Mismatch ──────────
    if Config.MAX_TARGET_EXPERIENCE <= 4:
        leadership_re = _get_leadership_regex()
        if leadership_re:
            leadership_match = leadership_re.search(post_text)
            if leadership_match:
                return False, f"Post requires excluded seniority ({leadership_match.group(1)})"

    # ── 3. Check Years of Experience ──────────────────────────
    exp_info = extract_required_experience(post_text)

    if exp_info["min_years"] is not None and exp_info["min_years"] > Config.MAX_TARGET_EXPERIENCE:
        return False, f"Requires {exp_info['min_years']}+ years exp (exceeds target of <= {Config.MAX_TARGET_EXPERIENCE} yrs)"

    evidence = ", ".join(matched_keywords[:3]) or "web development responsibilities"
    return True, f"Matched keywords: {evidence} | Exp: <= {Config.MAX_TARGET_EXPERIENCE} yrs"
