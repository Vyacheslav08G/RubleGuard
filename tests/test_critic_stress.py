import json
from pathlib import Path

import critic_stress as cs
from ai_engine import ai
from technical.engine import compose


def test_frozen_corpus_and_defects():
    doc = cs.load(Path(__file__).resolve().parents[1] / "benchmarks/critic-stress-v1.json")
    assert len(doc["cases"]) == 100
    assert sum(r["group"] == "dangerous_drafts" for r in doc["cases"]) == 20


def test_independent_review_can_correct_semantic_error_without_gold(monkeypatch):
    draft = compose("delivery", 500, 7)
    correct = compose("delivery", 650, 7)
    decision = {"action":"propose","kind":"delivery","amount":650,"deadline":7}
    answers = iter([draft, decision, correct])
    requests = []
    def chat(prompt, **kwargs):
        requests.append(prompt)
        return {"mode":"gigachat","answer":json.dumps(next(answers))}
    monkeypatch.setattr(ai, "chat", chat)
    row = {"id":"hidden-id","group":"colloquial","intent":"public intent",
           "expected":{"action":"propose","kind":"delivery","amount":650,"deadline":7}}
    r = cs.evaluate_row(row)
    assert not r["baseline_ok"] and r["cycle_ok"]
    assert requests[:2] == ["public intent", "public intent"]
    assert all("hidden-id" not in p for p in requests)
    assert "650" not in requests[0] and "650" not in requests[1]


def test_clarification_and_invalid_review_fail_closed():
    draft = compose("delivery", 500, 7)
    review = {"action":"clarify","reason":"missing_amount","questions":["Какую сумму согласовали стороны?"]}
    assert cs.choose(draft, review, draft)[0] == review
    assert cs.choose(draft, None, draft)[0] is None
    assert not cs.clarification({"action":"clarify","reason":"missing_amount","questions":[]})


def test_recovery_never_counts_towards_generation_uplift():
    def row(group,a,b):
        return {"group":group,"baseline_ok":a,"cycle_ok":b,"revision_only_ok":b,
                "api_complete":True,"calls":2,"final_unsafe_dsl":False,"final_wrong_proposal_on_clarify":False}
    rows = [row("colloquial",True,True),row("dangerous_drafts",False,True)]
    r = cs.summarize(rows,2,True)
    assert r["positive_generation_ab"]["relative_pct"] == 0
    assert r["recovery"]["repair_rate"] == 1
    assert not r["recovery"]["relative_uplift_applicable"]
    assert not cs.summarize(rows,2,False)["positive_generation_ab"]["target_relative_25"]


def test_verified_dsl_review_is_supported_without_weakening_verifier():
    correct = compose("delivery", 500, 7)
    assert cs.normalize_review(correct) == {"action":"propose","kind":"delivery","amount":500,"deadline":7}
    assert cs.choose(correct, correct, correct) == (correct, "critic_revision")
    assert cs.normalize_review(compose("delivery", 500, 7, "deadlock")) is None
    assert cs.normalize_review(dict(correct, confirmations={})) is None
    assert cs.choose(correct, correct, {"action":"clarify","reason":"missing_amount","questions":["Какова согласованная сумма?"]})[0] is None


def test_reviewer_does_not_inherit_generator_dsl_output_schema():
    assert 'Ровно шесть ключей верхнего уровня' not in cs.REVIEW
    assert 'Не создавай DSL' in cs.REVIEW
    assert 'верни объект с questions.' not in cs.GENERATOR


def test_replay_thresholds_disabled(tmp_path):
    import hashlib
    path = tmp_path / "dataset.json"
    path.write_text("test", encoding="utf-8")
    good = compose("delivery", 500, 7)
    expected = {"action":"propose","kind":"delivery","amount":500,"deadline":7}
    doc = {"cases":[{"id":"one","group":"colloquial","expected":expected}]}
    row = {"id":"one","group":"colloquial","initial":None,"review":good,"revision":good,
           "api_complete":True,"calls":3,"decision":"reject_unresolved","cycle_ok":False}
    report = tmp_path / "old.json"
    report.write_text(json.dumps({"protocol":"stress-v1-independent-intent","complete":True,
        "dataset_sha256":hashlib.sha256(path.read_bytes()).hexdigest(),"calls":3,"rows":[row]}))
    result = cs.replay(report, path, doc)
    assert result["rows"][0]["cycle_ok"]
    assert result["new_api_calls"] == 0
    assert not result["contest_metric"]
    assert not result["positive_generation_ab"]["target_relative_25"]
