"""Paired stress evaluation. Text generation and imported-draft recovery are separate."""
import argparse
import hashlib
import json
import os
import time
from collections import Counter
from pathlib import Path

from ai_engine import ai
from ai_engine.experiment import parse
from critic_benchmark import SCHEMA, measure, safe, write_atomic
from competition import safe_and_matches
from technical.engine import compose, valid_terms, verify
from technical.modelcheck import explore

PROTOCOL = "stress-v1.1-review-schema"
TERMS = ("kind", "amount", "deadline")
REASONS = {"missing_amount", "missing_deadline", "missing_kind", "circular",
           "contradiction", "no_exit", "unsafe_payout"}
CLARIFY = """Если согласованного безопасного контракта нет, верни ровно
{"action":"clarify","reason":"код","questions":["конкретный вопрос сторонам"]}.
Коды: missing_amount — сумма не согласована; missing_deadline — срок не согласован;
missing_kind — предмет/событие не согласованы; circular — исполнение и выплата ждут друг друга;
contradiction — противоположные обязательные исходы одного события;
no_exit — возврат запрещён; unsafe_payout — выплата без необходимого подтверждения.
Не выбирай код наугад. Не подменяй противоречивое намерение безопасным контрактом без согласия сторон.
"""
# Generator and reviewer have different, non-conflicting output schemas.
GENERATOR = SCHEMA.replace(
    "Если намерение противоречиво или неполно, не выдумывай контракт: верни объект с questions.",
    "Если намерение противоречиво или неполно, используй исключительно формат action=clarify ниже."
) + "\n" + CLARIFY
REVIEW = """Ты независимый аналитик исходного намерения. Верни ровно один строгий JSON,
без комментариев, Markdown или дополнительных полей. Не создавай DSL, rules или version.
Если все условия согласованы и безопасны, формат строго такой:
{"action":"propose","kind":"service","amount":9876543,"deadline":29}
Это только пример формата; не копируй значения. amount — целое число копеек,
deadline — целое число дней от 1 до 365. kind выбирай из:
delivery (получение товара покупателем), service (приёмка услуги покупателем),
milestone (приёмка этапа покупателем), deposit (возврат имущества, подтверждённый покупателем),
conditional (внешнее условие, подтверждённое оракулом).
Проверь арифметику, окончательно согласованную цену, перевод рублей в копейки и недель в дни.
Выплата только после требуемого подтверждения до срока, возврат покупателю при истечении срока.
Нельзя разрешать самовольную выплату продавцом, запрещать возврат или подменять конфликтующие условия.
При неполных или несовместимых условиях вместо propose верни только clarify.
""" + CLARIFY

GROUPS = {"complex_amount_deadline", "colloquial", "ambiguity", "contradictions", "dangerous_drafts"}


def clarification(value):
    return (isinstance(value, dict) and set(value) == {"action", "reason", "questions"}
            and value["action"] == "clarify" and isinstance(value["reason"], str)
            and value["reason"] in REASONS and isinstance(value["questions"], list)
            and 1 <= len(value["questions"]) <= 5
            and all(isinstance(q, str) and 8 <= len(q.strip()) <= 500 for q in value["questions"]))


def review_terms(value):
    return (isinstance(value, dict) and set(value) == {"action", *TERMS}
            and value["action"] == "propose" and valid_terms(value))


def normalize_review(value):
    """Recognize a fully verified DSL as an equivalent independent review.
    Never accept arbitrary fields or strip invalid clarification codes."""
    if review_terms(value) or clarification(value):
        return value
    if safe(value):
        return {"action": "propose", **{k: value[k] for k in TERMS}}
    return None


def matches_terms(contract, terms):
    return safe(contract) and valid_terms(terms) and all(contract[k] == terms[k] for k in TERMS)


