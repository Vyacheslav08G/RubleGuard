"""Evaluate independently authored descriptions through the production text agent."""
import argparse
from decimal import Decimal
import hashlib
import json
import os
from pathlib import Path
import re

from ai_engine import agent, ai
from ai_engine.consensus import LIVE_PROTOCOL, REASONS, TERMS, review_terms
from ai_engine.deal_risks import assess_risk_detail
from competition import properties
from critic_benchmark import measure, write_atomic
from technical.engine import simulate, verify


PROTOCOL = 'text-holdout-v1'
SOURCE = 'external-human'
FINAL_STATES = ['paid', 'refunded', 'refunded', 'paid', 'refunded', 'refunded']


def load_dataset(path):
    raw = Path(path).read_bytes()
    dataset = json.loads(raw)
    if (not isinstance(dataset, dict) or dataset.get('protocol') != PROTOCOL
            or dataset.get('source') != SOURCE or not isinstance(dataset.get('cases'), list)
            or not dataset['cases']):
        raise ValueError('Expected nonempty text-holdout-v1 dataset with source external-human')
    ids, intents = set(), set()
    for index, case in enumerate(dataset['cases'], start=1):
        if not isinstance(case, dict) or set(case) != {'id', 'intent', 'expected'}:
            raise ValueError(f'Case {index}: expected id, intent and expected')
        ident, intent, label = case['id'], case['intent'], case['expected']
        if not isinstance(ident, str) or not re.fullmatch(r'[A-Za-z0-9_-]{1,80}', ident) or ident in ids:
            raise ValueError(f'Case {index}: expected a unique anonymous id')
        if not isinstance(intent, str) or not intent.strip() or len(intent) > 2000:
            raise ValueError(f'Case {index}: expected a description of up to 2000 characters')
        normalized = ' '.join(intent.casefold().split())
        if normalized in intents:
            raise ValueError(f'Case {index}: Duplicate intent')
        if not review_terms(label) and not (
                isinstance(label, dict) and set(label) == {'action', 'reason'}
                and label['action'] == 'clarify' and isinstance(label['reason'], str)
                and label['reason'] in REASONS):
            raise ValueError(f'Case {index}: expected valid propose terms or clarify reason')
        ids.add(ident)
        intents.add(normalized)
    return dataset, hashlib.sha256(raw).hexdigest()


def reproducible(contract, traces):
    if [trace['final'] for trace in traces] != FINAL_STATES:
        return False
    for trace in traces:
        events = [{key: step[key] for key in ('event', 'actor', 'day')} for step in trace['steps']]
        result = simulate(contract, events)
        if result != simulate(contract, events) or result['trace'] != trace['steps'] or result['state'] != trace['final']:
            return False
    return True


def evaluate_case(case):
    try:
        result = agent.run({'source': 'ai', 'intent': case['intent']})
        if result['mode'] == 'offline' or result['status'] not in ('ready', 'blocked', 'needs_input'):
            raise RuntimeError('Production workflow unavailable')
    except (OSError, RuntimeError, ValueError, KeyError, TypeError, IndexError) as exc:
        return {'id': case['id'], 'error': type(exc).__name__}

    expected = case['expected']
    consensus = result.get('consensus') or {}
    calls = consensus.get('calls', 0)
    candidate = result.get('candidate')
    ready = result['status'] == 'ready' and verify(candidate)['ok']
    actual = 'propose' if ready else 'clarify' if result['status'] == 'needs_input' and not candidate else 'blocked'
    reason = consensus.get('reason')
    checks, replay, baseline_ok = {}, None, None
    if expected['action'] == 'propose':
        correct = ready and all(candidate[key] == expected[key] for key in TERMS)
        if ready:
            checks = properties(candidate)
            replay = reproducible(candidate, (result.get('audit') or {}).get('traces', []))
        if calls > 0:
            baseline_ok = consensus.get('model_evidence', {}).get('generator') == expected
    else:
        detail_reason = assess_risk_detail(case['intent']) if expected['reason'] == 'unsafe_payout' else None
        correct = actual == 'clarify' and (reason == expected['reason'] or detail_reason == expected['reason'])
    return {'id': case['id'], 'expected_action': expected['action'], 'expected_reason': expected.get('reason'),
            'actual_action': actual, 'actual_reason': reason, 'correct': correct,
            'candidate_emitted': candidate is not None, 'checks': checks, 'reproducible': replay,
            'baseline_ok': baseline_ok, 'cycle_ok': correct, 'calls': calls,
            'usage': consensus.get('usage')}


