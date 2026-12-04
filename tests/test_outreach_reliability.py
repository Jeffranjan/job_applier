import json
import smtplib
from types import SimpleNamespace
from unittest.mock import Mock

import dns.exception
import dns.resolver
import pytest
import requests

from ai import llm_handler as llm
from config import Config
from mailer import email_verifier as verifier
from mailer.smtp_handler import SMTPHandler


@pytest.fixture
def gemini(monkeypatch):
    monkeypatch.setattr(Config, "GEMINI_API_KEY", "test-key")
    monkeypatch.setattr(Config, "GEMINI_MODEL", "gemini-flash-lite-latest")
    monkeypatch.setattr(Config, "GEMINI_BACKUP_MODEL", "gemini-3.1-flash-lite")
    monkeypatch.setattr(llm, "_GEMINI_STATE", llm._ProviderRateState("Gemini", 0))
    monkeypatch.setattr(llm, "_GEMINI_BACKUP_STATE", llm._ProviderRateState("Gemini", 0))
    sleep = Mock()
    monkeypatch.setattr(llm.time, "sleep", sleep)
    return sleep


def _response(status, data):
    response = requests.Response()
    response.status_code = status
    response._content = json.dumps(data).encode()
    return response


def test_gemini_retries_503_then_uses_backup(gemini, monkeypatch):
    busy = _response(503, {})
    ok = _response(200, {"candidates": [{"content": {"parts": [{"thought": True, "text": "reasoning"}, {"text": "draft"}]}}]})
    post = Mock(side_effect=[busy, busy, ok])
    monkeypatch.setattr(llm._SESSION, "post", post)
    monkeypatch.setattr(Config, "GEMINI_DRAFT_MAX_OUTPUT_TOKENS", 1000)

    assert llm._call_provider("gemini", "prompt", 600, 0.7, outreach=True) == "draft"
    endpoints = [call.args[0].rsplit("/", 1)[1] for call in post.call_args_list]
    assert endpoints == [
        "gemini-flash-lite-latest:generateContent",
        "gemini-flash-lite-latest:generateContent",
        "gemini-3.1-flash-lite:generateContent",
    ]
    assert all(call.kwargs["json"]["generationConfig"]["maxOutputTokens"] == 1000 for call in post.call_args_list)
    assert post.call_args.kwargs["json"]["generationConfig"]["thinkingConfig"] == {"thinkingLevel": "minimal"}
    gemini.assert_called_once_with(1.5)
    assert not llm._GEMINI_STATE.circuit_open


def test_daily_quota_opens_each_model_circuit_without_retry(gemini, monkeypatch):
    quota = _response(429, {"error": {"details": [{"quotaId": "GenerateRequestsPerDayPerModel"}]}})
    post = Mock(side_effect=[quota, quota])
    monkeypatch.setattr(llm._SESSION, "post", post)
    monkeypatch.setattr(Config, "AI_PROVIDER", "gemini")
    monkeypatch.setattr(Config, "AI_FALLBACK_PROVIDER", "ollama")
    monkeypatch.setattr(Config, "GROK_API_KEY", "")
    monkeypatch.setattr(llm, "_call_ollama", Mock(return_value="local draft"))

    assert llm._generate_text("first", 600, 0.7) == ("local draft", "ollama")
    assert llm._generate_text("second", 600, 0.7) == ("local draft", "ollama")
    assert post.call_count == 2
    gemini.assert_not_called()


def test_full_stack_template_uses_profile_experience_and_skills(monkeypatch):
    monkeypatch.setattr(Config, "PROFILE_NAME", "example")
    monkeypatch.setattr(Config, "YOUR_ROLE", "Full Stack Developer")
    monkeypatch.setattr(Config, "YOUR_EXPERIENCE", "2+ years")
    monkeypatch.setattr(Config, "YOUR_SKILLS", "React, TypeScript")
    body = llm._fallback_email_body()
    assert all(value in body for value in ("2+ years", "React", "TypeScript", "Full Stack Developer"))


