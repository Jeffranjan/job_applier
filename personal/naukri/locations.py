"""
personal/naukri/locations.py
--location for Naukri: which cities (or remote) this run searches and applies to.

  python main.py --naukri --profile NAME --location Pune
  python main.py --naukri --profile NAME --location "Bangalore, Hyderabad"
  python main.py --naukri --profile NAME --location remote --apply-only

The flag replaces NAUKRI_LOCATIONS for this run only. Searches open Naukri's page for each place (remote = Naukri's
work-from-home filter), and only jobs in one of those places are applied to, saved ones included (a job in
"Bengaluru, Hyderabad" counts for --location bangalore). City names match their other spellings (Bengaluru /
Bangalore, Gurugram / Gurgaon, Delhi NCR covers Delhi, Gurugram, Noida…).
"""

from __future__ import annotations

import re
import unicodedata

REMOTE = "remote"
_REMOTE_WORDS = ("remote", "work from home", "wfh", "anywhere", "home based", "permanent remote")

# Each group: the names one place goes by. The first name is the one put in Naukri's search address.
_ALIASES: tuple[tuple[str, ...], ...] = (
    ("bangalore", "bengaluru", "blr"),
    ("gurgaon", "gurugram"),
    ("mumbai", "bombay", "navi mumbai", "thane"),
    ("delhi", "new delhi"),
    ("chennai", "madras"),
    ("kolkata", "calcutta"),
    ("hyderabad", "secunderabad", "hyd"),
    ("pune", "pimpri", "pimpri chinchwad"),
    ("noida", "greater noida"),
    ("kochi", "cochin", "ernakulam"),
    ("thiruvananthapuram", "trivandrum"),
    ("mysore", "mysuru"),
    ("vadodara", "baroda"),
)
_NCR = ("delhi", "new delhi", "gurgaon", "gurugram", "noida", "greater noida", "faridabad", "ghaziabad")


def norm(text: str) -> str:
    """'Bengalūru (Hybrid)' → 'bengaluru hybrid'."""
    t = unicodedata.normalize("NFKD", text or "").encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", " ", t).strip()


def parse_locations(value: str | None) -> list[str]:
    """'Pune, bengaluru ; WFH' → ['pune', 'bangalore', 'remote'] (each place once, Naukri's spelling)."""
    out: list[str] = []
    for part in re.split(r"[,;|/]+", value or ""):
        p = norm(part)
        if not p:
            continue
        if p in _REMOTE_WORDS or p in ("work from home india", "wfh india"):
            p = REMOTE
        else:
            p = next((g[0] for g in _ALIASES if p in g), p)
        if p not in out:
            out.append(p)
    return out


def names_for(place: str) -> tuple[str, ...]:
    """Every name a place goes by (Delhi NCR covers its cities)."""
    p = norm(place)
    if p == REMOTE:
        return _REMOTE_WORDS
    if p in ("ncr", "delhi ncr", "delhi ncr region"):
        return (*_NCR, "ncr", "delhi ncr")
    for g in _ALIASES:
        if p in g:
            return g + (("ncr", "delhi ncr") if p in _NCR else ())
    return (p, "delhi ncr", "ncr") if p in _NCR else (p,)


def job_in(job: dict, places: list[str]) -> bool:
    """Is the job in one of the places? A job's location is read as Naukri shows it ("Bengaluru, Hyderabad",
    "Hybrid - Pune", "Remote"); a job with no location shown doesn't count."""
    text = f" {norm(str(job.get('location') or ''))} "
    if not text.strip() or "global worldwide" in text:
        return False
    for place in places:
        if any(f" {n} " in text for n in names_for(place)):
            return True
        if place == REMOTE and (job.get("remote") in (True, "true", "True", 1)):
            return True
    return False
