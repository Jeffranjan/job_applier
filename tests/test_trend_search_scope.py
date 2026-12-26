from engine.core.config import Config
from engine.trends import main as trends


def test_scoped_trends_filter_before_limits_and_recheck_saved_snapshots(monkeypatch):
    monkeypatch.setattr(Config, "PROFILE_NAME", "default")
    monkeypatch.setattr(Config, "_ENV", {
        "TRENDS_SEARCH_TERMS": "React.js,Node.js,PostgreSQL",
        "TRENDS_X_TERMS": "2",
        "TRENDS_X_HASHTAGS": "2",
        "TRENDS_LINKEDIN_QUERIES": "2",
    })
    snapshot = {
        "trends": [
            {"term": term, "kind": "skill", "momentum": "rising", "category": "skills",
             "hashtag": trends.analyse.hashtag(term)}
            for term in ("Kubernetes", "React Native", "react", "node.js", "postgres")
        ],
        "x_keywords": ["Kubernetes"],
        "linkedin_queries": ["#hiring #kubernetes"],
    }
    monkeypatch.setattr(trends, "latest", lambda cfg: snapshot)
    assert trends.for_x() == (["react", "node.js"], ["#react", "#nodejs"])
    assert trends.for_linkedin() == ["#hiring #react", "#hiring #nodejs"]
    snapshot.pop("trends")
    assert trends.for_x() == ([], [])
    assert trends.for_linkedin() == []
