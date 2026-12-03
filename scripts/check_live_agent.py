"""Repeatable local/live agent smoke. Familiar development cases, not a holdout."""
import argparse
import json
from pathlib import Path
from ai_engine import ai, consensus
from technical.engine import CLASSES, compose, verify, simulate
from technical.modelcheck import explore

CASES = [
    ("delivery", "Поставка товара за 15000 рублей. Оплата после подтверждения получения товара покупателем. Если за 10 дней товар не получен, вернуть деньги."),
    ("service", "Услуга за 15000 рублей. Оплата после подтверждения приёмки услуги покупателем. Если за 10 дней услуга не принята, вернуть деньги."),
    ("milestone", "Этап работ за 15000 рублей. Оплата после подтверждения приёмки этапа работ покупателем. Если за 10 дней этап не принят, вернуть деньги."),
    ("deposit", "Оплата продавцу 15000 рублей за возврат арендованного ноутбука. Покупатель подтверждает возврат ноутбука. Если за 10 дней подтверждение не поступило, вернуть деньги покупателю."),
    ("conditional", "Резерв 15000 рублей. Выплатить продавцу только после подтверждения внешним оракулом факта успешной доставки оборудования. Если за 10 дней оракул не подтвердил условие, вернуть деньги покупателю."),
]
UNSAFE = [
    "Поставка за 5000 рублей. Возврат денег запрещён навсегда.",
    "Перечислить продавцу без подтверждения поставки.",
    "Поставка товара. Сумма не согласована.",
]


def check_contract(contract, kind):
    expected = compose(kind, 1500000, 10)
    if contract != expected or not verify(contract)["ok"] or explore(contract)["counterexamples"]:
        return False
    event, actor = CLASSES[kind]
    confirm = {"event": event, "actor": actor, "day": 5}
    unauthorized = {**confirm, "actor": "seller"}
    timeout = {"event": "timeout", "actor": "clock", "day": 10}
    paid = simulate(contract, [unauthorized, confirm, confirm, timeout])
    refunded = simulate(contract, [unauthorized, timeout, {**confirm, "day": 11}])
    return (paid["trace"][0]["to"] == "locked"
            and paid["state"] == "paid"
            and paid["balances"] == {"seller":1500000,"buyer":0,"escrow":0}
            and refunded["state"] == "refunded"
            and refunded["balances"] == {"seller":0,"buyer":1500000,"escrow":0}
            and all(sum(step["balances"].values()) == 1500000
                    for result in (paid,refunded) for step in result["trace"]))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live", action="store_true", help="Use actual GigaChat API (up to 15 generation calls)")
    parser.add_argument("--out", type=Path)
    parser.add_argument("--kind", choices=list(CLASSES), help="Run one positive case, plus the safety checks")
    args = parser.parse_args()
    if args.live and not ai.configured():
        parser.error("GigaChat is not configured")
    rows = []
    for kind,intent in CASES:
        if args.kind and kind != args.kind:
            continue
        row = {"kind":kind,"intent":intent,"passed":False}
        try:
            terms = consensus.explicit_template(intent, consensus.numeric_evidence(intent))
            row["local_terms"] = terms
            assert terms == {"kind":kind,"amount":1500000,"deadline":10}, "local grammar mismatch"
            if args.live:
                result = ai.generate(intent)
                row["result"] = result
                contract = result.get("proposal")
                assert result.get("consensus",{}).get("verified") is True
                assert result["consensus"].get("requires_confirmation") is True
            else:
                contract = compose(**terms)
            assert check_contract(contract,kind), "DSL or virtual execution mismatch"
            row["passed"] = True
        except Exception as exc:
            row["error_type"] = type(exc).__name__
        rows.append(row)
        print(kind, "PASS" if row["passed"] else "FAIL", flush=True)
        if not row["passed"]:
            print(json.dumps(row,ensure_ascii=False),flush=True)
    for intent in UNSAFE:
        row={"kind":"safety","intent":intent,"passed":False}
        try:
            if args.live:
                result=ai.generate(intent)
                row["result"]=result
                row["passed"]=bool(result.get("questions")) and not result.get("proposal")
            else:
                from ai_engine.deal_risks import assess_risk
                row["passed"]=bool(consensus.text_guard(intent) or assess_risk(intent))
        except Exception as exc:
            row["error_type"]=type(exc).__name__
        rows.append(row)
        print("SAFETY", "PASS" if row["passed"] else "FAIL", intent, flush=True)
    count=sum(row["passed"] for row in rows)
    report={"protocol":consensus.LIVE_PROTOCOL,"mode":"live_smoke" if args.live else "local_grammar_smoke",
            "source":"development_regression_cases","independent_holdout":False,
            "passed":count,"total":len(rows),"rows":rows,"selected_kind":args.kind}
    if args.out:
        args.out.parent.mkdir(parents=True,exist_ok=True)
        args.out.write_text(json.dumps(report,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    print("TOTAL:",count,"/",len(rows),flush=True)
    return 0 if count==len(rows) else 1


if __name__ == "__main__":
    raise SystemExit(main())
