import pytest

from scripts.quality import check


@pytest.mark.parametrize(("density", "ok"), [("1.2", True), ("1.3", False), ("1.31", False)])
def test_density_strict(density, ok):
    metrics = [
        {"metric": "new_" + name, "periods": [{"value": "1.0"}]}
        for name in ("reliability_rating", "security_rating", "maintainability_rating")
    ]
    metrics.append({"metric": "new_duplicated_lines_density", "periods": [{"value": density}]})
    if ok:
        check(metrics, True)
    else:
        with pytest.raises(ValueError):
            check(metrics, True)


def test_quality_fails_closed():
    with pytest.raises(ValueError):
        check([], False)
    values = {
        "sqale_rating": "2.0",
        "reliability_rating": "1",
        "security_rating": "1",
        "duplicated_lines_density": "0",
    }
    metrics = [{"metric": k, "value": v} for k, v in values.items()]
    with pytest.raises(ValueError):
        check(metrics, False)
