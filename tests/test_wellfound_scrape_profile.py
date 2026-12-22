"""
Wellfound scraping is profile-oriented: only the person's roles are kept WHILE scraping (broad: extra jobs are
fine, missing one is not, so every page is read), saved jobs are tagged with the profile, and only jobs that fit
ALL the profile's answers are applied to. Offline (fake page).
"""

import os
import uuid
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from personal.wellfound.role_filter import is_desired_job
from personal.wellfound.scraper import job_scraper as js

DEVOPS = ["devops", "site reliability", "platform engineer", "cloud engineer"]


def job(jid, title, **kw):
    return {"job_id": jid, "title": title, "description": kw.get("description", ""), "min_exp": kw.get("min_exp", 0),
            "max_exp": kw.get("max_exp", 99), "remote": True, "location": "", "company": "Acme"}


def keep_devops(j):
    return is_desired_job(j, title_keywords=DEVOPS, exclude=[], max_experience=3)


@pytest.fixture
def fake_site(monkeypatch):
    """pages: {url: [jobs]}; records every URL visited."""
    site = SimpleNamespace(pages={}, visited=[], url=None)

    class Page:
        def goto(self, url, **kw):
            site.visited.append(url)
            site.url = url

    monkeypatch.setattr(js, "_wait_for_react", lambda page, seconds=0: None)
    monkeypatch.setattr(js.time, "sleep", lambda s: None)
    monkeypatch.setattr(js, "_parse_apollo_state", lambda page: [dict(j) for j in site.pages.get(site.url, [])])
    site.page = Page()
    return site


BASE = "https://wellfound.com/role/r/devops-engineer"


def test_location_search_puts_the_role_before_the_location(fake_site):
    india = "https://wellfound.com/role/l/devops-engineer/india"
    fake_site.pages = {india: [job("1", "DevOps Engineer")]}
    results = js.scrape_wellfound_jobs(fake_site.page, ["devops-engineer"], location_slug="India")
    assert [j["job_id"] for j in results] == ["1"]
    assert fake_site.visited == [india, f"{india}?page=2"]


def test_location_scrape_saves_fresh_and_reposted_jobs_page_by_page(fake_site):
    india = "https://wellfound.com/role/l/devops-engineer/india"
    now = datetime.now(UTC)
    old, saved, reposted, fresh = (job(jid, "DevOps Engineer") for jid in ("old", "saved", "reposted", "fresh"))
    old["posted_at"] = now - timedelta(days=8)
    saved["posted_at"] = now - timedelta(days=2)
    reposted["posted_at"] = fresh["posted_at"] = now
    fake_site.pages = {india: [old, saved, reposted, fresh]}
    on_page = Mock()

    results = js.scrape_wellfound_jobs(
        fake_site.page, ["devops-engineer"], location_slug="india", on_page=on_page, max_age_days=7,
        known={"saved": saved["posted_at"], "reposted": saved["posted_at"]},
    )

    assert [j["job_id"] for j in results] == ["reposted", "fresh"]
    on_page.assert_called_once_with(results)


def test_http_404_is_reported_without_waiting_for_listings(fake_site, monkeypatch, caplog):
    monkeypatch.setattr(fake_site.page, "goto", Mock(return_value=SimpleNamespace(status=404)))
    wait = Mock()
    monkeypatch.setattr(js, "_wait_for_react", wait)

    assert js.scrape_wellfound_jobs(fake_site.page, ["devops-engineer"]) == []
    assert "HTTP 404" in caplog.text
    wait.assert_not_called()


