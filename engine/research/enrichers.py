"""
engine/research/enrichers.py
Public, official APIs used to enrich a company:
  • Job boards: the public posting APIs / feeds that applicant-tracking systems publish for career pages
    (Greenhouse, Lever incl. EU, Ashby, Workable, …), so "is this company hiring for my role?" is answered
    from the company's own listings
  • Wikidata (CC0 open data): founders + their X / LinkedIn / GitHub, inception, employees, market cap
  • GitHub public org API: blog, X handle, repos (its public email is context only, never an outreach address)
"""

from __future__ import annotations

import html as html_lib
import re

from engine.research.extractors import html_to_text

# ── Job boards ──────────────────────────────────────────────
_SENIOR = re.compile(r"\b(senior|sr\.?|staff|principal|lead|head|director|vp|manager|architect|chief)\b", re.I)
# Titles that are usually NOT the role a candidate searched for, even when they contain words such as
# "platform" or "cloud" ("Cloud Partner Manager"). Nothing about any field is built in: a term that is part of
# the candidate's own job keywords never rejects a title (a support specialist keeps "Support Specialist").
_OFF_TARGET = re.compile(
    r"\b(account executive|account manager|sales|business development|bdr|sdr|marketing|recruiter|recruiting|"
    r"talent|customer success|success manager|partner manager|partnerships|counsel|legal|finance|accountant|"
    r"designer|product manager|program manager|solutions consultant|support specialist|operations associate|"
    r"intern|internship|apprentice|working student)\b", re.I)
_EXP = re.compile(r"(\d{1,2})\s*\+?\s*(?:-|to)?\s*(?:\d{1,2})?\s*\+?\s*years?", re.I)


def _job(title, location, url, department="", posted=None, remote=None, text="", salary="") -> dict:
    exp = _EXP.search(text or "")
    return {"title": (title or "").strip(), "location": (location or "").strip(), "url": url,
            "department": department or "", "posted_at": posted, "remote": remote,
            "min_experience": int(exp.group(1)) if exp else None, "salary": salary or ""}


def _truthy(value) -> bool | None:
    """Feeds send booleans as true / "True" / "true"; None when the feed doesn't say."""
    if value is None or value == "":
        return None
    return str(value).strip().lower() in ("true", "1", "yes")


def fetch_greenhouse(client, token: str) -> list[dict]:
    data = client.get_json(f"https://boards-api.greenhouse.io/v1/boards/{token}/jobs", params={"content": "true"}) or {}
    jobs = []
    for j in data.get("jobs", []):
        text = html_to_text(html_lib.unescape(j.get("content") or ""))
        jobs.append(_job(j.get("title"), (j.get("location") or {}).get("name"), j.get("absolute_url"),
                         ", ".join(d.get("name", "") for d in j.get("departments", [])), j.get("updated_at"), None, text))
    return jobs


def fetch_lever(client, token: str, host: str = "api.lever.co") -> list[dict]:
    data = client.get_json(f"https://{host}/v0/postings/{token}", params={"mode": "json"}) or []
    return [_job(j.get("text"), (j.get("categories") or {}).get("location"), j.get("hostedUrl"),
                 (j.get("categories") or {}).get("team", ""), j.get("createdAt"),
                 (j.get("workplaceType") == "remote") if j.get("workplaceType") else None,
                 j.get("descriptionPlain") or "") for j in data if isinstance(j, dict)]


def fetch_lever_eu(client, token: str) -> list[dict]:
    """Lever's EU instance (jobs.eu.lever.co) is a separate board on its own API host."""
    return fetch_lever(client, token, host="api.eu.lever.co")


def fetch_ashby(client, token: str) -> list[dict]:
    data = client.get_json(f"https://api.ashbyhq.com/posting-api/job-board/{token}",
                           params={"includeCompensation": "true"}) or {}
    jobs = []
    for j in data.get("jobs", []):
        if not isinstance(j, dict) or j.get("isListed") is False:     # unlisted = meant for direct links only
            continue
        # isRemote is also true for hybrid roles; workplaceType (OnSite / Remote / Hybrid) is exact
        wp = str(j.get("workplaceType") or "").lower()
        remote = (wp == "remote") if wp else j.get("isRemote")
        pay = (j.get("compensation") or {}).get("compensationTierSummary") or ""
        jobs.append(_job(j.get("title"), j.get("location"), j.get("jobUrl"), j.get("department", ""),
                         j.get("publishedAt"), remote, j.get("descriptionPlain") or "", pay))
    return jobs


def fetch_workable(client, token: str) -> list[dict]:
    """Workable's documented public account feed (the widget API behind apply.workable.com/<account>)."""
    data = client.get_json(f"https://apply.workable.com/api/v1/widget/accounts/{token}", params={"details": "true"}) or {}
    jobs = []
    for j in data.get("jobs", []) if isinstance(data, dict) else []:
        place = ", ".join(x for x in (j.get("city"), j.get("country")) if x)
        text = html_to_text(html_lib.unescape(j.get("description") or "")) + " " + str(j.get("experience") or "")
        jobs.append(_job(j.get("title"), place, j.get("url") or j.get("shortlink"), j.get("department", ""),
                         j.get("published_on") or j.get("created_at"), _truthy(j.get("telecommuting")), text))
    return jobs


