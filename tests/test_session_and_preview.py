from types import SimpleNamespace
from unittest.mock import Mock

from playwright.sync_api import Error as PlaywrightError

from personal.linkedin.scraper import session_manager as linkedin
from personal.wellfound.session import session_manager as wellfound


def _tab(url, *, live_url=None):
    page = Mock(url=url)
    page.is_closed.return_value = False
    page.evaluate.return_value = live_url or url
    return page


def test_linkedin_login_tracks_redirect_without_blocking_for_input(monkeypatch):
    main_tab = _tab("https://www.linkedin.com/checkpoint/challenge")
    next_tab = _tab("https://www.linkedin.com/login", live_url="https://www.linkedin.com/feed/")
    context = SimpleNamespace(pages=[main_tab], cookies=Mock(return_value=[]))
    monkeypatch.setattr(linkedin, "resilient_goto", Mock())
    monkeypatch.setattr(linkedin, "_human_pause", Mock())
    monkeypatch.setattr(linkedin, "_enter_pressed", lambda: False)
    monkeypatch.setattr(linkedin.time, "sleep", lambda _seconds: context.pages.append(next_tab))
    saved = Mock()
    monkeypatch.setattr(linkedin, "save_cookies", saved)

    assert linkedin.manual_login(main_tab, context) is next_tab
    saved.assert_called_once_with(context)
    assert not linkedin._is_on_feed("https://example.com/feed/?next=https://www.linkedin.com/")


def test_wellfound_named_sessions_use_their_own_cookie_files(tmp_path, monkeypatch):
    session_dir = tmp_path / "session" / "wellfound"
    session_dir.mkdir(parents=True)
    default_file = session_dir / "wf_cookies.json"
    default_file.write_text("[]")
    monkeypatch.setattr(wellfound, "SESSION_DIR", session_dir)
    monkeypatch.setattr(wellfound, "SESSION_FILE", default_file)
    monkeypatch.setattr(wellfound, "data_path", tmp_path.joinpath)

    named_file = wellfound.get_session_file("example")
    assert named_file == wellfound.get_target_save_file("example")
    assert named_file != default_file
    assert not named_file.exists()

    from personal.wellfound.config import WellfoundConfig

    monkeypatch.setattr(WellfoundConfig, "PROFILE_NAME", "example")
    monkeypatch.setattr(WellfoundConfig, "EMAIL", "")
    monkeypatch.setattr(WellfoundConfig, "PASSWORD", "")
    assert not WellfoundConfig.validate(check_smtp=False)
    legacy = tmp_path / "wellfound" / "session" / named_file.name
    legacy.parent.mkdir(parents=True)
    legacy.write_text("[]")
    assert wellfound.get_session_file("example") == legacy
    assert WellfoundConfig.validate(check_smtp=False)
    named_file.write_text("[]")
    assert wellfound.get_session_file("example") == named_file
    assert WellfoundConfig.validate(check_smtp=False)


def test_wellfound_jobs_tab_and_visible_browser_fallback(monkeypatch):
    login = _tab("https://wellfound.com/login")
    jobs = _tab("https://wellfound.com/login", live_url="https://wellfound.com/jobs")
    for tab in (login, jobs):
        tab.locator.return_value.count.return_value = 0
        tab.locator.return_value.filter.return_value.count.return_value = 0
    monkeypatch.setattr(wellfound, "LOGIN_WAIT_SECONDS", 1)
    confirmed = Mock(return_value="in")
    monkeypatch.setattr(wellfound, "check_login", confirmed)
    assert wellfound._wait_for_you(login, SimpleNamespace(pages=[login, jobs]), "example", "", "", submit=False) is jobs
    confirmed.assert_called_once_with(jobs)

    fallback_browser = object()
    launch = Mock(side_effect=[PlaywrightError("Chrome unavailable"), fallback_browser])
    monkeypatch.setattr(wellfound.BaseConfig, "is_non_interactive", Mock(return_value=False))
    playwright = SimpleNamespace(chromium=SimpleNamespace(launch=launch))
    assert wellfound.launch_browser(playwright, headless=False, args=[]) is fallback_browser
    assert launch.call_args_list[0].kwargs["channel"] == "chrome"
    assert "channel" not in launch.call_args_list[1].kwargs


def test_wellfound_dry_run_never_constructs_mailer(monkeypatch):
    import personal.wellfound.main as pipeline
    monkeypatch.setattr(pipeline.Config, "load", Mock())
    monkeypatch.setattr(pipeline.Config, "PROFILE_NAME", "default")
    monkeypatch.setattr(pipeline.Config, "validate", Mock(return_value=True))
    monkeypatch.setattr(pipeline.Config, "SCRAPE_MODE", False)
    monkeypatch.setattr(pipeline.Config, "AUTO_APPLY", False)
    monkeypatch.setattr(pipeline, "check_llm_status", Mock(return_value={}))
    monkeypatch.setattr(pipeline, "_print_summary", Mock())
    db = Mock()
    db.jobs.find.return_value = [{"job_id": "new", "emails": ["recruiter@company.dev"]}]
    db.applied.find.return_value = []
    monkeypatch.setattr(pipeline, "WellfoundMongoHandler", Mock(return_value=db))
    mailer = Mock(side_effect=AssertionError("dry-run reached SMTP"))
    monkeypatch.setattr(pipeline, "SMTPHandler", mailer)

    pipeline.run_pipeline(pipeline.parse_args(["--dry-run", "--all-roles"]))

    mailer.assert_not_called()
    db.save_email.assert_not_called()
    pipeline._print_summary.assert_called_once()
