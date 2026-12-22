"""
engine/radar/raw_filter.py
Pure rule-based (zero-AI) filtering, detail extraction, scoring, and sorting for X Radar posts.
Used when `--no-ai` / `--raw` is passed (or as a fast deterministic fallback without LLM calls).
"""

from __future__ import annotations

import re
from datetime import UTC, datetime

from engine.linkedin.post_leads import (
    extract_experience_text,
    extract_job_title,
    extract_location,
    extract_phones,
)
from engine.radar.extract import find_emails, link_records

_HIRING_RE = re.compile(
    r"\b(?:we(?:'re|\s+are)\s+hiring|hiring|looking\s+for\s+(?:a|an)|"
    r"open\s+role|open\s+position|job\s+opening|join\s+our\s+team|send\s+(?:your\s+)?(?:cv|resume)|"
    r"apply\s+(?:here|now|at))\b",
    re.I,
)
_CEO_RE = re.compile(r"\b(?:ceo|chief\s+executive|founder|co-?founder)\b", re.I)
_CTO_RE = re.compile(r"\b(?:cto|chief\s+technology|vp\s+(?:of\s+)?eng(?:ineering)?|head\s+of\s+eng(?:ineering)?)\b", re.I)
_COMPANY_RE = re.compile(r"\b(?:startup|company|org|team|engineering\s+team|Series\s+[A-C]|seed\s+round|yc)\b", re.I)
_PRODUCT_RE = re.compile(
    r"\b(?:just\s+launched|launching|we\s+launched|now\s+live|product\s+hunt|show\s+hn|"
    r"#?buildinpublic|#?saas|#?productlaunch|new\s+feature|v\d+\.\d+|beta\s+launch)\b",
    re.I,
)


def detect_targets(post: dict) -> list[str]:
    """Detect which X search targets (ceo, cto, companies, product, hiring) a post matches."""
    text = post.get("text") or ""
    author = post.get("author") or {}
    combined = f"{text} {author.get('name', '')} {author.get('handle', '')}"
    found: list[str] = []
    if _CEO_RE.search(combined):
        found.append("ceo")
    if _CTO_RE.search(combined):
        found.append("cto")
    if _COMPANY_RE.search(combined):
        found.append("companies")
    if _PRODUCT_RE.search(combined):
        found.append("product")
    if _HIRING_RE.search(text):
        found.append("hiring")
    return found


def raw_analyse_post(post: dict, keywords: list[str] | None = None, location: str = "",
                     targets: list[str] | None = None) -> dict:
    """
    Build a deterministic `analysis` + `scores` + `bucket` dict for one X post without calling any LLM.
    Compatible with XStore.save_analyses(), XStore.save_scores(), and views.show_top_discoveries().
    """
    text = post.get("text") or ""
    author = post.get("author") or {}
    low = text.lower()

    emails = find_emails(text)
    phones = extract_phones(text)
    links = link_records(post)
    matched_targets = detect_targets(post)
    kw_list = [k.strip().lower() for k in (keywords or []) if k and len(k.strip()) >= 2]
    matched_kws = [k for k in kw_list if re.search(rf"(?<![a-z0-9]){re.escape(k)}(?![a-z0-9])", low)]

    title = extract_job_title(text)
    exp = extract_experience_text(text)
    loc = extract_location(text)
    is_remote = "remote" in low

    # Classification
    if "hiring" in matched_targets and (emails or phones or links or matched_kws):
        hiring_class = "confirmed_opening"
    elif "hiring" in matched_targets or "ceo" in matched_targets or "cto" in matched_targets:
        hiring_class = "hiring_signal"
    elif "product" in matched_targets:
        hiring_class = "launch_or_product"
    else:
        hiring_class = "none"

    # Deterministic scoring (0-100)
    score = 0
    reasons: list[str] = []
    if emails:
        score += 30
        reasons.append(f"+30 has email ({emails[0]})")
    if phones:
        score += 20
        reasons.append(f"+20 has phone ({phones[0]})")
    if links:
        score += 20
        reasons.append(f"+20 has {len(links)} link(s)")
    if matched_targets:
        pts = 15 if any(t in matched_targets for t in ("hiring", "ceo", "cto")) else 10
        score += pts
        reasons.append(f"+{pts} target signal ({', '.join(matched_targets[:3])})")
    if matched_kws:
        kw_pts = min(20, len(matched_kws) * 5)
        score += kw_pts
        reasons.append(f"+{kw_pts} keywords ({', '.join(matched_kws[:4])})")
    if location and location.lower() in f"{loc} {text}".lower():
        score += 15
        reasons.append(f"+15 location match ({location})")
    if targets and any(t in matched_targets for t in targets):
        score += 10
        reasons.append("+10 requested flag match")

    # Freshness boost
    created = post.get("created_at") or post.get("first_seen")
    if isinstance(created, str) and created:
        try:
            dt = datetime.fromisoformat(created.replace("Z", "+00:00"))
            age_h = (datetime.now(UTC) - (dt if dt.tzinfo else dt.replace(tzinfo=UTC))).total_seconds() / 3600
            if age_h <= 24:
                score += 10
                reasons.append("+10 posted <=24h")
            elif age_h <= 72:
                score += 5
                reasons.append("+5 posted <=72h")
        except ValueError:
            pass

    priority = min(100, score)
    if priority >= 70:
        bucket = "act_now"
    elif priority >= 45:
        bucket = "worth_a_look"
    elif priority >= 25:
        bucket = "watch"
    else:
        bucket = "archived"

    analysis = {
        "status": "raw_filtered",
        "hiring_class": hiring_class,
        "post_types": matched_targets,
        "job": {
            "title": title,
            "experience": exp,
            "location": loc,
            "remote": is_remote,
            "skills": matched_kws,
        },
        "author": {
            "company_name": author.get("name") or "",
            "person_role": next((t.upper() for t in matched_targets if t in ("ceo", "cto")), ""),
        },
        "why": "; ".join(reasons[:3]),
    }
    scores = {
        "relevance": priority,
        "potential": priority,
        "priority": priority,
        "bucket": bucket,
        "reasons": reasons,
    }
    return {"analysis": analysis, "scores": scores, "bucket": bucket}


def sort_raw_posts(posts: list[dict], keywords: list[str] | None = None, location: str = "",
                   targets: list[str] | None = None) -> list[dict]:
    """Score and sort posts descending by deterministic raw priority."""
    enriched = []
    for p in posts:
        res = raw_analyse_post(p, keywords=keywords, location=location, targets=targets)
        enriched.append({**p, **res})
    return sorted(enriched, key=lambda x: -float((x.get("scores") or {}).get("priority") or 0))
