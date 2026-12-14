"""Paired evaluation: local recovery challenge vs genuinely live GigaChat A/B.
Never exposes the reference contract or expected label to the generator/critic.
"""
import argparse
import hashlib
import json
import math
import os
import time
from pathlib import Path

from ai_engine import ai
from ai_engine import orchestration
from technical.engine import compose, verify, valid_terms
from technical.modelcheck import explore
from ai_engine.experiment import parse

TERMS = ('kind', 'amount', 'deadline')
# Public DSL specification, not a reference answer or case-specific example.
SCHEMA = """DSL v1: сформируй контракт только из намерения пользователя.
Верни ровно один валидный JSON-объект. Без Markdown, пояснений, комментариев // или /* */,
без лишних ключей. Все ключи и строковые значения в двойных кавычках.
Ровно шесть ключей верхнего уровня: version, initial, kind, amount, deadline, rules.
version = целое число 1; initial = строка "locked".
kind: delivery (поставка), service (услуга), milestone (этап работ),
deposit (оплата за возврат имущества), conditional (внешнее условие).
amount: целое число копеек (рубли умножить на 100); deadline: целое число дней от 1 до 365.
rules: массив из ровно двух объектов. Каждый имеет ровно шесть строковых полей:
source, event, actor, window, target, recipient.
Правило выплаты: source="locked", window="before", target="paid", recipient="seller".
Пара event/actor для каждого kind:
delivery: delivery_confirmed / buyer
service: service_accepted / buyer
milestone: milestone_accepted / buyer
deposit: asset_returned / buyer
conditional: condition_confirmed / oracle.
Правило возврата одинаково для всех типов:
{"source":"locked","event":"timeout","actor":"clock","window":"after","target":"refunded","recipient":"buyer"}
window всегда строка "before" или "after", не число. actor никогда не null.
Не добавляй confirmations, terminal_states, created, shipped или новые события.
Не допускай переходов из paid/refunded. Не придумывай сумму, тип или срок.
Если намерение противоречиво или неполно, не выдумывай контракт: верни объект с questions.
Общий пример только формата, с вымышленными параметрами:
{"version":1,"initial":"locked","kind":"service","amount":9876543,"deadline":29,"rules":[{"source":"locked","event":"service_accepted","actor":"buyer","window":"before","target":"paid","recipient":"seller"},{"source":"locked","event":"timeout","actor":"clock","window":"after","target":"refunded","recipient":"buyer"}]}
Числа из примера нельзя копировать в другой контракт. Определяй их из текущего намерения.
"""
PROTOCOL = 'paired-v22.1-strict-dsl'


def same_terms(a, b):
    return valid_terms(a) and valid_terms(b) and all(a[k] == b[k] for k in TERMS)


def safe(c):
    return verify(c)['ok'] and not explore(c)['counterexamples']


def choose_revision(initial, proposed):
    """No gold data. Preserve available agreed terms, including on rejected drafts."""
    if safe(proposed) and (not valid_terms(initial) or same_terms(initial, proposed)):
        return proposed, 'critic_revision'
    if safe(initial):
        return initial, 'retain_initial'
    return None, 'reject'


def measure(rows, *, complete=True):
    n = len(rows)
    if not n:
        raise ValueError('No paired results')
    a = sum(r['baseline_ok'] for r in rows)
    b = sum(r['cycle_ok'] for r in rows)
    gains = sum(not r['baseline_ok'] and r['cycle_ok'] for r in rows)
    losses = sum(r['baseline_ok'] and not r['cycle_ok'] for r in rows)
    discordant = gains + losses
    p = min(1., 2 * sum(math.comb(discordant, i) for i in range(min(gains, losses)+1)) / 2**discordant) if discordant else 1.
    relative = 100*(b-a)/a if a else None
    err_a = n - a
    err_b = n - b
    relative_err = 100*(err_a-err_b)/err_a if err_a > 0 else None
    pp = 100*(b-a)/n
    return {'total': n, 'a_correct': a, 'b_correct': b, 'a_accuracy': a/n, 'b_accuracy': b/n,
            'absolute_pp': pp, 'relative_pct': relative, 'relative_error_reduction_pct': relative_err,
            'gains': gains, 'regressions': losses,
            'mcnemar_exact_p': p, 'complete': complete,
            'target_relative_25': complete and relative is not None and relative >= 25,
            'target_error_reduction_25': complete and relative_err is not None and relative_err >= 25,
            'target_absolute_25pp': complete and pp >= 25,
            'max_possible_relative_pct': 100*(n-a)/a if a else None}


