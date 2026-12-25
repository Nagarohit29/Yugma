import io
import secrets
from unittest.mock import MagicMock

import pytest

from scripts import quality


@pytest.mark.parametrize("pr", ["1", ""])
def test_read_exact_revision(pr, monkeypatch):
    monkeypatch.setenv("HEAD_SHA", "head")
    monkeypatch.setenv("PR_NUMBER", pr)
    monkeypatch.setenv("GITHUB_REPOSITORY", "example/project")
    monkeypatch.setenv("GH_TOKEN", secrets.token_hex())
    completed = {"app": {"slug": "sonarqubecloud"}, "status": "completed", "conclusion": "success"}
    record = {"name": "main", "key": pr, "commit": {"sha": "head"}}

    def read(url, headers=None):
        if "api.github.com" in url:
            assert headers["Authorization"].startswith("Bearer ")
            return {"check_runs": [completed]}
        assert headers is None
        if "measures/component" in url:
            names = url.split("metricKeys=")[1].split("%2C")
            return {"component": {"measures": [{"metric": k, "value": "1.0"} for k in names]}}
        return {"pullRequests": [record], "branches": [record]}

    monkeypatch.setattr(quality, "get", read)
    quality.main()
    record["commit"]["sha"] = "previous"
    with pytest.raises(SystemExit, match="stale"):
        quality.main()


def test_json_transport(monkeypatch):
    monkeypatch.setattr(quality, "urlopen", MagicMock(return_value=io.BytesIO(b'{"ok":true}')))
    assert quality.get("https://example.org") == {"ok": True}