def test_only_profile_jobs_are_kept_and_reasons_counted(fake_site):
    fake_site.pages = {
        BASE: [job("1", "DevOps Engineer"), job("2", "Account Executive"), job("3", "Senior Product Designer")],
        BASE + "?page=2": [job("4", "Site Reliability Engineer"), job("5", "Head of Sales")],
        BASE + "?page=3": [job("6", "Cloud Engineer")],
    }
    stats = {}
    out = js.scrape_wellfound_jobs(fake_site.page, ["devops-engineer"], location_slug="remote", keep=keep_devops,
                                   stats=stats)
    assert [j["job_id"] for j in out] == ["1", "4", "6"]
    assert all(j["role_slug"] == "devops-engineer" for j in out)
    assert stats["listings"] == 6 and stats["kept"] == 3 and stats["pages"] == 3
    assert stats["skipped"]["title is not one of your roles"] == 3


def test_every_page_is_read_even_after_one_with_nothing_for_the_profile(fake_site):
    fake_site.pages = {
        BASE: [job("1", "DevOps Engineer")],
        BASE + "?page=2": [job("2", "Account Executive"), job("3", "Graphic Designer")],
        BASE + "?page=3": [job("4", "Platform Engineer")],
    }
    out = js.scrape_wellfound_jobs(fake_site.page, ["devops-engineer"], location_slug="remote", keep=keep_devops)
    assert [j["job_id"] for j in out] == ["1", "4"]           # extra pages are fine, a missed job is not


def test_a_page_of_already_seen_jobs_does_not_end_a_role(fake_site):
    sre = "https://wellfound.com/role/r/site-reliability-engineer"
    fake_site.pages = {BASE: [job("1", "DevOps Engineer"), job("2", "Site Reliability Engineer")],
                       sre: [job("1", "DevOps Engineer"), job("2", "Site Reliability Engineer")],   # same startups
                       sre + "?page=2": [job("7", "Site Reliability Engineer II")]}
    out = js.scrape_wellfound_jobs(fake_site.page, ["devops-engineer", "site-reliability-engineer"],
                                   location_slug="remote", keep=keep_devops)
    assert [j["job_id"] for j in out] == ["1", "2", "7"]
    assert sre + "?page=2" in fake_site.visited


def test_an_empty_page_ends_a_role(fake_site):
    fake_site.pages = {BASE: [job("1", "DevOps Engineer")]}
    js.scrape_wellfound_jobs(fake_site.page, ["devops-engineer"], location_slug="remote", keep=keep_devops)
    assert BASE + "?page=3" not in fake_site.visited


def test_completed_page_is_delivered_before_a_browser_disconnect(fake_site, monkeypatch):
    fake_site.pages = {BASE: [job("1", "DevOps Engineer")]}
    goto = fake_site.page.goto
    on_page = Mock()

    def disconnect_on_second_page(url, **kw):
        if url != BASE:
            on_page.assert_called_once()
            raise RuntimeError("Page.goto: Target page, context or browser has been closed")
        goto(url, **kw)

    monkeypatch.setattr(fake_site.page, "goto", disconnect_on_second_page)
    with pytest.raises(js.BrowserClosedError):
        js.scrape_wellfound_jobs(fake_site.page, ["devops-engineer"], location_slug="remote",
                                keep=keep_devops, on_page=on_page)
    assert [j["job_id"] for j in on_page.call_args.args[0]] == ["1"]


def test_experience_is_parsed_before_the_profile_filter(fake_site):
    fake_site.pages = {BASE: [job("1", "DevOps Engineer", description="You have 5+ years of Kubernetes experience"),
                              job("2", "Platform Engineer", description="1-2 years of experience")]}
    stats = {}
    out = js.scrape_wellfound_jobs(fake_site.page, ["devops-engineer"], location_slug="remote", keep=keep_devops,
                                   stats=stats)
    assert [j["job_id"] for j in out] == ["2"] and out[0]["min_exp"] == 1
    assert any(r.startswith("needs 5+ years") for r in stats["skipped"])


