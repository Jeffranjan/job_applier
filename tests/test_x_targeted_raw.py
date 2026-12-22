"""
tests/test_x_targeted_raw.py
Tests for dedicated X search flags (--companies, --ceo, --cto, --product, --location, --raw/--no-ai),
hashtag/keyword query generation, and deterministic raw filtering + sorting without AI.
"""

from __future__ import annotations

import pytest

from engine import cli
from engine.radar import collect
from engine.radar import domains as dm
from engine.radar.raw_filter import raw_analyse_post, sort_raw_posts


def test_target_searches_build_dedicated_queries_with_hashtags_and_location():
    searches = dm.target_searches(
        ["companies", "ceo", "cto", "product"],
        keywords=["devops", "kubernetes"],
        hashtags=["techjobs"],
        location="Bengaluru",
    )
    latest = [s for s in searches if s.tab == "latest"]
    people = [s for s in searches if s.tab == "people"]
    assert len(latest) == 8  # 2 per target: topic query + location query
    assert len(people) == 6  # 2 for companies, 2 for ceo, 2 for cto, 0 for product
    assert any("#hiring" in s.query and "#techjobs" in s.query for s in latest if s.domain == "companies")
    assert any("(Bengaluru OR Bangalore)" in s.query for s in latest if s.domain == "ceo")
    assert any("CTO" in s.query and "(Bengaluru OR Bangalore)" in s.query for s in latest if s.domain == "cto")
    assert any("#buildinpublic" in s.query for s in latest if s.domain == "product")
    assert all(len(s.query) <= dm.MAX_QUERY_CHARS for s in searches)


def test_cli_parses_x_target_flags_and_requires_x_radar():
    args = cli.parse_args(["--x-radar", "--ceo", "--cto", "--companies", "--product", "--location", "Remote", "--raw"])
    assert args.x_radar and args.ceo and args.cto and args.companies and args.product
    assert args.location == "Remote" and args.raw
    assert collect.target_flags(args) == ["companies", "ceo", "cto", "product"]
    assert collect.location_arg(args) == "Remote"

    for bad in (["--ceo"], ["--cto"], ["--companies"], ["--product"], ["--location", "India"], ["--raw"]):
        with pytest.raises(SystemExit) as e:
            cli._route(cli.parse_args(bad))
        assert e.value.code == 2


def test_raw_analyse_and_sort_without_ai():
    p_best = {
        "post_id": "1",
        "author": {"handle": "founder_jane", "name": "Jane Doe"},
        "text": "CTO & Co-founder hiring DevOps Engineer in Bengaluru! Exp: 1-3 years. "
                "Email hr@example.com or call +91 9876543210.",
        "links": [{"url": "https://boards.greenhouse.io/acme/jobs/1"}],
        "created_at": "2099-01-01T00:00:00Z",
    }
    p_mid = {
        "post_id": "2",
        "author": {"handle": "indie_bob", "name": "Bob"},
        "text": "Just launched our new SaaS product on Product Hunt! #buildinpublic",
        "links": [{"url": "https://acme.example.com"}],
        "created_at": "2020-01-01T00:00:00Z",
    }
    p_low = {
        "post_id": "3",
        "author": {"handle": "random", "name": "Random"},
        "text": "Good morning everyone, coffee time!",
        "links": [],
    }
    res_best = raw_analyse_post(p_best, keywords=["devops"], location="Bengaluru", targets=["cto"])
    assert res_best["analysis"]["status"] == "raw_filtered"
    assert res_best["analysis"]["hiring_class"] == "confirmed_opening"
    assert res_best["bucket"] == "act_now"
    assert res_best["analysis"]["job"]["location"] == "Bengaluru"

    sorted_posts = sort_raw_posts([p_low, p_mid, p_best], keywords=["devops"], location="Bengaluru", targets=["cto"])
    assert [p["post_id"] for p in sorted_posts] == ["1", "2", "3"]
