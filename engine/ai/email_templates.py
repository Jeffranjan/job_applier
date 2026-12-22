"""
engine/ai/email_templates.py
Template emails and subjects for when no AI provider answers or an AI draft fails a check.

Your own wording lives in YOUR profile folder, never in this code: profiles/<name>/email_templates.json
(gitignored; see profiles/_template/email_templates.example.json). If that file is missing or invalid, the
generic templates below are used. The same file can give the AI a tone guide per kind of opening.

Do NOT add a sign-off or name at the end of a template: SMTPHandler.attach_signature() strips closings and
appends the verified signature.
"""

import json
import os
import random
import re

from engine.ai.relevance_filter import extract_required_experience
from engine.core.config import PROFILES_DIR, Config
from engine.core.log import get_logger

log = get_logger(__name__)


# Software Engineer + Cloud/DevOps style (spam-clean)
_FALLBACK_BODIES = [
    """Hi there,

I came across your post regarding the {role} opportunity and would like to express my strong interest.

As a Software Engineer with {experience} of hands-on experience and a deep focus on software development, cloud platforms (AWS/GCP), and DevOps, I build scalable backend services while automating CI/CD delivery and containerized infrastructure (Docker, Kubernetes, Terraform). My core strengths span {top_skills}, allowing me to write clean, resilient code and deploy it reliably to production.

I would welcome the opportunity to discuss how my combined software development and cloud/DevOps background can add immediate value to your team. Please find my updated resume attached for your review.""",
    """Hello,

Your post caught my attention — the blend of engineering challenges and modern delivery aligns closely with my work over the past {experience}.

I am a Software Engineer with practical expertise across {top_skills}, focused on bridging modern backend development (Python, Go, APIs) with cloud automation, Kubernetes orchestration, and proactive observability (Prometheus, Grafana). I take strong ownership of both application logic and the cloud infrastructure powering it.

My single-page resume is attached, and I would be glad to connect for a quick conversation.""",
    """Hi,

I saw your hiring post and wanted to reach out directly regarding the {role} position.

I am a Software Engineer with {experience} of hands-on experience across {top_skills}, with a strong commitment to scalable software engineering, cloud architecture, and DevOps practices. Whether architecting backend services, streamlining automated deployment pipelines, or troubleshooting production systems, I focus on delivering speed and stability.

I believe my engineering foundation and cloud/DevOps skill set align well with your team's goals. Please find my updated resume attached for your review.""",
    """Hi there,

I came across your opening for the {role} role and would love to be considered.

Over the past {experience}, I have combined software engineering with cloud and DevOps automation across {top_skills}. My work centers on building maintainable services, containerizing workloads, managing cloud infrastructure as code, and keeping production systems highly available and secure.

Please find my updated resume attached for review. I look forward to connecting and discussing how I can contribute to your engineering milestones.""",
]


_FALLBACK_SUBJECTS = [
    "Application: {role} — {name} ({skill1}, {skill2})",
    "Application: {role} at {company} — {name}",
    "{name} — {role} ({skill1}, {skill2} | {experience})",
    "{role} Role — {name} (Resume Attached)",
    "Application: {role} — {name} ({skill1}, {skill2}, {skill3})",
    "{name} — Software Engineer (Cloud & DevOps Focus)",
    "Application: {role} — {name} (Software Engineering & Cloud Background)",
    "Application: {role} — {name} ({experience} Exp)",
]


def _top_skills(limit: int = 8, post_text: str = "") -> list[str]:
    skills = [s.strip().rstrip(".") for s in Config.YOUR_SKILLS.split(",") if s.strip()]
    if not skills:
        return [Config.YOUR_ROLE] if Config.YOUR_ROLE else ["Domain Expertise"]
    if post_text:
        low = post_text.lower()
        matched = [s for s in skills if s.lower() in low]
        rest = [s for s in skills if s.lower() not in low]
        skills = matched + rest
    return skills[:limit]


def _clean_company_for_subject(company: str) -> str:
    """Return company only if it looks like a short organization name, not a recruiter headline."""
    c = (company or "").strip()
    if not c or len(c) > 35:
        return ""
    low = c.lower()
    if any(word in low for word in ("hiring", "recruiter", "talent", "hr ", "|", "engineer", "specialist", "lead")):
        return ""
    return c


# ── Your own templates (profiles/<name>/email_templates.json) ───────────────────────────────
_CACHE: dict[str, dict | None] = {}


def _valid(data) -> dict | None:
    """Keep only tracks that have at least one body; None when nothing usable is in the file."""
    if not isinstance(data, dict) or not isinstance(data.get("tracks"), dict):
        return None
    tracks = {k: v for k, v in data["tracks"].items()
              if isinstance(v, dict) and isinstance(v.get("bodies"), list) and any(isinstance(b, str) and b.strip() for b in v["bodies"])}
    if not tracks:
        return None
    default = data.get("default_track") if data.get("default_track") in tracks else next(iter(tracks))
    return {**data, "tracks": tracks, "default_track": default}


