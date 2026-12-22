"""Tests for LinkedIn profile-domain guardrail and higher-experience potential note."""

from engine.ai.email_templates import ensure_experience_note, fallback_email_body, needs_experience_note
from engine.ai.email_writer import _profile_prompt_context
from engine.ai.relevance_filter import is_job_relevant
from engine.core.config import Config
from personal.linkedin import main as linkedin_main


def test_off_domain_role_title_rejected_even_with_skill_overlap(monkeypatch):
    monkeypatch.setattr(Config, "YOUR_ROLE", "DevOps & Cloud Engineer")
    monkeypatch.setattr(
        Config,
        "TARGET_ROLE_KEYWORDS",
        ["devops", "cloud", "kubernetes", "aws", "python", "docker"],
    )
    monkeypatch.setattr(Config, "KUBERNETES_MODE", False)
    monkeypatch.setattr(Config, "MAX_TARGET_EXPERIENCE", 3.0)

    # Mentions "docker" and "python", but explicitly hires Frontend / Sales roles
    ok_frontend, reason_fe = is_job_relevant(
        "We are hiring a Frontend Developer (React, TypeScript). Knowledge of Docker is a plus. 2 yrs exp."
    )
    assert not ok_frontend
    assert "Off-domain" in reason_fe

    ok_sales, _ = is_job_relevant(
        "Looking for a Sales Executive for our AWS cloud SaaS platform. Email hr@example.com"
    )
    assert not ok_sales

    # On-domain role passes
    ok_devops, _ = is_job_relevant(
        "We are hiring a DevOps Engineer (AWS, Docker, Kubernetes), 2-3 years experience."
    )
    assert ok_devops

    # Similar roles (same family) pass; a post hiring for several roles passes if one of them fits
    assert is_job_relevant("Hiring Site Reliability Engineer (AWS, Kubernetes), 2 yrs.")[0]
    assert is_job_relevant("Hiring Platform Engineer - Docker, AWS, 1-3 years")[0]
    assert is_job_relevant("Hiring Frontend Developer, DevOps Engineer and QA. AWS, Docker. 2 yrs")[0]
    # A non-tech function stays off-target even when it names a tech word
    assert not is_job_relevant("We are hiring an AWS Sales Executive, 2 yrs, cloud")[0]


def test_customer_support_profile_blocks_engineering_roles(monkeypatch):
    monkeypatch.setattr(Config, "YOUR_ROLE", "Customer Support Specialist")
    monkeypatch.setattr(
        Config,
        "TARGET_ROLE_KEYWORDS",
        ["customer support", "technical support", "saas", "zendesk", "onboarding"],
    )
    monkeypatch.setattr(Config, "KUBERNETES_MODE", False)
    monkeypatch.setattr(Config, "MAX_TARGET_EXPERIENCE", 3.0)

    ok_swe, _ = is_job_relevant(
        "Hiring Software Engineer for our SaaS team, 2 years experience. Email jobs@saas.io"
    )
    assert not ok_swe

    ok_cs, _ = is_job_relevant(
        "Hiring Customer Support Specialist for our SaaS platform (Zendesk), 1-2 yrs."
    )
    assert ok_cs


def test_higher_experience_note_added_to_prompt_and_fallback(monkeypatch):
    monkeypatch.setattr(Config, "YOUR_ROLE", "DevOps Engineer")
    monkeypatch.setattr(Config, "YOUR_EXPERIENCE", "2 years")
    monkeypatch.setattr(Config, "YOUR_SKILLS", "AWS, Docker, Kubernetes, Terraform")
    monkeypatch.setattr(Config, "YOUR_EDUCATION", "")
    monkeypatch.setattr(Config, "YOUR_VALUE_PROPOSITION", "")

    post_higher = "Hiring DevOps Engineer with 3-5 years experience in AWS and Kubernetes."
    assert needs_experience_note(post_higher) is True

    ctx = _profile_prompt_context(post_higher)
    assert "Experience Note:" in ctx["value_prop_line"]
    assert "hands-on potential" in ctx["value_prop_line"]

    fallback = fallback_email_body(post_higher)
    assert "less formal experience" in fallback.lower()
    assert "potential" in fallback.lower()

    # No note when you are within the range or under a ceiling
    post_match = "Hiring DevOps Engineer with 1-2 years experience in AWS."
    assert needs_experience_note(post_match) is False
    assert needs_experience_note("Hiring DevOps Engineer with 2-4 years experience in AWS.") is False
    assert needs_experience_note("Hiring DevOps Engineer, up to 4 years, AWS.") is False
    assert ensure_experience_note("Hello, applying for DevOps.", post_match) == "Hello, applying for DevOps."


def test_pending_leads_for_other_roles_are_not_emailed(monkeypatch):
    monkeypatch.setattr(Config, "YOUR_ROLE", "DevOps Engineer")
    monkeypatch.setattr(Config, "TARGET_ROLE_KEYWORDS", ["devops", "kubernetes", "aws", "docker"])
    monkeypatch.setattr(Config, "KUBERNETES_MODE", False)
    monkeypatch.setattr(Config, "MAX_TARGET_EXPERIENCE", 3.0)

    pending = [
        {"email": "fe@example.com", "post_text": "Hiring Frontend Developer (React). Docker is a plus. 2 yrs exp."},
        {"email": "devops@example.com", "post_text": "Hiring DevOps Engineer (AWS, Docker, Kubernetes), 2 yrs exp."},
        {"email": "sre@example.com", "post_text": "Hiring Site Reliability Engineer (AWS, Kubernetes), 2 yrs exp."},
        {"email": "notext@example.com"},
    ]
    kept = linkedin_main.relevant_pending(pending)
    assert [r["email"] for r in kept] == ["devops@example.com", "sre@example.com"]


def test_wellfound_applies_and_emails_only_for_your_roles(monkeypatch):
    from personal.wellfound import main as wf_main
    from personal.wellfound.config import WellfoundConfig

    monkeypatch.setattr(Config, "YOUR_ROLE", "DevOps Engineer")
    monkeypatch.setattr(Config, "TARGET_ROLE_KEYWORDS", ["devops", "sre", "kubernetes", "aws"])
    monkeypatch.setattr(WellfoundConfig, "TITLE_KEYWORDS", ["devops", "sre", "platform engineer", "software engineer"])
    monkeypatch.setattr(WellfoundConfig, "ANY_TECH_JOB", False)

    assert wf_main.role_guardrail("Site Reliability Engineer")[0]
    assert wf_main.role_guardrail("Software Engineer")[0]                    # a title you listed
    assert wf_main.role_guardrail("Software Engineer - Infrastructure")[0]
    assert not wf_main.role_guardrail("Software Engineer, Frontend")[0]      # listed, but another role family
    assert not wf_main.role_guardrail("AWS Sales Executive")[0]

    pending = [{"email": "a@example.com", "job_title": "DevOps Engineer"},
               {"email": "b@example.com", "job_title": "Software Engineer (React)"},
               {"email": "c@example.com"}]
    assert [r["email"] for r in wf_main.relevant_pending_emails(pending)] == ["a@example.com"]
