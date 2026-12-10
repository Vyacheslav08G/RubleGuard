import json

import pytest

import holdout_benchmark as holdout
from ai_engine import ai
from technical.audit import audit
from technical.engine import compose


def manifest(cases):
    return {'protocol': 'text-holdout-v1', 'source': 'external-human', 'cases': cases}


PROPOSAL = {'action': 'propose', 'kind': 'delivery', 'amount': 45100, 'deadline': 7}
NO_EXIT = {'action': 'clarify', 'reason': 'no_exit'}


def test_holdout_validates_before_running_and_rejects_duplicate_text(tmp_path):
    path = tmp_path / 'inputs.json'
    cases = [{'id': 'one', 'intent': 'Наш первый текст', 'expected': PROPOSAL},
             {'id': 'two', 'intent': ' наш   первый текст ', 'expected': NO_EXIT}]
    path.write_text(json.dumps(manifest(cases)), encoding='utf-8')
    with pytest.raises(ValueError, match='Duplicate intent'):
        holdout.load_dataset(path)
    cases.pop()
    path.write_text(json.dumps(manifest(cases)), encoding='utf-8')
    dataset, digest = holdout.load_dataset(path)
    assert dataset['cases'] == cases
    assert len(digest) == 64


def test_holdout_scores_only_after_production_and_omits_source_text(monkeypatch):
    good = compose('delivery', 45100, 7)
    cases = [{'id': 'one', 'intent': 'Текст без эталона', 'expected': PROPOSAL},
             {'id': 'two', 'intent': 'Другой текст без эталона', 'expected': NO_EXIT}]
    inputs = []

    def run(data):
        inputs.append(data)
        if len(inputs) == 1:
            baseline = {**PROPOSAL, 'amount': 45000}
            return {'status': 'ready', 'mode': 'gigachat', 'candidate': good, 'audit': audit(good),
                    'consensus': {'calls': 3, 'model_evidence': {'generator': baseline}}}
        return {'status': 'needs_input', 'mode': 'deterministic',
                'questions': ['Укажите правило возврата.'], 'consensus': {'calls': 0, 'reason': 'no_exit'}}

    monkeypatch.setattr(holdout.agent, 'run', run)
    result = holdout.evaluate(manifest(cases), 'hash')
    metrics = result['metrics']
    assert inputs == [{'source': 'ai', 'intent': row['intent']} for row in cases]
    assert result['complete'] and not result['full_run']
    assert metrics['M1']['correct'] == 2
    assert metrics['M2']['property_passed'] == 10
    assert metrics['M3']['a_correct'] == 0 and metrics['M3']['b_correct'] == 1
    assert metrics['M4']['rejected'] == 1
    assert metrics['M5']['reproducible'] == 1
    assert not any(metric['target_met'] for metric in metrics.values())
    assert all(row['intent'] not in json.dumps(result, ensure_ascii=False) for row in cases)


def test_provider_failure_cannot_count_as_successful_rejection(monkeypatch):
    def unavailable(data):
        raise TimeoutError('raw provider error')

    monkeypatch.setattr(holdout.agent, 'run', unavailable)
    cases = [{'id': 'one', 'intent': 'Текст без эталона', 'expected': NO_EXIT}]
    result = holdout.evaluate(manifest(cases), 'hash')
    assert not result['complete']
    assert result['metrics']['M1']['correct'] == 0
    assert result['metrics']['M4']['rejected'] == 0
    assert 'raw provider error' not in json.dumps(result)


def test_production_text_agent_with_mocked_provider(monkeypatch):
    calls = []

    def chat(prompt, **kwargs):
        calls.append(prompt)
        return {'mode': 'gigachat', 'answer': json.dumps(PROPOSAL), 'format': 'function_call'}

    monkeypatch.setattr(ai, 'configured', lambda: True)
    monkeypatch.setattr(ai, 'chat', chat)
    cases = [
        {'id': 'first', 'intent': 'Покупка с подтверждением получения товара, 451 руб. и срок 7 дней.',
         'expected': PROPOSAL},
        {'id': 'second', 'intent': 'Резервировать 451 руб. без возврата.', 'expected': NO_EXIT},
    ]
    result = holdout.evaluate(manifest(cases), 'hash')
    assert len(calls) == 3
    assert result['metrics']['M1']['correct'] == 2
    assert result['metrics']['M3']['a_correct'] == result['metrics']['M3']['b_correct'] == 1
    assert result['metrics']['M5']['reproducible'] == 1


def test_simulator_check_rejects_vacuous_or_altered_trace():
    contract = compose('delivery', 45100, 7)
    traces = audit(contract)['traces']
    assert holdout.reproducible(contract, traces)
    assert not holdout.reproducible(contract, [])
    traces[0]['steps'][0]['balances']['seller'] = 0
    assert not holdout.reproducible(contract, traces)


def test_cost_comparison_uses_same_cases_and_keeps_unknown_prices():
    first = {'prompt_tokens': 150, 'completion_tokens': 50, 'calls': 1,
             'measured_calls': 1, 'cost_rub': '0.000600'}
    cycle = {'prompt_tokens': 400, 'completion_tokens': 100, 'calls': 3,
             'measured_calls': 3, 'cost_rub': None, 'by_role': {'interviewer': first}}
    rows = [{'calls': 3, 'usage': cycle}]
    baseline = holdout.usage_totals(rows, interviewer_only=True)
    checked = holdout.usage_totals(rows)
    assert baseline['mean_cost_rub_per_case'] == '0.000600'
    assert baseline['mean_tokens_per_case'] == 200
    assert checked['mean_cost_rub_per_case'] is None
    assert checked['mean_tokens_per_case'] == 500