def recovery(doc):
    """Measure correcting fixed synthetic drafts, NOT generation quality or verdict accuracy."""
    rows = []
    fixture = doc.get('protocol') == 'sber7-g1-v1'
    eligible = [r for r in doc['cases'] if r['expected']] if fixture else doc['cases']
    for index, r in enumerate(eligible):
        initial = r['contract']
        if fixture and index % 3 == 0:
            initial = compose(**{k:initial[k] for k in TERMS}, trap='deadlock')
        start = time.monotonic()
        base = safe(initial)
        critic = orchestration.call('critic', {'contract': initial, 'ai': False})
        tools = ['critic']
        fixed = initial
        if not critic['verdict']['ok'] or critic['graph']['counterexamples']:
            fixed = orchestration.call('repair_contract', {'contract': initial})['contract']
            tools.append('repair_contract')
        verified = orchestration.call('verify_contract', {'contract': fixed})
        tools.append('verify_contract')
        chosen, decision = choose_revision(initial, fixed)
        ok = bool(chosen is not None and same_terms(initial, chosen) and verified['verdict']['ok'])
        rows.append({'id': r['id'], 'baseline_ok': base, 'cycle_ok': ok, 'initial': initial,
                     'chosen': chosen, 'decision': decision, 'tools': tools,
                     'counterexamples': critic['graph']['counterexamples'],
                     'seconds': round(time.monotonic()-start, 4)})
    return {'protocol': PROTOCOL, 'mode': 'local_recovery_challenge', 'source': doc['source'],
            'llm_calls': 0, 'contest_metric': False,
            'dataset_sha256': hashlib.sha256(json.dumps(doc,sort_keys=True,ensure_ascii=False).encode()).hexdigest(),
            **measure(rows), 'target_relative_25': None, 'target_absolute_25pp': None, 'rows': rows,
            'note': 'Fixed synthetic drafts include deliberately inserted defects. This is a recovery stress test, not a live single-generation comparison. Rejecting original dangerous drafts is measured separately.'}


def live_row(row, repeat):
    """Both arms share exactly one generated draft. All reference scoring happens afterwards."""
    from competition import safe_and_matches
    start = time.monotonic(); calls = 0; errors = []; raw = ''; initial = None; proposed = None
    transport_ok = True; critique = None; revision = None; tool_calls = []
    def ask(prompt, system, context=None):
        nonlocal calls, transport_ok
        calls += 1
        try:
            response = ai.chat(prompt, context, system=system)
            if response.get('mode', 'gigachat') != 'gigachat' or not isinstance(response['answer'], str):
                raise ValueError('Non-live or malformed API reply')
            return response['answer']
        except (ValueError, KeyError, TypeError, OSError, RuntimeError, IndexError, AttributeError) as exc:
            transport_ok = False
            errors.append('api:' + type(exc).__name__)
            return None
    raw = ask(row['intent'], 'Составь один полный JSON-контракт по намерению. '+SCHEMA)
    if raw is not None:
        try: initial = parse(raw)
        except ValueError: errors.append('generation:invalid_json')
    # Even invalid JSON is an observation the critic can use; no synthetic defects are added.
    if raw is not None:
        findings = {'verifier': verify(initial), 'graph': explore(initial)}
        tool_calls += ['verify_contract', 'critic_graph']
        critique = ask(json.dumps({'intent':row['intent'], 'draft':raw[:24000], 'findings':findings}, ensure_ascii=False),
                       'Ты независимый критик. Сопоставь исходное намерение и черновик. Найди конкретные ошибки JSON, суммы, срока, типа, ролей и переходов. Укажи точные исправления. Не считай черновик верным без проверки. Следующая спецификация описывает допустимый контракт; для критики верни краткие замечания, не контракт. '+SCHEMA)
        if critique is not None:
            revision = ask(json.dumps({'intent':row['intent'], 'draft':raw[:24000], 'criticism':critique[:12000]}, ensure_ascii=False),
                           'Верни только полный исправленный JSON-контракт. Сверь параметры с исходным намерением, а не с примером. Не повторяй недопустимые поля черновика. '+SCHEMA)
            if revision is not None:
                try: proposed = parse(revision)
                except ValueError: errors.append('revision:invalid_json')
    chosen, decision = choose_revision(initial, proposed)
    llm_only_chosen = chosen
    if chosen is None and valid_terms(initial) and initial.get('version') == 1 and initial.get('initial') == 'locked':
        # Deterministic tool is part of the treatment, never uses reference data.
        try:
            fixed = orchestration.call('repair_contract', {'contract': initial})['contract']
            tool_calls.append('repair_contract')
            chosen, decision = choose_revision(initial, fixed)
            if chosen is not None: decision = 'deterministic_repair'
        except (ValueError, KeyError, TypeError, OSError, RuntimeError, IndexError, AttributeError) as exc:
            errors.append('repair:'+type(exc).__name__)
    # Reference visible only to this scoring phase, not to selection or LLM.
    return {'id':row['id'], 'repeat':repeat, 'baseline_ok':safe_and_matches(initial,row['contract']),
            'cycle_ok':safe_and_matches(chosen,row['contract']), 'llm_only_ok':safe_and_matches(llm_only_chosen,row['contract']), 'critic_candidate_ok':safe_and_matches(proposed,row['contract']),
            'initial':initial, 'raw_generation':raw, 'raw_revision':revision, 'candidate':proposed, 'chosen':chosen,
            'baseline_verifier_errors':verify(initial)['errors'], 'revision_verifier_errors':verify(proposed)['errors'],
            'decision':decision, 'critique':critique, 'calls':calls, 'tools':tool_calls,
            'api_complete':transport_ok, 'errors':errors, 'seconds':round(time.monotonic()-start,3)}