def profile_templates() -> dict | None:
    """This profile's templates, or None (then the generic ones are used). Read once per profile."""
    name = os.path.basename(Config.PROFILE_NAME or "")
    if name in _CACHE:
        return _CACHE[name]
    path = os.path.join(PROFILES_DIR, name, "email_templates.json")
    loaded = None
    if name and os.path.isfile(path):
        try:
            with open(path, encoding="utf-8") as f:
                loaded = _valid(json.load(f))
        except (OSError, ValueError):
            loaded = None
        if loaded is None:
            log.warning(f"[Email] profiles/{name}/email_templates.json is missing bodies or not valid JSON: using the generic templates")
    _CACHE[name] = loaded
    return loaded


def _hit(words, text: str) -> bool:
    return any(w.lower() in text for w in words or [])


def detect_track(post_text: str, tpl: dict) -> str:
    """The track whose keywords appear most in the post; ties and no match fall back to default_track."""
    low = (post_text or "").lower()
    scores = {k: sum(1 for w in v.get("keywords") or [] if w.lower() in low) for k, v in tpl["tracks"].items()}
    best = max(scores.values(), default=0)
    winners = [k for k, s in scores.items() if s == best and s > 0]
    return winners[0] if len(winners) == 1 else tpl["default_track"]


def _fields(track: dict, company: str = "") -> dict[str, str]:
    exp = (Config.YOUR_EXPERIENCE or "").strip()
    return {"name": (Config.YOUR_NAME or "Candidate").strip(), "exp": exp[:1].lower() + exp[1:],
            "title": str(track.get("title") or _short_role()), "company": company}


def _fill(text: str, fields: dict[str, str]) -> str | None:
    try:
        return text.format(**fields)
    except (KeyError, IndexError, ValueError):
        return None          # a typo in your file must never break sending: that line is skipped


def ai_guidance(post_text: str = "") -> str:
    """Your tone guide for the AI, for this kind of opening ("" when you have none)."""
    tpl = profile_templates()
    if not tpl:
        return ""
    return str(tpl["tracks"][detect_track(post_text, tpl)].get("ai_guidance") or "")


def _profile_body(post_text: str, tpl: dict) -> str | None:
    track = tpl["tracks"][detect_track(post_text, tpl)]
    bodies = [b for b in (_fill(x, _fields(track)) for x in track["bodies"] if isinstance(x, str)) if b and b.strip()]
    if not bodies:
        return None
    body = random.choice(bodies)
    line = str(tpl.get("timezone_line") or "").strip()
    if line and _hit(tpl.get("timezone_triggers"), (post_text or "").lower()):
        head, _, last = body.rpartition("\n\n")           # before the closing paragraph
        body = f"{head}\n\n{line}\n\n{last}" if head else f"{line}\n\n{body}"
    return body


def _profile_subject(company: str, post_text: str, tpl: dict) -> str | None:
    track = tpl["tracks"][detect_track(post_text, tpl)]
    clean_co = _clean_company_for_subject(company)
    remote = _hit(tpl.get("remote_triggers"), (post_text or "").lower())
    pool = (track.get("subjects_remote") if remote and track.get("subjects_remote") else track.get("subjects")) or []
    pool = [*pool, *((track.get("subjects_company") or []) if clean_co else [])]
    filled = [s for s in (_fill(x, _fields(track, clean_co)) for x in pool if isinstance(x, str)) if s and s.strip()]
    return random.choice(filled)[:85] if filled else None


_FULL_STACK_FALLBACK_BODIES = (
    "Hi there,\n\nI saw your hiring post and would like to apply. I'm a {role} with {experience} of experience "
    "building full-stack applications with {top_skills}.\n\n"
    "{value_line}I've attached my resume and would welcome a brief conversation.",
    "Hello,\n\nYour post caught my attention. I have {experience} of experience as a {role}, "
    "working across the front end and back end with {top_skills}.\n\n"
    "{value_line}My resume is attached for your review.",
)


def fallback_email_body(post_text: str = "") -> str:
    """Pick a random spam-clean fallback: your profile's own template if it has one, else a generic one."""
    tpl = profile_templates()
    if tpl:
        body = _profile_body(post_text, tpl)
        if body:
            return ensure_experience_note(body, post_text)

    is_full_stack = re.search(r"\bfull[\s-]*stack\b", Config.YOUR_ROLE, re.I)
    templates = _FULL_STACK_FALLBACK_BODIES if is_full_stack else _FALLBACK_BODIES
    template = random.choice(templates)
    value_line = f"{Config.YOUR_VALUE_PROPOSITION.strip()} " if Config.YOUR_VALUE_PROPOSITION.strip() else ""
    body = template.format(
        role=Config.YOUR_ROLE,
        experience=Config.YOUR_EXPERIENCE,
        top_skills=", ".join(_top_skills(8, post_text)),
        value_line=value_line,
    )
    return ensure_experience_note(body, post_text)