def test_jobs_are_deduplicated_across_role_pages(fake_site):
    sre = "https://wellfound.com/role/r/site-reliability-engineer"
    fake_site.pages = {BASE: [job("1", "DevOps / SRE Engineer")],
                       sre: [job("1", "DevOps / SRE Engineer"), job("7", "Site Reliability Engineer")]}
    out = js.scrape_wellfound_jobs(fake_site.page, ["devops-engineer", "site-reliability-engineer"],
                                   location_slug="remote", keep=keep_devops)
    assert [(j["job_id"], j["role_slug"]) for j in out] == [("1", "devops-engineer"), ("7", "site-reliability-engineer")]


def test_all_roles_keeps_every_listing(fake_site):
    fake_site.pages = {BASE: [job("1", "DevOps Engineer"), job("2", "Account Executive")],
                       BASE + "?page=2": [job("3", "Head of Sales")]}
    out = js.scrape_wellfound_jobs(fake_site.page, ["devops-engineer"], location_slug="remote", keep=None)
    assert [j["job_id"] for j in out] == ["1", "2", "3"]


# ── the pipeline wires it up ──────────────────────────────────
@pytest.mark.parametrize("all_roles", [False, True])
@pytest.mark.parametrize("interrupted", [False, True])
def test_pipeline_scrapes_with_the_profile_filter_and_tags_saves(monkeypatch, all_roles, interrupted):
    import personal.wellfound.main as wm
    from personal.wellfound.config import WellfoundConfig as C

    seen, saved = {}, []
    listings = [job("1", "DevOps Engineer"), job("2", "Account Executive"), job("3", "Senior DevOps Engineer")]

    def fake_scrape(page, role_slugs, location_slug, keep=None, stats=None, on_page=None, **_latest_only):
        seen["keep"], seen["slugs"] = keep, role_slugs
        stats.update(listings=len(listings), skipped=js.Counter())
        kept = [j for j in listings if keep is None or keep(j)[0]]
        on_page(kept)
        if interrupted:
            raise js.BrowserClosedError("closed while loading more jobs")
        return kept

    class FakeDB:
        jobs = SimpleNamespace(find=lambda *a, **k: [])

        def __init__(self, **kw):
            pass

        def clean_false_already_applied(self):
            pass

        def save_job(self, j, profile=None):
            saved.append((j["job_id"], profile))
            return True

        def close(self):
            pass

    browser = Mock()
    browser.close.side_effect = RuntimeError("Browser.close: Connection closed while reading from the driver")
    playwright = Mock()
    monkeypatch.setattr(wm, "scrape_wellfound_jobs", fake_scrape)
    monkeypatch.setattr(wm, "WellfoundMongoHandler", FakeDB)
    authenticate = Mock(return_value=(playwright, browser, None, object()))
    monkeypatch.setattr(wm, "get_authenticated_browser", authenticate)
    monkeypatch.setattr(wm, "check_llm_status", dict)
    monkeypatch.setattr(C, "validate", Mock(return_value=True))
    monkeypatch.setattr(C, "SCRAPE_MODE", True)
    monkeypatch.setattr(C, "AUTO_APPLY", True)
    for k, v in {"PROFILE_NAME": "sidharth", "ROLE_SLUGS": ["devops-engineer"], "TITLE_KEYWORDS": DEVOPS,
                 "EXCLUDE_TITLE_KEYWORDS": [], "MAX_TARGET_EXPERIENCE": 3.0, "LOCATION_SLUG": "worldwide",
                 "ROLE_PHRASES": ["devops engineer"], "TARGET_ROLE_KEYWORDS": ["devops", "kubernetes"],
                 "ANY_TECH_JOB": False, "TECH_EXCEPT": [], "COFOUNDER_JOBS": False, "EQUITY_ONLY_JOBS": False,
                 "VOLUNTEER_JOBS": False, "INTERNSHIPS": False, "CONTRACT_JOBS": True}.items():
        monkeypatch.setattr(C, k, v)
    monkeypatch.setattr(C, "load", classmethod(lambda cls, profile=None: None))     # keep the settings set above

    argv = ["--no-email" if interrupted else "--scrape-only", "--profile", "sidharth"]
    if all_roles:
        argv.append("--all-roles")
    wm.run_pipeline(wm.parse_args(argv))
    authenticate.assert_called_once()
    playwright.stop.assert_called_once()
    if all_roles:
        assert seen["keep"] is None and saved == [("1", "sidharth"), ("2", "sidharth"), ("3", "sidharth")]
    else:
        assert seen["keep"] is wm.is_role_for_profile            # broad while scraping…
        assert saved == [("1", "sidharth"), ("3", "sidharth")]   # …the sales post is never saved
        assert not wm.is_job_relevant(listings[2])[0]            # …and the senior post is saved but not applied to