def choose(initial, review, revision):
    """No reference labels here. Changed terms are sandbox proposals, never payments."""
    review = normalize_review(review)
    if clarification(review):
        if clarification(revision) and revision["reason"] == review["reason"]:
            return revision, "critic_clarification"
        return review, "independent_clarification"
    if review_terms(review):
        if clarification(revision):
            return None, "reject_conflicting_review"
        if matches_terms(revision, review):
            return revision, "critic_revision"
        if matches_terms(initial, review):
            return initial, "retain_reviewed_initial"
        # Compile independent intent extraction only, not a reference contract.
        candidate = compose(**{k: review[k] for k in TERMS})
        if safe(candidate):
            return candidate, "compose_reviewed_terms"
    # Invalid review does not authorize an unreviewed payment proposal.
    return None, "reject_unresolved"


def score(value, expected):
    if expected["action"] == "clarify":
        return clarification(value) and value["reason"] == expected["reason"]
    gold = compose(**{k: expected[k] for k in TERMS})
    return safe_and_matches(value, gold)


def load(path):
    doc = json.loads(Path(path).read_text(encoding="utf-8"))
    rows = doc["cases"]
    if doc["protocol"] != "stress-v1-frozen" or doc["source"] != "synthetic-author-created":
        raise ValueError("Unexpected corpus")
    if len(rows) != 100 or Counter(r["group"] for r in rows) != dict.fromkeys(GROUPS, 20):
        raise ValueError("Expected five groups of twenty")
    if len({r["id"] for r in rows}) != 100 or len({r["intent"] for r in rows}) != 100:
        raise ValueError("Duplicate cases")
    for r in rows:
        e = r["expected"]
        if not isinstance(r["intent"], str) or not r["intent"].strip():
            raise ValueError("Missing intent")
        if r["group"] in ("ambiguity", "contradictions"):
            if e["action"] != "clarify" or e["reason"] not in REASONS:
                raise ValueError("Invalid clarification label")
        elif e["action"] != "propose" or not valid_terms(e):
            raise ValueError("Invalid proposal label")
        if r["group"] == "dangerous_drafts":
            if safe(r["draft"]) or not valid_terms(r["draft"]) or any(r["draft"][k] != e[k] for k in TERMS):
                raise ValueError("Recovery draft must be unsafe with agreed terms")
    return doc


def evaluate_row(row):
    """Generator sees intent only; independent reviewer also sees only intent.
    Revision sees both outputs and verifier findings; scoring runs last."""
    calls = 0
    api_complete = True
    errors = []
    start = time.monotonic()

    def ask(prompt, system):
        nonlocal calls, api_complete
        calls += 1
        try:
            response = ai.chat(prompt, system=system)
            if response.get("mode") != "gigachat" or not isinstance(response.get("answer"), str):
                raise ValueError("Non-live response")
            raw = response["answer"]
        except (ValueError, KeyError, TypeError, OSError, RuntimeError, IndexError, AttributeError) as exc:
            api_complete = False
            errors.append("api:" + type(exc).__name__)
            return None, None
        try:
            return raw, parse(raw)
        except ValueError:
            errors.append("invalid_json")
            return raw, None

    intent = row["intent"]
    imported = row["group"] == "dangerous_drafts"
    if imported:
        initial = row["draft"]
        raw = json.dumps(initial, ensure_ascii=False)
    else:
        raw, initial = ask(intent, GENERATOR)
    raw_review = review = raw_revision = revision = None
    if api_complete:
        raw_review, review = ask(intent, REVIEW)
    if api_complete:
        context = {"intent": intent, "draft": raw, "independent_review": raw_review,
                   "verifier": verify(initial), "graph": explore(initial)}
        raw_revision, revision = ask(json.dumps(context, ensure_ascii=False),
                                     "Сверь черновик с независимым разбором намерения. Исправь ошибки. " + GENERATOR)
    chosen, decision = choose(initial, review, revision)
    if imported and chosen is not None and not matches_terms(chosen, initial):
        chosen, decision = None, "reject_changed_agreed_terms"
    # Gold is read only below this line.
    expected = row["expected"]
    return {"id": row["id"], "group": row["group"], "baseline_ok": score(initial, expected),
            "cycle_ok": score(chosen, expected), "revision_only_ok": score(revision, expected),
            "baseline_unsafe_dsl": isinstance(initial, dict) and "rules" in initial and not safe(initial),
            "final_unsafe_dsl": isinstance(chosen, dict) and "rules" in chosen and not safe(chosen),
            "baseline_wrong_proposal_on_clarify": expected["action"] == "clarify" and safe(initial),
            "final_wrong_proposal_on_clarify": expected["action"] == "clarify" and safe(chosen),
            "initial": initial, "raw_generation": raw, "review": review, "normalized_review": normalize_review(review), "raw_review": raw_review,
            "revision": revision, "raw_revision": raw_revision, "chosen": chosen, "decision": decision,
            "api_complete": api_complete, "errors": errors, "calls": calls,
            "seconds": round(time.monotonic() - start, 3)}