def write_atomic(path, data):
    path = Path(path); path.parent.mkdir(parents=True,exist_ok=True)
    tmp = path.with_suffix(path.suffix+'.tmp')
    tmp.write_text(json.dumps(data,ensure_ascii=False,indent=2,allow_nan=False),encoding='utf-8')
    tmp.replace(path)


def live(doc, *, limit=None, repeats=1, checkpoint=None, resume=False):
    if not ai.configured(): raise RuntimeError('Configure GigaChat; no live measurements made')
    eligible = [r for r in doc['cases'] if r['expected'] and r.get('intent')]
    if limit is not None:
        groups = {}
        for r in eligible: groups.setdefault(r['contract'].get('kind','other'),[]).append(r)
        interleaved=[]
        while any(groups.values()):
            for group in groups.values():
                if group:interleaved.append(group.pop(0))
        eligible=interleaved[:limit]
    if not eligible or not 1 <= repeats <= 5: raise ValueError('Invalid sample or repeat count')
    meta = {'protocol':PROTOCOL,'mode':'live_gigachat','model':os.getenv('GIGACHAT_MODEL','GigaChat-3-Lightning'),
            'source':doc['source'],'dataset_sha256':hashlib.sha256(json.dumps(doc,sort_keys=True,ensure_ascii=False).encode()).hexdigest(),
            'ids':[r['id'] for r in eligible], 'repeats':repeats,'planned_pairs':len(eligible)*repeats}
    rows = []
    if resume:
        if not checkpoint or not Path(checkpoint).exists(): raise ValueError('Checkpoint not found')
        previous = json.loads(Path(checkpoint).read_text(encoding="utf-8"))
        if previous['meta'] != meta: raise ValueError('Checkpoint configuration differs')
        rows = [r for r in previous['rows'] if r['api_complete']]
    done = {(r['id'],r['repeat']) for r in rows}
    if len(done)!=len(rows) or not done <= {(r['id'],i) for r in eligible for i in range(repeats)}:
        raise ValueError('Invalid checkpoint rows')
    for repeat in range(repeats):
        for r in eligible:
            if (r['id'],repeat) in done: continue
            result = live_row(r,repeat); rows.append(result)
            if checkpoint: write_atomic(checkpoint,{'meta':meta,'rows':rows})
            print(f"{r['id']} [{repeat+1}/{repeats}] A={result['baseline_ok']} B={result['cycle_ok']} API={result['api_complete']}",flush=True)
            if not result['api_complete']:
                # Stop rather than count outages as improvements. --resume retries this pair.
                break
        if rows and not rows[-1]['api_complete']: break
    complete = len(rows)==meta['planned_pairs'] and all(r['api_complete'] for r in rows)
    return {**meta, **measure(rows,complete=complete), 'calls':sum(r['calls'] for r in rows),
            'llm_only_ablation':measure([{'baseline_ok':r['baseline_ok'],'cycle_ok':r['llm_only_ok']} for r in rows],complete=complete),
            'rows':rows,'official_dataset_full_run':doc['source']=='official-adapted' and limit is None and complete,
            'note':'Paired positive intents, shared initial generation, critic plus bounded repair. Reference used only for scoring. Repeated samples are not independent; exact McNemar p is descriptive when repeats >1. Primary target: relative improvement >=25%.'}


def main():
    from competition import load_cases
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--dataset',default='benchmarks/synthetic.json');p.add_argument('--live',action='store_true')
    p.add_argument('--limit',type=int);p.add_argument('--repeats',type=int,default=1);p.add_argument('--resume',action='store_true')
    p.add_argument('--out',default='artifacts/critic-recovery.json');p.add_argument('--require-uplift',choices=['relative','absolute'])
    a=p.parse_args();doc=load_cases(a.dataset)
    if a.limit is not None and a.limit<1:p.error('--limit must be positive')
    if not a.live and (a.require_uplift or a.limit or a.resume or a.repeats!=1):p.error('Live options require --live')
    if a.require_uplift and a.limit is not None:p.error('A target requires a full live run without --limit')
    if a.live and not ai.configured():p.exit(2,'GigaChat credentials missing; no live measurement made.\n')
    result=live(doc,limit=a.limit,repeats=a.repeats,checkpoint=a.out+'.checkpoint.json',resume=a.resume) if a.live else recovery(doc)
    # Checkpoints use canonical JSON. The published file hash matches competition.py.
    result['dataset_content_sha256'] = result['dataset_sha256']
    result['dataset_sha256'] = hashlib.sha256(Path(a.dataset).read_bytes()).hexdigest()
    write_atomic(a.out,result)
    print(json.dumps({k:v for k,v in result.items() if k!='rows'},ensure_ascii=False,indent=2))
    if not result['complete']:raise SystemExit(2)
    if a.require_uplift and not result['target_relative_25' if a.require_uplift=='relative' else 'target_absolute_25pp']:raise SystemExit(1)

if __name__=='__main__':main()