JOB_FETCHERS = {"greenhouse": fetch_greenhouse, "lever": fetch_lever, "lever_eu": fetch_lever_eu,
                "ashby": fetch_ashby, "workable": fetch_workable}

# Boards whose public API returns the company's own name, so a guessed board token can be verified
BOARD_NAME_URLS = {
    "greenhouse": "https://boards-api.greenhouse.io/v1/boards/{token}",
    "workable": "https://apply.workable.com/api/v1/widget/accounts/{token}",
}


def _words(text: str) -> set[str]:
    return set(re.findall(r"[a-z0-9]+", (text or "").lower()))


def relevant_jobs(jobs: list[dict], keywords: list[str], max_experience: float) -> list[dict]:
    """
    Keep roles matching your keywords, skip off-target and senior titles and roles asking for more experience.
    Your own keywords are never held against you: "Customer Success" is off-target for an engineer but kept for a
    customer-success profile, and "Lead" is senior unless your own titles say lead.
    """
    own = {w for k in keywords for w in _words(k)}
    out = []
    for j in jobs:
        title = j["title"].lower()
        if any(not _words(m.group(0)) <= own for m in _OFF_TARGET.finditer(title)):
            continue
        if keywords and not any(re.search(r"\b" + re.escape(k) + r"\b", title) for k in keywords):
            continue
        senior = [m.group(0).lower().rstrip(".") for m in _SENIOR.finditer(title)]
        if (max_experience <= 3 and any(s not in own for s in senior)
                and not re.search(r"\b(junior|jr|associate|entry|new grad|i)\b", title)):
            continue
        if j.get("min_experience") is not None and j["min_experience"] > max_experience:
            continue
        out.append(j)
    return out


# ── Wikidata ────────────────────────────────────────────────
WIKIDATA_SPARQL = "https://query.wikidata.org/sparql"


def wikidata_lookup(client, domain: str) -> dict:
    """Match the company by its official website (P856) and pull founders with their social handles."""
    variants = " ".join(f'<{s}://{w}{domain}{t}>' for s in ("https", "http") for w in ("", "www.") for t in ("", "/"))
    query = f"""
    SELECT ?co ?coLabel ?inception ?employees ?mcap ?founder ?founderLabel ?x ?li ?gh WHERE {{
      VALUES ?site {{ {variants} }}
      ?co wdt:P856 ?site .
      OPTIONAL {{ ?co wdt:P571 ?inception }}
      OPTIONAL {{ ?co wdt:P1128 ?employees }}
      OPTIONAL {{ ?co wdt:P2226 ?mcap }}
      OPTIONAL {{ ?co wdt:P112 ?founder .
                 OPTIONAL {{ ?founder wdt:P2002 ?x }}
                 OPTIONAL {{ ?founder wdt:P6634 ?li }}
                 OPTIONAL {{ ?founder wdt:P2037 ?gh }} }}
      SERVICE wikibase:label {{ bd:serviceParam wikibase:language "en". }}
    }} LIMIT 30"""
    data = client.get_json(WIKIDATA_SPARQL, params={"format": "json", "query": query},
                           headers={"Accept": "application/sparql-results+json"}) or {}
    rows = data.get("results", {}).get("bindings", [])
    if not rows:
        return {}
    val = lambda r, k: r.get(k, {}).get("value")  # noqa: E731
    out = {"wikidata_id": val(rows[0], "co").rsplit("/", 1)[-1], "name": val(rows[0], "coLabel"),
           "inception": (val(rows[0], "inception") or "")[:10] or None,
           "employees": val(rows[0], "employees"), "market_cap_usd": val(rows[0], "mcap"), "founders": []}
    seen = set()
    for r in rows:
        name = val(r, "founderLabel")
        if not name or name in seen or re.fullmatch(r"Q\d+", name):
            continue
        seen.add(name)
        links = {}
        if val(r, "x"):
            links["x"] = f"https://x.com/{val(r, 'x')}"
        if val(r, "li"):
            links["linkedin"] = f"https://www.linkedin.com/in/{val(r, 'li')}"
        if val(r, "gh"):
            links["github"] = f"https://github.com/{val(r, 'gh')}"
        out["founders"].append({"name": name, "title": "Founder", "links": links, "source": "wikidata"})
    return out


# ── GitHub ──────────────────────────────────────────────────
def github_org(client, org: str, token: str = "") -> dict:
    headers = {"Accept": "application/vnd.github+json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    d = client.get_json(f"https://api.github.com/orgs/{org}", headers=headers) or {}
    if not d:
        return {}
    out = {k: d.get(k) for k in ("login", "name", "blog", "email", "twitter_username", "location",
                                 "public_repos", "followers", "html_url") if d.get(k) not in (None, "")}
    # Open-source products: the org's most-starred public repos (one extra request)
    repos = client.get_json(f"https://api.github.com/orgs/{org}/repos", headers=headers,
                            params={"per_page": 100, "type": "public", "sort": "updated"}) or []
    top = sorted((r for r in repos if isinstance(r, dict) and not r.get("fork") and not r.get("archived")),
                 key=lambda r: r.get("stargazers_count") or 0, reverse=True)[:5]
    if top:
        out["top_repos"] = [{"name": r.get("name"), "description": (r.get("description") or "")[:200],
                             "stars": r.get("stargazers_count") or 0, "language": r.get("language"),
                             "url": r.get("html_url"), "topics": (r.get("topics") or [])[:6]} for r in top]
    return out