def candidate_experience_years() -> float | None:
    """Your years of experience from YOUR_EXPERIENCE: "2 years", "1.5 yrs", "1 year 6 months", "18 months", "fresher"."""
    raw = (Config.YOUR_EXPERIENCE or "").strip().lower()
    if not raw:
        return None
    years = re.search(r"(\d+(?:\.\d+)?)\s*\+?\s*(?:years?|yrs?|y\b)", raw)
    months = re.search(r"(\d+(?:\.\d+)?)\s*(?:months?|mos?\b|m\b)", raw)
    if years or months:
        return round((float(years.group(1)) if years else 0.0) + (float(months.group(1)) / 12 if months else 0.0), 2)
    m = re.search(r"(\d+(?:\.\d+)?)", raw)
    if m:
        return float(m.group(1))
    if any(w in raw for w in ("fresher", "entry", "intern", "graduate")):
        return 0.0
    return None


def needs_experience_note(post_text: str = "") -> bool:
    """True when the post's minimum years are above yours ("3-5 years" with 2). Within the range ("1-3 years" with 2)
    or a ceiling ("up to 4 years") needs no note."""
    if not post_text or not post_text.strip():
        return False
    cand = candidate_experience_years()
    if cand is None:
        return False
    req_min = extract_required_experience(post_text).get("min_years")
    return req_min is not None and req_min > cand


def experience_stretch_guidance(post_text: str = "") -> str:
    """Prompt instruction when a relevant post asks for more experience than Config.YOUR_EXPERIENCE."""
    if not needs_experience_note(post_text):
        return ""
    return (
        f"Experience Note: This post asks for more experience than your {Config.YOUR_EXPERIENCE}. "
        "Include ONE honest, confident sentence noting that while you have slightly less formal experience, "
        "you bring strong hands-on potential and can reliably deliver the work."
    )


def ensure_experience_note(body: str, post_text: str = "") -> str:
    """Append an honest lower-experience/high-potential sentence if the post asks for higher experience."""
    if not body or not needs_experience_note(post_text):
        return body
    low = body.lower()
    already = (
        "less experience", "less formal experience", "fewer years",
        "strong potential", "strong hands-on potential", "deliver the work",
        "capable of delivering", "bridge the gap",
    )
    if any(k in low for k in already):
        return body
    sentence = (
        "While I may have slightly less formal experience than listed, I bring strong hands-on potential "
        "and am confident in my ability to deliver the work effectively."
    )
    paras = [p for p in body.strip().split("\n\n") if p.strip()]
    if len(paras) >= 2 and len(paras[-1].split()) <= 30:       # keep the closing line last
        return "\n\n".join([*paras[:-1], sentence, paras[-1]])
    return body.rstrip() + "\n\n" + sentence


def ensure_availability_line(body: str) -> str:
    """Append an availability sentence if YOUR_NOTICE_PERIOD is set and the body doesn't already say it."""
    notice = (Config.active_notice_period() or "").strip()
    if not notice or not body:
        return body
    low = body.lower()
    already = ("immediate joiner", "join immediately", "start immediately", "start right away",
               "immediately available", "available to join", "notice period", notice.lower())
    if any(k in low for k in already):
        return body
    if "immediate" in notice.lower():
        sentence = "I am an immediate joiner and can start right away."
    else:
        sentence = f"Availability: {notice}."
    return body.rstrip() + "\n\n" + sentence


def _short_role() -> str:
    role = (Config.YOUR_ROLE or "Candidate").strip()
    if len(role) <= 38:
        return role
    for sep in ("|", "/", "—", "-"):
        if sep in role:
            head = role.split(sep, 1)[0].strip()
            if head:
                return head
    return role[:38].strip()


def fallback_subject(company: str = "", post_text: str = "") -> str:
    """Pick a random spam-clean fallback subject tailored to the active profile."""
    clean_co = _clean_company_for_subject(company)
    short_role = _short_role()

    tpl = profile_templates()
    if tpl:
        subject = _profile_subject(company, post_text, tpl)
        if subject:
            return subject

    skills_list = _top_skills(3, post_text)
    has_two_skills = len(skills_list) >= 2
    short_role = _short_role()

    candidates = []
    for tmpl in _FALLBACK_SUBJECTS:
        if "{company}" in tmpl and not clean_co:
            continue
        if "{skill2}" in tmpl and not has_two_skills:
            continue
        candidates.append(tmpl)
    if not candidates:
        candidates = ["{role} Role — {name} (Resume Attached)"]

    short_skills = [s.split("(", 1)[0].strip() for s in skills_list if s.split("(", 1)[0].strip()]
    s1 = short_skills[0][:24] if len(short_skills) > 0 else short_role
    s2 = short_skills[1][:24] if len(short_skills) > 1 else Config.YOUR_EXPERIENCE
    s3 = short_skills[2][:24] if len(short_skills) > 2 else Config.YOUR_EXPERIENCE

    rendered = []
    for tmpl in candidates:
        cand = tmpl.format(
            name=Config.YOUR_NAME,
            role=short_role,
            experience=Config.YOUR_EXPERIENCE,
            company=clean_co or "your team",
            skill1=s1,
            skill2=s2,
            skill3=s3,
        )
        if len(cand) <= 85:
            rendered.append(cand)
    if not rendered:
        return f"{short_role} Role — {Config.YOUR_NAME}"[:85]
    return random.choice(rendered)
