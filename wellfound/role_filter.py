"""
wellfound/role_filter.py
Decide whether a Wellfound job is one you actually want — by its TITLE, not by keywords
buried in the description (which made Sales / Support / Director posts "relevant").

A job is desired when:
  1. its title contains one of your desired role words (WF_TITLE_KEYWORDS, or words derived
     from your WELLFOUND_ROLE_SLUGS), matched as whole words;
  2. its title has no excluded word: seniority (when you target <= 3 years), non-engineering
     roles, or your profile's own exclusions;
  3. its minimum experience fits MAX_TARGET_EXPERIENCE;
  4. it's remote when your location is "remote".
"""

from __future__ import annotations

import re

SENIORITY = ("senior", "sr", "staff", "principal", "lead", "head", "director", "vp", "vice president",
             "manager", "architect", "chief", "distinguished", "fellow", "cto", "ceo")
NON_ENGINEERING = ("sales", "account executive", "account manager", "business development", "customer support",
                   "customer success", "support specialist", "recruiter", "recruiting", "talent", "marketing",
                   "designer", "design", "product manager", "program manager", "project manager", "community",
                   "content", "writer", "counsel", "legal", "finance", "accountant", "hr", "people partner",
                   "operations associate", "presales", "pre-sales", "solutions consultant", "intern",
                   "evangelist", "advocate", "developer relations", "devrel", "teacher", "tutor", "trainer",
                   "volunteer", "unpaid")
# Generic words dropped when deriving title keywords from slugs ("devops-engineer" → "devops")
_GENERIC = {"engineer", "developer", "dev", "specialist", "expert"}
# Slug bases too broad on their own — keep the full phrase ("software-engineer" → "software engineer")
_KEEP_FULL = {"software", "systems", "ai", "data", "cloud", "api", "applied", "full", "stack"}


def _norm(text: str) -> str:
    return " " + re.sub(r"[^a-z0-9+#]+", " ", (text or "").lower()).strip() + " "


def title_keywords_from_slugs(slugs: list[str]) -> list[str]:
    """'site-reliability-engineer' → 'site reliability'; 'software-engineer' → 'software engineer'."""
    out: list[str] = []
    for slug in slugs:
        words = [w for w in slug.lower().split("-") if w]
        core = [w for w in words if w not in _GENERIC]
        phrase = " ".join(words) if (not core or (len(core) == 1 and core[0] in _KEEP_FULL)) else " ".join(core)
        if phrase and phrase not in out:
            out.append(phrase)
    return out


def _has(title_n: str, phrase: str) -> bool:
    return _norm(phrase) in title_n


def is_desired_job(job: dict, *, title_keywords: list[str], exclude: list[str] | None = None,
                   max_experience: float = 3.0, remote_only: bool = False) -> tuple[bool, str]:
    title = job.get("title") or ""
    t = _norm(title)

    matched = [k for k in title_keywords if _has(t, k)]
    if not matched:
        return False, "title is not one of your roles"

    # Words that are part of YOUR desired roles are never excluded (e.g. a Customer Success profile
    # targets "customer success manager": neither "customer success" nor "manager" may block it).
    desired = [_norm(k) for k in title_keywords]
    matched_tokens = {tok for k in matched for tok in _norm(k).split()}

    def is_mine(word: str) -> bool:
        w = _norm(word)
        # part of one of your desired roles, or shares a word with the role this title matched
        return any(w in d for d in desired) or bool(set(w.split()) & matched_tokens)

    blocked = [w for w in (exclude or []) if _has(t, w)]
    if max_experience <= 3:
        blocked += [w for w in SENIORITY if _has(t, w) and not is_mine(w)]
    blocked += [w for w in NON_ENGINEERING if _has(t, w) and not is_mine(w)]
    # An explicit junior marker ("Junior", "Associate") overrides seniority words only — never non-engineering ones
    if blocked and not (set(blocked) <= set(SENIORITY) and re.search(r"\b(junior|jr|associate|entry|new grad|graduate)\b", title, re.I)):
        return False, f"excluded title word: {blocked[0]}"

    try:
        min_exp = float(job.get("min_exp") or 0)
    except (TypeError, ValueError):
        min_exp = 0.0
    if min_exp > max_experience:
        return False, f"needs {min_exp:g}+ years (you target <= {max_experience:g})"

    if remote_only:
        text = f"{title} {job.get('location') or ''}".lower()
        remote = job.get("remote") in (True, "True", "true", 1) or any(
            w in text for w in ("remote", "anywhere", "work from home", "wfh", "distributed"))
        if not remote:
            return False, "not remote"

    return True, f"title matches: {', '.join(matched[:3])}"