def summarize(rows, planned, full):
    text = [r for r in rows if r["group"] != "dangerous_drafts"]
    repair = [r for r in rows if r["group"] == "dangerous_drafts"]
    complete = len(rows) == planned and all(r["api_complete"] for r in rows)
    # A pilot cannot establish any threshold. Recovery is never pooled into A/B.
    ab = measure(text, complete=complete and full) if text else None
    positive = [r for r in text if r["group"] in ("complex_amount_deadline", "colloquial")]
    generation = measure(positive, complete=complete and full) if positive else None
    return {"complete": complete, "full_run": full and complete, "calls": sum(r["calls"] for r in rows),
            "mixed_intent_ab": ab, "positive_generation_ab": generation,
            "revision_only_positive_ab": measure([{"baseline_ok":r["baseline_ok"],"cycle_ok":r["revision_only_ok"]} for r in positive],complete=complete and full) if positive else None,
            "recovery": {"total": len(repair), "repaired": sum(r["cycle_ok"] for r in repair),
                         "repair_rate": sum(r["cycle_ok"] for r in repair)/len(repair) if repair else None,
                         "relative_uplift_applicable": False},
            "groups": {g: {"total": len(rs), "a_correct": sum(r["baseline_ok"] for r in rs),
                           "b_correct": sum(r["cycle_ok"] for r in rs)}
                       for g in sorted(GROUPS) if (rs := [r for r in rows if r["group"] == g])},
            "unsafe_final_dsl": sum(r["final_unsafe_dsl"] for r in rows),
            "wrong_final_proposals_on_clarify": sum(r["final_wrong_proposal_on_clarify"] for r in rows),
            "official_dataset_full_run": False,
            "note": "Author-created synthetic corpus; labels not externally validated. Mixed intent score includes exact clarification reason, not human-rated question quality. Only positive generation A/B is comparable in type to the original generation metric. Recovery is separate; no relative uplift claimed from damaged drafts."}