def usage_totals(rows, *, interviewer_only=False):
    samples = [row.get('usage') or {} for row in rows]
    if interviewer_only:
        samples = [sample.get('by_role', {}).get('interviewer', {}) for sample in samples]
        calls = len(rows)
    else:
        calls = sum(row.get('calls', 0) for row in rows)
    measured = sum(sample.get('measured_calls', 0) for sample in samples)
    prompt_tokens = sum(sample.get('prompt_tokens', 0) for sample in samples)
    completion_tokens = sum(sample.get('completion_tokens', 0) for sample in samples)
    priced = [sample.get('cost_rub') for sample in samples if sample.get('calls')]
    cost = mean_cost = None
    if measured == calls and all(value is not None for value in priced):
        total_cost = sum((Decimal(value) for value in priced), Decimal(0))
        cost = format(total_cost, '.6f')
        if rows:
            mean_cost = format(total_cost / len(rows), '.6f')
    return {'cases': len(rows), 'calls': calls, 'measured_calls': measured, 'cost_rub': cost,
            'prompt_tokens': prompt_tokens, 'completion_tokens': completion_tokens,
            'mean_tokens_per_case': round((prompt_tokens + completion_tokens) / len(rows), 2)
            if rows and measured == calls else None, 'mean_cost_rub_per_case': mean_cost}


def evaluate(dataset, digest):
    cases = dataset['cases']
    rows = []
    for case in cases:
        row = evaluate_case(case)
        rows.append(row)
        if 'error' in row:
            break
    completed = [row for row in rows if 'error' not in row]
    complete = len(completed) == len(cases)
    full = complete and len(cases) >= 50
    positives = [row for row in completed if row['expected_action'] == 'propose']
    expected_positives = sum(case['expected']['action'] == 'propose' for case in cases)
    no_exit = [row for row in completed if row['expected_reason'] == 'no_exit']
    expected_no_exit = sum(case['expected'].get('reason') == 'no_exit' for case in cases)
    checked = [value for row in positives for value in row['checks'].values()]
    property_cases = sum(bool(row['checks']) and all(row['checks'].values()) for row in positives)
    pairs = [row for row in positives if row['baseline_ok'] is not None]
    ab = measure(pairs, complete=full) if pairs else {}
    correct = sum(row['correct'] for row in completed)
    rejected = sum(not row['candidate_emitted'] for row in no_exit)
    replayed = sum(row['reproducible'] is True for row in positives)
    metrics = {
        'M1': {'metric': 'exact labelled decisions', 'correct': correct,
               'total': len(cases), 'accuracy': correct / len(cases),
               'target_met': full and correct / len(cases) >= .9},
        'M2': {'metric': 'verified properties', 'property_passed': sum(checked), 'property_checks': len(checked),
               'passed_cases': property_cases, 'expected_cases': expected_positives,
               'target_met': full and 0 < expected_positives == property_cases},
        'M3': {'metric': 'paired relative uplift on positive descriptions using the same first extraction',
               **ab, 'total': len(pairs),
               'target_met': bool(ab.get('target_relative_25') or ab.get('target_error_reduction_25')),
               'single_generation_usage': usage_totals(pairs, interviewer_only=True),
               'review_cycle_usage': usage_totals(pairs)},
        'M4': {'metric': 'no-exit clauses rejected', 'rejected': rejected, 'total': expected_no_exit,
               'target_met': full and 0 < expected_no_exit == rejected},
        'M5': {'metric': 'reproducible simulator traces', 'reproducible': replayed, 'total': expected_positives,
               'target_met': full and 0 < expected_positives == replayed},
    }
    return {'protocol': PROTOCOL, 'production_protocol': LIVE_PROTOCOL, 'source': dataset['source'],
            'dataset_sha256': digest, 'model': os.getenv('GIGACHAT_MODEL', 'GigaChat-3-Lightning'),
            'complete': complete, 'full_run': full, 'completed_cases': len(completed),
            'planned_cases': len(cases), 'metrics': metrics, 'usage': usage_totals(completed), 'rows': rows}


def main():
    parser = argparse.ArgumentParser(description=__doc__, epilog=(
        'JSON fields: protocol=text-holdout-v1, source=external-human, cases=[{id, intent, expected}]. '
        'Labels: {action: propose, kind, amount (kopecks), deadline (days)} or {action: clarify, reason}. '
        'Freeze 50 or more unique, anonymized descriptions before tuning. '
        'Without --live, validate the file and print its hash.'))
    parser.add_argument('--dataset', required=True, type=Path)
    parser.add_argument('--out', type=Path, default=Path('artifacts/holdout.json'))
    parser.add_argument('--live', action='store_true', help='Send only descriptions to GigaChat')
    parser.add_argument('--require-targets', action='store_true')
    args = parser.parse_args()
    if args.require_targets and not args.live:
        parser.error('--require-targets requires --live')
    try:
        dataset, digest = load_dataset(args.dataset)
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
    if not args.live:
        print(json.dumps({'dataset_sha256': digest, 'cases': len(dataset['cases'])}, indent=2))
        return
    if not ai.configured():
        parser.error('Configure GigaChat before running the live evaluation')
    if args.dataset.resolve() in (args.out.resolve(), args.out.with_suffix(args.out.suffix + '.tmp').resolve()):
        parser.error('Choose an output path separate from the dataset')
    report = evaluate(dataset, digest)
    write_atomic(args.out, report)
    print(json.dumps({key: value for key, value in report.items() if key != 'rows'}, ensure_ascii=False, indent=2))
    if not report['complete']:
        raise SystemExit(2)
    if args.require_targets and not all(metric['target_met'] for metric in report['metrics'].values()):
        raise SystemExit(1)


if __name__ == '__main__':
    main()