def test_pipeline_loads_the_requested_person(monkeypatch):
    """--profile goes to WellfoundConfig.load (which loads the root Config too). No --profile and --profile default
    both mean the root .env person: see test_profile_isolation.test_wellfound_without_a_profile_is_the_root_person."""
    import personal.wellfound.main as wm
    from personal.wellfound.config import WellfoundConfig as C

    calls = []
    monkeypatch.setattr(C, "load", classmethod(lambda cls, profile=None: calls.append(profile)))
    monkeypatch.setattr(wm, "print_status_report", lambda **kw: None)
    for argv, expected in ((["--status"], None), (["--status", "--profile", "default"], "default"),
                           (["--status", "--profile", "sidharth"], "sidharth")):
        calls.clear()
        wm.run_pipeline(wm.parse_args(argv))
        assert calls == [expected], argv


def test_an_unknown_profile_stops_with_a_message(capsys):
    import personal.wellfound.main as wm

    with pytest.raises(SystemExit) as stop:
        wm.run_pipeline(wm.parse_args(["--status", "--profile", "no_such_person_x"]))
    assert stop.value.code == 1
    assert "Profile 'no_such_person_x' not found" in capsys.readouterr().out


def test_application_summary_does_not_count_previews_as_submissions(caplog):
    from personal.wellfound.main import _print_summary

    db = Mock()
    db.stats.return_value = {"total_jobs_scraped": 2, "total_applied": 0, "total_emails_found": 0, "total_emails_sent": 0}
    with caplog.at_level("INFO"):
        _print_summary(datetime.now(), [], [{"status": "dry_run"}, {"status": "ineligible"}], [], 0, db)

    assert "Native Applied   : 0" in caplog.text
    assert "Previewed       : 1" in caplog.text


# ── saved jobs remember which profile's search found them ─────
def test_save_job_tags_the_profile():
    from pymongo import MongoClient
    from pymongo.errors import PyMongoError

    from personal.wellfound.database.mongo_handler import WellfoundMongoHandler

    uri = os.environ.get("MONGO_TEST_URI", "mongodb://localhost:27017")
    try:
        MongoClient(uri, serverSelectionTimeoutMS=1500).admin.command("ping")
    except PyMongoError:
        pytest.skip(f"MongoDB not reachable at {uri}")
    name = f"job_applier_test_{uuid.uuid4().hex[:8]}"
    db = WellfoundMongoHandler(uri=uri, db_name=name, jobs_col="jobs", applied_col="applied", emails_col="emails",
                               sent_col="sent")
    try:
        assert db.save_job(job("1", "Platform Engineer"), profile="sidharth") is True
        assert db.save_job(job("1", "Platform Engineer"), profile="sidharth_fullstack") is False   # duplicate
        assert db.save_job(job("1", "Platform Engineer"), profile="sidharth") is False
        assert db.jobs.find_one({"job_id": "1"})["scraped_for"] == ["sidharth", "sidharth_fullstack"]
        assert db.save_job(job("2", "SRE")) is True and "scraped_for" not in db.jobs.find_one({"job_id": "2"})
    finally:
        db.client.drop_database(name)
        db.close()