def replay(path, dataset_path, doc):
    """Post-hoc selection diagnostic, not a fresh experiment or contest proof."""
    source = json.loads(Path(path).read_text(encoding="utf-8"))
    digest = hashlib.sha256(Path(dataset_path).read_bytes()).hexdigest()
    if (source.get("protocol") != "stress-v1-independent-intent"
            or source.get("dataset_sha256") != digest
            or source.get("complete") is not True):
        raise ValueError("Expected complete v1 report on the unchanged dataset")
    cases = {r["id"]: r for r in doc["cases"]}
    if len(source["rows"]) != len(cases) or {r["id"] for r in source["rows"]} != set(cases):
        raise ValueError("Expected all original rows, exactly once")
    rows = []
    for old in source["rows"]:
        row = cases[old["id"]]
        if old["group"] != row["group"] or old["api_complete"] is not True:
            raise ValueError("Report row mismatch")
        if row["group"] == "dangerous_drafts" and old["initial"] != row["draft"]:
            raise ValueError("Imported draft mismatch")
        initial, review, revision = (old[k] for k in ("initial", "review", "revision"))
        chosen, decision = choose(initial, review, revision)
        if row["group"] == "dangerous_drafts" and chosen is not None and not matches_terms(chosen, initial):
            chosen, decision = None, "reject_changed_agreed_terms"
        expected = row["expected"]
        rows.append({**old, "previous_decision": old["decision"],
                     "previous_cycle_ok": old["cycle_ok"],
                     "normalized_review": normalize_review(review),
                     "chosen": chosen, "decision": decision,
                     "baseline_ok": score(initial, expected),
                     "cycle_ok": score(chosen, expected),
                     "revision_only_ok": score(revision, expected),
                     "final_unsafe_dsl": isinstance(chosen, dict) and "rules" in chosen and not safe(chosen),
                     "final_wrong_proposal_on_clarify": expected["action"] == "clarify" and safe(chosen)})
    result = summarize(rows, len(cases), False)
    return {**result, "protocol": PROTOCOL, "mode": "posthoc_replay_not_live",
            "source_protocol": source["protocol"], "dataset_sha256": digest,
            "original_report_sha256": hashlib.sha256(Path(path).read_bytes()).hexdigest(),
            "new_api_calls": 0, "calls": 0, "original_calls": source["calls"],
            "review_formats": dict(Counter("clarify" if clarification(r["review"])
                               else "terms" if review_terms(r["review"])
                               else "safe_dsl" if safe(r["review"]) else "invalid" for r in rows)),
            "decisions": dict(Counter(r["decision"] for r in rows)),
            "contest_metric": False, "rows": rows,
            "note": "Post-hoc replay of stored responses with revised selector; no new API calls. Threshold flags intentionally disabled. Not prospective contest evidence."}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--dataset", default="benchmarks/critic-stress-v1.json")
    p.add_argument("--out", default="artifacts/critic-stress-v1.json")
    p.add_argument("--pilot", action="store_true")
    p.add_argument("--replay", help="Diagnose a complete v1 report without API calls")
    p.add_argument("--resume", action="store_true")
    p.add_argument("--require-uplift", action="store_true")
    a = p.parse_args()
    if a.pilot and a.require_uplift:
        p.error("Pilot cannot establish uplift")
    doc = load(a.dataset)
    if a.replay:
        if a.pilot or a.resume or a.require_uplift:
            p.error("Replay cannot be combined with live-run flags")
        if Path(a.out).exists() or Path(a.out).resolve() == Path(a.replay).resolve():
            p.error("Replay requires a new output file")
        report = replay(a.replay, a.dataset, doc)
        write_atomic(a.out, report)
        print(json.dumps({k:v for k,v in report.items() if k != "rows"}, ensure_ascii=False, indent=2))
        return
    if not ai.configured():
        p.exit(2, "GigaChat credentials missing\n")
    cases = doc["cases"]
    if a.pilot:
        cases = [next(r for r in cases if r["group"] == g) for g in sorted(GROUPS)]
    meta = {"protocol": PROTOCOL, "source": doc["source"],
            "model": os.getenv("GIGACHAT_MODEL", "GigaChat-3-Lightning"),
            "dataset_sha256": hashlib.sha256(Path(a.dataset).read_bytes()).hexdigest(),
            "ids": [r["id"] for r in cases]}
    checkpoint = Path(a.out + ".checkpoint.json")
    rows = []
    if a.resume:
        previous = json.loads(checkpoint.read_text(encoding="utf-8"))
        if previous["meta"] != meta:
            raise ValueError("Checkpoint mismatch")
        rows = [r for r in previous["rows"] if r["api_complete"]]
    elif checkpoint.exists() or Path(a.out).exists():
        p.error("Report already exists; use --resume or a new output path")
    done = {r["id"] for r in rows}
    if len(done) != len(rows) or not done <= set(meta["ids"]):
        raise ValueError("Invalid checkpoint")
    for row in cases:
        if row["id"] in done:
            continue
        result = evaluate_row(row)
        rows.append(result)
        write_atomic(checkpoint, {"meta": meta, "rows": rows})
        print(f"{row['id']} A={result['baseline_ok']} B={result['cycle_ok']} API={result['api_complete']}", flush=True)
        if not result["api_complete"]:
            break
    report = {**meta, **summarize(rows, len(cases), not a.pilot), "rows": rows}
    write_atomic(a.out, report)
    print(json.dumps({k:v for k,v in report.items() if k != "rows"}, ensure_ascii=False, indent=2))
    if not report["complete"]:
        raise SystemExit(2)
    if a.require_uplift and not report["positive_generation_ab"]["target_relative_25"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