@pytest.fixture
def resolvers(monkeypatch):
    local = Mock()
    public = Mock()
    monkeypatch.setattr(verifier, "_DOMAIN_MX_CACHE", {})
    monkeypatch.setattr(verifier.dns.resolver, "resolve", local)
    monkeypatch.setattr(verifier._PUBLIC_RESOLVER, "resolve", public)
    return local, public


def test_dns_timeout_remains_retryable_and_is_not_cached(resolvers):
    local, public = resolvers
    local.side_effect = dns.exception.Timeout
    public.side_effect = [dns.exception.Timeout(), [SimpleNamespace(exchange="mx.company.dev.")]]
    email = "a@company.dev"
    assert verifier.verify_email(email) == (False, verifier.DNS_TEMPORARY_FAILURE)
    assert verifier.verify_email(email)[0]
    assert local.call_count == public.call_count == 2


def test_null_mx_rejects_without_address_fallback(resolvers):
    local, public = resolvers
    local.return_value = [SimpleNamespace(exchange=".")]
    assert verifier.verify_email("a@company.dev") == (False, "Domain 'company.dev' has no mail exchanger")
    local.assert_called_once_with("company.dev", "MX", lifetime=4.0)
    public.assert_not_called()


def test_known_domain_keeps_one_character_addresses_and_trap_filter(resolvers):
    local, public = resolvers
    assert verifier.verify_email("a@gmail.com")[0]
    assert verifier.is_personal_email("a@gmail.com")
    assert not verifier.verify_email("abuse@gmail.com")[0]
    local.assert_not_called()
    public.assert_not_called()


def test_implicit_mx_uses_os_after_address_lookup_timeouts(resolvers, monkeypatch):
    local, public = resolvers
    local.side_effect = [dns.resolver.NoAnswer(), dns.exception.Timeout(), dns.exception.Timeout()]
    public.side_effect = dns.exception.Timeout
    lookup = Mock(return_value=[("address",)])
    monkeypatch.setattr(verifier.socket, "getaddrinfo", lookup)
    assert verifier.verify_email("a@company.dev")[0]
    lookup.assert_called_once()


def test_batch_drafts_one_at_a_time_and_stops_on_auth_error(monkeypatch):
    mailer = SMTPHandler.__new__(SMTPHandler)
    events = []
    monkeypatch.setattr(mailer, "_human_send_delay", lambda: events.append("delay"))

    def prepare(record, _index):
        events.append(("draft", record["email"]))
        return {**record, "subject": "Subject", "body": "Draft"}

    def send(to_email, **_kwargs):
        events.append(("send", to_email))
        if to_email == "second@company.dev":
            return {"email": to_email, "status": "failed", "error": "SMTP auth failed"}
        return {"email": to_email, "status": "sent"}

    monkeypatch.setattr(mailer, "send_email", send)
    records = [{"email": f"{name}@company.dev"} for name in ("first", "second", "third")]
    results = mailer.send_batch(records, lambda _item, result: events.append(("persist", result["email"])), prepare=prepare)
    assert [result["status"] for result in results] == ["sent", "failed"]
    assert events == [
        ("draft", "first@company.dev"), ("send", "first@company.dev"), ("persist", "first@company.dev"), "delay",
        ("draft", "second@company.dev"), ("send", "second@company.dev"), ("persist", "second@company.dev"),
    ]


def test_smtp_acceptance_is_recorded_even_if_quit_disconnects(monkeypatch):
    registry = Mock()
    registry.already_sent.return_value = False
    mailer = SMTPHandler.__new__(SMTPHandler)
    mailer.registry = registry
    mailer.source = "linkedin"
    mailer._sent_count = 0
    mailer._sent_this_run = set()
    mailer.email = "sender@company.dev"
    server = Mock()
    server.quit.side_effect = smtplib.SMTPServerDisconnected
    monkeypatch.setattr(mailer, "_connect", lambda: server)
    monkeypatch.setattr(mailer, "_build_message", Mock())
    result = mailer.send_email("recruiter@company.dev", "Subject", "Draft")
    assert result["status"] == "sent"
    registry.record.assert_called_once_with("recruiter@company.dev", subject="Subject", source="linkedin")
    server.close.assert_called_once()
