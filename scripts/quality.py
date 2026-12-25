"""Read the existing automatic SonarQube Cloud analysis for the current revision."""

import json
import os
import time
from decimal import Decimal
from urllib.parse import urlencode
from urllib.request import Request, urlopen

PROJECT = "Nagarohit29_Yugma"
LIMIT = Decimal("1.3")


def get(url, headers=None):
    with urlopen(Request(url, headers=headers or {}), timeout=25) as response:
        return json.load(response)


def check(measures, pr):
    names = [
        "reliability_rating",
        "maintainability_rating" if pr else "sqale_rating",
        "security_rating",
        "duplicated_lines_density",
    ]
    keys = [("new_" if pr else "") + k for k in names]
    raw = {m["metric"]: m.get("value", m.get("period", {}).get("value")) for m in measures}
    for m in measures:
        if m.get("periods"):
            raw[m["metric"]] = m["periods"][0]["value"]
    missing = [key for key in keys if raw.get(key) is None]
    if missing:
        raise ValueError(f"Missing SonarQube measures: {missing}")
    grades = [Decimal(raw[k]) for k in keys[:3]]
    density = Decimal(raw[keys[3]])
    print(dict(zip(names, [*grades, density], strict=True)))
    if any(g != 1 for g in grades) or not 0 <= density < LIMIT:
        raise ValueError(
            "Require reliability, maintainability and security A, duplication strictly below 1.3%."
        )


def main():
    sha = os.environ["HEAD_SHA"]
    pr = os.getenv("PR_NUMBER", "")
    repo = os.environ["GITHUB_REPOSITORY"]
    headers = {
        "Authorization": "Bearer " + os.environ["GH_TOKEN"],
        "Accept": "application/vnd.github+json",
    }
    api = "https://sonarcloud.io/api/"
    for _ in range(55):
        runs = get(f"https://api.github.com/repos/{repo}/commits/{sha}/check-runs", headers)[
            "check_runs"
        ]
        scans = [r for r in runs if r["app"]["slug"] == "sonarqubecloud" and r["status"] == "completed"]
        if scans:
            break
        time.sleep(10)
    else:
        raise SystemExit("Automatic analysis unavailable for this commit")
    params = {"component": PROJECT}
    if pr:
        params["pullRequest"] = pr
        refs = get(api + "project_pull_requests/list?project=" + PROJECT)["pullRequests"]
        record = next((r for r in refs if r["key"] == pr), {})
    else:
        refs = get(api + "project_branches/list?project=" + PROJECT)["branches"]
        record = next((r for r in refs if r["name"] == "main"), {})
    revision = record.get("commit", {}).get("sha") or record.get("analysisRevision")
    if revision and revision != sha:
        raise SystemExit("Sonar analysis is stale")
    params["metricKeys"] = (
        "new_reliability_rating,new_maintainability_rating,new_security_rating,new_duplicated_lines_density"
        if pr
        else "reliability_rating,sqale_rating,security_rating,duplicated_lines_density"
    )
    metrics = get(api + "measures/component?" + urlencode(params))["component"]["measures"]
    check(metrics, bool(pr))
    if scans[0]["conclusion"] != "success":
        raise SystemExit("The project's SonarQube Cloud gate did not pass")


if __name__ == "__main__":
    main()
