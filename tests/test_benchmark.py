from app.agents.bank import HOLDOUT, difficulty
from app.agents.understanding import local_plan
from tests.benchmark import QUESTIONS, context_scores


def test_frozen_benchmark():
    assert {local_plan(q) for q in QUESTIONS} == HOLDOUT
    assert {difficulty(p) for p in HOLDOUT} == {1, 2, 3, 4}
    scores = context_scores(["orders.order_id"], local_plan("orders"), "clean")
    assert scores == {"id_precision": 1, "id_recall": 1}
