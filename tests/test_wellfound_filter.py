"""Wellfound: only YOUR roles are scraped/applied — decided by job title, not description keywords."""

import pytest

from wellfound.role_filter import is_desired_job, title_keywords_from_slugs

DEVOPS = ["devops", "sre", "site reliability", "platform engineer", "cloud engineer", "cloud infrastructure",
          "infrastructure engineer", "kubernetes", "mlops", "release engineer"]


def ok(title, keywords=DEVOPS, **kw):
    job = {"title": title, "min_exp": kw.pop("min_exp", 0), "location": kw.pop("location", ""), "remote": kw.pop("remote", True)}
    return is_desired_job(job, title_keywords=keywords, exclude=kw.pop("exclude", ["director", "vp"]),
                          max_experience=kw.pop("max_experience", 3), remote_only=kw.pop("remote_only", False))[0]


@pytest.mark.parametrize("title", [
    "DevOps Engineer", "Junior DevOps Engineer", "DevOps Engineer II", "Site Reliability Engineer - APAC",
    "Cloud Infrastructure Engineer", "Platform Engineer", "MLOps / DevOps Engineer – AI Infrastructure",
    "Associate DevOps Engineer", "DevOps/SRE Engineer",
])
def test_devops_roles_are_desired(title):
    assert ok(title)


@pytest.mark.parametrize("title", [
    # regressions: these passed the old description-keyword filter
    "Team Leader, Customer Support", "Director of Strategic Accounts (U.S. Mid-Atlantic Education)",
    "Sr. Solutions Architect, Enterprise West (Presales)", "Head of Platform & Infrastructure Engineering",
    "Machine Learning Engineer, Global Public Sector", "Data Engineer II", "Staff Software Engineer",
    "Senior DevOps Engineer", "Lead Site Reliability Engineer", "DevOps Recruiter", "Cloud Infrastructure Evangelist",
    "Volunteer DevOps Engineer", "Product Designer", "AI Field Engineer – Enterprise",
])
def test_unwanted_roles_are_rejected(title):
    assert not ok(title)


def test_whole_words_only():
    assert not ok("Maintenance Technician", keywords=["ai"])        # "ai" inside "maintenance"
    assert not ok("Rapid Prototyper", keywords=["api"])            # "api" inside "rapid"
    assert ok("API Engineer", keywords=["api"])


def test_experience_and_remote_rules():
    assert not ok("DevOps Engineer", min_exp=5)
    assert ok("DevOps Engineer", min_exp=5, max_experience=6)
    assert ok("Senior DevOps Engineer", max_experience=6)          # seniority allowed when you target more years
    assert not ok("DevOps Engineer", remote=False, location="Berlin", remote_only=True)
    assert ok("DevOps Engineer", remote=False, location="Remote (EU)", remote_only=True)


def test_title_keywords_derived_from_role_slugs():
    assert title_keywords_from_slugs(["devops-engineer", "site-reliability-engineer", "software-engineer",
                                      "backend-engineer", "python-developer", "ai-engineer"]) == [
        "devops", "site reliability", "software engineer", "backend", "python", "ai engineer"]


def test_pipeline_uses_title_filter(monkeypatch):
    import wellfound.main as wm
    from wellfound.config import WellfoundConfig as C

    monkeypatch.setattr(C, "TITLE_KEYWORDS", [])
    monkeypatch.setattr(C, "ROLE_SLUGS", ["devops-engineer", "site-reliability-engineer"])
    monkeypatch.setattr(C, "EXCLUDE_TITLE_KEYWORDS", [])
    monkeypatch.setattr(C, "MAX_TARGET_EXPERIENCE", 3.0)
    monkeypatch.setattr(C, "LOCATION_SLUG", "worldwide")
    assert wm.is_job_relevant({"title": "DevOps Engineer", "description": "", "min_exp": 1})[0]
    # description mentioning AWS/Python no longer makes a sales job "relevant"
    assert not wm.is_job_relevant({"title": "Account Executive", "description": "AWS, Python, Kubernetes", "min_exp": 0})[0]


def test_profiles_targeting_non_engineering_roles_are_not_blocked():
    # regression: a Customer Success / Account profile had every desired role excluded as "non-engineering"
    cs = ["customer support", "customer success manager", "account manager", "business analyst"]
    assert ok("Customer Support Specialist", keywords=cs)
    assert ok("Customer Success Manager", keywords=cs)
    assert ok("Key Account Manager", keywords=cs)
    assert not ok("Senior Customer Success Manager", keywords=cs)      # seniority still applies
    assert not ok("Sales Development Representative", keywords=cs)     # not one of the desired roles
    # ...while a DevOps profile still excludes those words
    assert not ok("DevOps Recruiter") and not ok("Engineering Manager")
